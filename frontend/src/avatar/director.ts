import {
  DEFAULT_PREFERENCES, type AvatarBackend, type AvatarCapabilities, type PulseResult,
  type ResolvedCue, type ResolvedState,
} from "./backend";
import type { AvatarPreferences, Cue, Physiology, Rating } from "./contract";
import { clamp, emotionDimensions } from "./emotionDims";
import { cueFallbacks } from "./fallbacks";
import { createMicroLife, REST_POSE, type AvatarClock } from "./microLife";
import { allowsRating, cueRating } from "./ratings";

// TUNABLES
const TUNABLES = {
  priority: { speech: 90, touch: 80, chat: 70, greeting: 60, agent: 40, screen_watch: 35, diary: 30, heartbeat: 20, feelings: 10 },
  ttlRequired: new Set(["heartbeat", "agent", "screen_watch", "diary"]),
  microSeed: 0x414d4144,
};

export type Producer = keyof typeof TUNABLES.priority;
export type SceneScope = string | number | null;
export type AvatarSource = {
  replace(sequence: number, cues: readonly Cue[], ttlMs?: number): "accepted" | "stale" | "invalid";
  pulse(sequence: number, cue: Cue, ttlMs?: number): PulseResult;
  close(): void;
};

type Source = {
  producer: Producer;
  sequence: number;
  revision: number;
  expiresAt: number;
  cues: readonly Cue[];
};
type Candidate = { cue: ResolvedCue; rating: Rating };
type Channels = ResolvedState["channels"];

function validCue(cue: Cue): boolean {
  if (!cue || typeof cue !== "object") return false;
  switch (cue.group) {
    case "activity": case "emotion": case "posture": case "social": case "reaction": case "gesture":
      return typeof cue.id === "string" && cue.id.length > 0
        && (!("strength" in cue) || cue.strength === undefined || Number.isFinite(cue.strength))
        && (cue.group !== "emotion" || !cue.blend || (typeof cue.blend.id === "string"
          && (cue.blend.strength === undefined || Number.isFinite(cue.blend.strength))));
    case "gaze":
      return (cue.target === undefined || typeof cue.target === "string")
        && (cue.mode === undefined || typeof cue.mode === "string")
        && (cue.eyeStyle === undefined || typeof cue.eyeStyle === "string")
        && (!cue.point || (Number.isFinite(cue.point.x) && Number.isFinite(cue.point.y)));
    case "touch":
      return [cue.zone, cue.kind, cue.phase].every((id) => typeof id === "string" && id.length > 0)
        && (!cue.point || (Number.isFinite(cue.point.x) && Number.isFinite(cue.point.y)));
    case "physiology":
      return !!cue.signals && typeof cue.signals === "object" && Object.values(cue.signals).every(Number.isFinite);
    case "speech":
      return typeof cue.speaking === "boolean" && Number.isFinite(cue.level);
    case "stageDirection":
      return typeof cue.text === "string" && cue.text.trim().length > 0;
    default:
      return false;
  }
}

function individualSignals(cue: Cue): Cue[] {
  if (cue.group !== "physiology") return [cue];
  return Object.entries(cue.signals).map(([id, value]) => ({
    group: "physiology", signals: { [id]: clamp(value ?? 0) },
  }));
}

function safeFallbacks(cue: Cue): readonly Cue[] {
  if (cue.group === "emotion" && cue.blend && cueRating({ ...cue, blend: undefined }) !== "adult") {
    // Dimensions supplied for an adult blend must also be discarded.
    const { id, strength } = cue;
    return [{ group: "emotion", id, strength }];
  }
  return cueFallbacks(cue);
}

function downgrade(cue: Cue): Cue[] {
  return cueRating(cue) === "adult" ? safeFallbacks(cue).flatMap(downgrade) : [cue];
}

function resolveCue(cue: Cue, maxRating: Rating, caps: AvatarCapabilities): Candidate[] {
  const rating = cueRating(cue);
  const allowed = allowsRating(maxRating, rating);
  const normalized = cue.group === "stageDirection" ? { ...cue, rating } : cue;
  if (allowed && allowsRating(caps.maxRating, rating) && caps.supports(normalized)) {
    return [{ cue: normalized, rating }];
  }
  const fallbacks = (allowed ? cueFallbacks(cue) : safeFallbacks(cue))
    .flatMap((fallback) => resolveCue(fallback, maxRating, caps));
  if (fallbacks.length || !allowed || cue.group !== "emotion") return fallbacks;
  const dimensions = emotionDimensions(cue);
  if (!dimensions) return [];
  const result: ResolvedCue = { group: "emotionDimensions", dimensions };
  return caps.supports(result) ? [{ cue: result, rating }] : [];
}

export class AvatarDirector {
  private scope: SceneScope = null;
  private epoch = 0;
  private revision = 0;
  private lastActive: number;
  private sources = new Set<Source>();
  private listeners = new Set<() => void>();
  private preferences = DEFAULT_PREFERENCES;
  private cached?: { caps: AvatarCapabilities; channels: Channels; nextExpiry: number };
  private readonly micro: ReturnType<typeof createMicroLife>;
  private readonly microPose = { ...REST_POSE };
  private readonly microOwners = { gaze: false, eyelids: false };
  private readonly frameState: ResolvedState = { epoch: 0, preferences: DEFAULT_PREFERENCES, channels: {}, micro: REST_POSE };

  constructor(
    private readonly backend: AvatarBackend<never>,
    private readonly now: AvatarClock = () => performance.now(),
    seed = TUNABLES.microSeed,
  ) {
    this.micro = createMicroLife(seed, now);
    this.lastActive = now();
  }

  get scene(): SceneScope { return this.scope; }
  get liveliness() { return this.preferences.liveliness; }
  /** The last time anything but her background mood moved her. */
  get activeAt(): number { return this.lastActive; }

  private markActive(now = this.now()): void {
    this.lastActive = now;
    this.micro.markActive(now);
  }

  setScene(scope: SceneScope): void {
    if (scope === this.scope) return;
    this.scope = scope;
    this.epoch++;
    this.sources.clear();
    this.backend.reset(this.epoch, "scene");
    this.markActive();
    this.changed();
  }

  setPreferences(preferences: AvatarPreferences): void {
    if (preferences.adult === this.preferences.adult && preferences.liveliness === this.preferences.liveliness) return;
    const revoked = this.preferences.adult && !preferences.adult;
    this.preferences = { ...preferences };
    if (revoked) {
      this.sources.forEach((source) => {
        source.cues = source.cues.flatMap(individualSignals).flatMap(downgrade);
      });
      this.backend.reset(this.epoch, "adult-revoked");
    }
    this.changed();
  }

  subscribe(listener: () => void): () => void {
    this.listeners.add(listener);
    return () => { this.listeners.delete(listener); };
  }

  private changed(): void {
    this.cached = undefined;
    this.listeners.forEach((listener) => listener());
  }

  openSource(producer: Producer, scope: SceneScope): AvatarSource {
    const source: Source = { producer, sequence: -1, revision: 0, expiresAt: Infinity, cues: [] };
    if (scope === this.scope) this.sources.add(source);
    const check = (sequence: number, ttlMs?: number) => {
      if (!this.sources.has(source)) return "stale";
      if (!Number.isSafeInteger(sequence) || sequence < 0 ||
          !Object.hasOwn(TUNABLES.priority, producer)) return "invalid";
      if (sequence <= source.sequence) return "stale";
      if (ttlMs === undefined ? TUNABLES.ttlRequired.has(producer) : !Number.isFinite(ttlMs) || ttlMs <= 0) return "invalid";
    };
    return {
      replace: (sequence, cues, ttlMs) => {
        const error = check(sequence, ttlMs);
        if (error) return error;
        if (!cues.every(validCue)) return "invalid";
        const now = this.now();
        source.sequence = sequence;
        source.revision = ++this.revision;
        source.expiresAt = ttlMs === undefined ? Infinity : now + ttlMs;
        source.cues = cues.map((cue) => structuredClone(cue));
        if (cues.length && producer !== "feelings") this.markActive(now);
        this.changed();
        return "accepted";
      },
      pulse: (sequence, cue, ttlMs) => {
        const error = check(sequence, ttlMs);
        if (error) return error;
        if (!validCue(cue)) return "invalid";
        source.sequence = sequence;
        const maxRating = this.preferences.adult ? "adult" : "romantic";
        const caps = this.backend.capabilities();
        const candidates = individualSignals(structuredClone(cue)).flatMap((part) => resolveCue(part, maxRating, caps));
        if (!candidates.length) return allowsRating(maxRating, cueRating(cue)) ? "unsupported" : "blocked";
        const rating = candidates.reduce<Rating>((highest, part) => allowsRating(highest, part.rating) ? highest : part.rating, "general");
        const result = this.backend.playReaction(candidates.map((part) => part.cue), rating);
        if (result === "started") this.markActive();
        return result;
      },
      close: () => {
        if (this.sources.delete(source) && source.cues.length) this.changed();
      },
    };
  }

  /** The frame object is reused. Backends consume it during the current frame. */
  frame(dt: number): ResolvedState {
    const now = this.now();
    const caps = this.backend.capabilities();
    if (!this.cached || this.cached.caps !== caps || now >= this.cached.nextExpiry) {
      const expired = this.cached && now >= this.cached.nextExpiry;
      this.cached = this.resolveChannels(now, caps);
      if (expired) this.listeners.forEach((listener) => listener());
    }
    const channels = (this.cached ?? this.resolveChannels(now, caps)).channels;
    const gaze = channels.gaze;
    this.microOwners.gaze = !!(gaze?.target || gaze?.point ||
      (gaze?.mode && gaze.mode !== "wandering" && gaze.mode !== "glance") || channels.activity?.id === "looking at your picture");
    this.microOwners.eyelids = gaze?.target === "closed" || gaze?.eyeStyle === "closed peaceful" ||
      gaze?.eyeStyle === "closed smile";
    const state = this.frameState;
    state.epoch = this.epoch;
    state.preferences = this.preferences;
    state.channels = channels;
    state.micro = this.micro.sample(this.preferences.liveliness, this.microOwners, now, this.microPose);
    this.backend.apply(state, dt);
    return state;
  }

  private resolveChannels(now: number, caps: AvatarCapabilities) {
    const maxRating = this.preferences.adult ? "adult" : "romantic";
    const channels: Channels = {};
    const signals: Physiology["signals"] = {};
    let nextExpiry = Infinity;
    const all = Array.from(this.sources).filter((source) => source.expiresAt > now && source.cues.length);
    all.sort((a, b) => TUNABLES.priority[b.producer] - TUNABLES.priority[a.producer] || b.revision - a.revision);
    all.forEach((source) => {
      nextExpiry = Math.min(nextExpiry, source.expiresAt);
      const resolved = source.cues.flatMap(individualSignals)
        .flatMap((cue) => resolveCue(cue, maxRating, caps).map((item) => item.cue));
      resolved.forEach((cue) => {
        if (cue.group === "physiology") {
          (Object.entries(cue.signals) as [keyof Physiology["signals"], number][]).forEach(([id, value]) => {
            signals[id] = Math.max(signals[id] ?? 0, value);
          });
        } else {
          const channel = cue.group === "emotionDimensions" ? "emotion" : cue.group;
          if (channels[channel] || (channel === "emotion" && channels.emotionDimensions)) return;
          Object.assign(channels, { [cue.group]: cue });
        }
      });
    });
    if (Object.keys(signals).length) channels.physiology = { group: "physiology", signals };
    return { channels, caps, nextExpiry };
  }
}

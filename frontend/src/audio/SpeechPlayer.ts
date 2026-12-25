import {
  MARGIN_S,
  blend,
  decide,
  lineLengthGuess,
  neededLead,
  pacingKeys,
  voiceLangFromHeader,
  type VoiceLang,
  type VoicePlayback,
} from "./voicePacing";
import {
  SOUND_START_POLL_MS,
  WAKE_CONFIRM_TIMEOUT_MS,
  normalizeAudioState,
  reportVoiceDiag,
  type AudioStateLabel,
  type VoiceLineSource,
  type VoiceStopReason,
} from "./voiceDiagnostics";
import {
  VOICE_VOLUME_TUNABLES,
  clampVolume,
  effectiveGain,
} from "./voiceVolume";

export type PendingSpeech = {
  url: string;
  replyId?: number;
  source: VoiceLineSource;
  /** The line was cut because the audio clock froze: replay it fresh on tap. */
  stalled?: boolean;
};

export type PlayMeta = {
  replyId?: number;
  source?: VoiceLineSource;
  /** When false (e.g. a direct Replay tap), do not queue "Tap to hear her" if blocked. */
  allowTapFallback?: boolean;
};

export type PlayResult = "started" | "blocked" | "stopped";

export type SpeechPlayerCallbacks = {
  onSpeakingChange: (speaking: boolean) => void;
  onAmplitude: (value: number) => void;
  /** The first sound of a line can be heard. Once per play(), never for a pause mid-line. */
  onSoundStart?: (url: string) => void;
  onError?: (message: string) => void;
  /** 0..1 while her voice is being prepared before it can play; null when not waiting. */
  onPreparing?: (progress: number | null) => void;
  /** Non-null when a line is held ready for a "Tap to hear her" gesture. */
  onPendingChange?: (pending: PendingSpeech | null) => void;
  /** Override wake confirmation timeout in ms (defaults to WAKE_CONFIRM_TIMEOUT_MS). */
  resumeTimeoutMs?: number;
};

// ---- TUNABLES ---------------------------------------------------------------
const PLAYBACK_FAILED = "Speech playback failed. Check the TTS server and try again.";
// A wait shorter than this shows no "preparing" bar (no flicker on a fast PC).
const SHOW_PREPARING_MS = 400;
// Scheduling slack when (re)starting: the first piece plays this far ahead.
const START_LEAD_S = 0.04;
// Stall watchdog: the page is visible and the first piece was due this long ago,
// but the audio clock moved less than STALL_MIN_CLOCK_RATIO of real time (Chrome
// can say "running" while its clock is frozen) -> stop and offer "Tap to hear her".
const STALL_TIMEOUT_MS = 1500;
const STALL_MIN_CLOCK_RATIO = 0.25;
// -----------------------------------------------------------------------------

type WavFormat = { channels: number; sampleRate: number; frameBytes: number; dataOffset: number };

type ScheduledSpan = { at: number; duration: number };

type Line = {
  generation: number;
  url: string;
  replyId?: number;
  source: VoiceLineSource;
  allowTapFallback: boolean;
  requestedAtMs: number;
  /** The line's voice language (X-Amadeus-Voice-Lang header; missing = "ja"). */
  lang: VoiceLang;
  format: WavFormat | null;
  /** Raw bytes until the WAV header is understood (or the whole file, if it never is). */
  head: Uint8Array;
  /** Not a 16-bit PCM WAV: collect everything and decode at the end. */
  wholeFile: boolean;
  carry: Uint8Array;
  pending: Float32Array[][];
  pendingFrames: number;
  receivedFrames: number;
  decodedDuration: number;
  firstAt: number | null;
  lastAt: number | null;
  chars: number | null;
  contentLength: number | null;
  playing: boolean;
  started: boolean;
  /** True once context.currentTime actually reached the first scheduled buffer. */
  soundStarted: boolean;
  firstScheduledAt: number | null;
  /** performance.now() and context.currentTime when the first piece was scheduled. */
  scheduledAtMs: number | null;
  scheduledClock: number;
  completedDuration: number;
  /** Ran dry at least once: the length guess was too short. */
  ranDry: boolean;
  /** [seconds since the first sound, seconds received] after each piece. */
  arrivals: [number, number][];
  ended: boolean;
  waitingSince: number;
  preparingShown: boolean;
  resolveStart: (result: PlayResult) => void;
  rejectStart: (error: Error) => void;
};

/**
 * Plays her streamed speech through Web Audio and exposes a smoothed 0..1
 * amplitude for the Live2D lip sync.
 *
 * The line arrives as a WAV stream that the voice engine is still making.
 * The player reads it itself (instead of handing the address to an <audio>
 * element), so it decides WHEN to start: at once, once enough is ready that
 * the rest will arrive in time (voicePacing.ts), or when the whole line is
 * there - Settings -> Preferences -> Voice playback.
 */
export class SpeechPlayer {
  private readonly callbacks: SpeechPlayerCallbacks;
  private readonly resumeTimeoutMs: number;

  private context: AudioContext | null = null;
  private analyser: AnalyserNode | null = null;
  private gainNode: GainNode | null = null;
  private limiterNode: DynamicsCompressorNode | null = null;
  private samples: Uint8Array<ArrayBuffer> | null = null;
  private contextStateHandler: (() => void) | null = null;

  private mode: VoicePlayback = "smooth";
  private volumePercent: number = VOICE_VOLUME_TUNABLES.defaultVolume;
  private muted = false;
  private voiceEnabled = true;
  private line: Line | null = null;
  private pendingLine: PendingSpeech | null = null;
  private abort: AbortController | null = null;
  private sources = new Map<AudioBufferSourceNode, ScheduledSpan>();
  private nextTime = 0;

  private animationFrame = 0;
  private soundStartTimer: ReturnType<typeof setInterval> | null = null;
  private wakeCancels = new Set<() => void>();
  // The clock froze on the last line: the next gesture suspends + resumes it.
  private clockStalled = false;
  private speaking = false;
  private smoothedAmplitude = 0;
  private destroyed = false;
  // A line is loading or playing: set by play(), cleared only when it ends,
  // fails or is stopped - NOT by a mid-line pause while more is made, so a
  // streamed line counts as busy from request to last word.
  private busy = false;
  private generation = 0;
  private lastFrameTime = 0;

  constructor(callbacks: SpeechPlayerCallbacks) {
    this.callbacks = callbacks;
    this.resumeTimeoutMs = callbacks.resumeTimeoutMs ?? WAKE_CONFIRM_TIMEOUT_MS;
  }

  setPlayback(mode: VoicePlayback): void {
    this.mode = mode;
  }

  setVolume(percent: number): void {
    this.volumePercent = clampVolume(percent);
    this.applyGain();
  }

  setMuted(muted: boolean): void {
    const next = Boolean(muted);
    if (this.muted === next) return;
    this.muted = next;
    this.applyGain();
    if (next) {
      this.stop("other");
    }
  }

  setVoiceEnabled(enabled: boolean): void {
    const next = Boolean(enabled);
    if (this.voiceEnabled === next) return;
    this.voiceEnabled = next;
    if (!next) {
      this.stop("other");
    }
  }

  private applyGain(): void {
    const gain = this.gainNode;
    const context = this.context;
    if (!gain || !context) return;
    const target = effectiveGain(this.volumePercent, this.muted);
    try {
      if (typeof gain.gain.setTargetAtTime === "function") {
        gain.gain.setTargetAtTime(target, context.currentTime, VOICE_VOLUME_TUNABLES.rampSeconds);
      } else {
        gain.gain.value = target;
      }
    } catch {
      gain.gain.value = target;
    }
  }

  contextState(): AudioStateLabel {
    if (!this.context) return "none";
    return normalizeAudioState(this.context.state as string);
  }

  hasPending(): boolean {
    return this.pendingLine !== null && !this.destroyed;
  }

  getPending(): PendingSpeech | null {
    return this.destroyed ? null : this.pendingLine;
  }

  clearPending(): void {
    if (this.pendingLine === null) return;
    this.pendingLine = null;
    if (!this.destroyed) this.callbacks.onPendingChange?.(null);
  }

  private isContextRunning(): boolean {
    return this.context !== null && (this.context.state as string) === "running";
  }

  private ensureContext(): AudioContext | null {
    if (this.destroyed) return null;
    if (!this.context) {
      const context = new AudioContext();
      const analyser = context.createAnalyser();
      analyser.fftSize = 256;
      analyser.smoothingTimeConstant = 0;

      // Graph: source -> analyser -> gainNode -> limiter -> destination.
      // Placing gain AFTER analyser keeps Live2D lip-sync full-strength at any
      // volume; placing a soft limiter after gain keeps 101-150% boost clean.
      let gainNode: GainNode | null = null;
      let limiterNode: DynamicsCompressorNode | null = null;
      if (typeof context.createGain === "function") {
        gainNode = context.createGain();
        gainNode.gain.value = effectiveGain(this.volumePercent, this.muted);
        analyser.connect(gainNode);
        if (typeof context.createDynamicsCompressor === "function") {
          limiterNode = context.createDynamicsCompressor();
          limiterNode.threshold.value = VOICE_VOLUME_TUNABLES.limiterThresholdDb;
          limiterNode.knee.value = VOICE_VOLUME_TUNABLES.limiterKneeDb;
          limiterNode.ratio.value = VOICE_VOLUME_TUNABLES.limiterRatio;
          limiterNode.attack.value = VOICE_VOLUME_TUNABLES.limiterAttackS;
          limiterNode.release.value = VOICE_VOLUME_TUNABLES.limiterReleaseS;
          gainNode.connect(limiterNode);
          limiterNode.connect(context.destination);
        } else {
          gainNode.connect(context.destination);
        }
      } else {
        analyser.connect(context.destination);
      }

      this.context = context;
      this.analyser = analyser;
      this.gainNode = gainNode;
      this.limiterNode = limiterNode;
      this.samples = new Uint8Array(analyser.fftSize);
      if (typeof context.addEventListener === "function") {
        const onStateChange = () => this.handleContextStateChange();
        this.contextStateHandler = onStateChange;
        context.addEventListener("statechange", onStateChange);
      }
    }
    return this.context;
  }

  private handleContextStateChange(): void {
    if (this.destroyed || !this.context) return;
    const state = this.contextState();
    const active = this.line;
    if (!active || state === "running") return;
    const hidden = typeof document !== "undefined" && document.visibilityState !== "visible";
    reportVoiceDiag(
      {
        event: "context_state",
        reply_id: active.replyId,
        source: active.source,
        state_after: state,
        reason: hidden ? "page_hidden" : "other",
        started: active.soundStarted,
        played_s: this.playedSeconds(active),
      },
      { bucketKey: active.generation, preferBeacon: hidden },
    );
  }

  /**
   * Ensure the single AudioContext exists and try to resume it when its state
   * is anything other than "running" (including iOS "interrupted").
   * Never blocks forever: resolves `true` only if the context is really
   * "running" within `timeoutMs`.
   */
  async prepare(timeoutMs: number = this.resumeTimeoutMs): Promise<boolean> {
    const context = this.ensureContext();
    if (!context) return false;
    if ((context.state as string) === "running") return true;
    if ((context.state as string) === "closed") return false;

    const waitMs = Math.max(0, timeoutMs);
    return new Promise<boolean>((resolve) => {
      let settled = false;
      let timer: ReturnType<typeof setTimeout> | null = null;

      const finish = () => {
        if (settled) return;
        settled = true;
        this.wakeCancels.delete(finish);
        if (timer !== null) {
          clearTimeout(timer);
          timer = null;
        }
        if (typeof context.removeEventListener === "function") {
          context.removeEventListener("statechange", onStateChange);
        }
        resolve(!this.destroyed && (context.state as string) === "running");
      };

      const onStateChange = () => {
        if ((context.state as string) === "running" || (context.state as string) === "closed") {
          finish();
        }
      };

      this.wakeCancels.add(finish);
      if (typeof context.addEventListener === "function") {
        context.addEventListener("statechange", onStateChange);
      }

      try {
        const res = context.resume();
        if (res && typeof res.then === "function") {
          res.then(
            () => {
              // Some browsers resolve resume() before or without switching to "running";
              // if already running, finish right away; otherwise wait for statechange/timeout.
              if (this.destroyed || (context.state as string) === "running") {
                finish();
              } else if (waitMs === 0) {
                finish();
              }
            },
            () => finish(),
          );
        } else {
          finish();
          return;
        }
      } catch {
        finish();
        return;
      }

      if (!settled) {
        timer = setTimeout(finish, waitMs);
      }
    });
  }

  /**
   * Best-effort wake triggered by page visibility returning or any user
   * pointer/key event. Fast no-op when already running; never throws.
   */
  wake(trigger: "visibility" | "gesture"): void {
    if (this.destroyed) return;
    if (trigger === "gesture" && this.clockStalled && this.context) {
      this.clockStalled = false;
      void this.kickClock();
      return;
    }
    if (this.isContextRunning()) return;
    // On visibility return, only wake an existing context (avoid creating one
    // before any gesture); on a real pointer/key gesture, create + unlock it.
    if (trigger === "visibility" && !this.context) return;
    const before = this.contextState();
    const started = performance.now();
    void this.prepare().then((running) => {
      if (this.destroyed) return;
      const after = this.contextState();
      if (before !== after || (trigger === "visibility" && !running)) {
        reportVoiceDiag({
          event: "context_state",
          state_before: before,
          state_after: after,
          woke: running,
          reason: trigger,
          wake_ms: Math.max(0, Math.round(performance.now() - started)),
        });
      }
    });
  }

  /** Restart a clock that says "running" but froze: suspend, then resume (time-boxed). */
  private async kickClock(): Promise<boolean> {
    const context = this.context;
    if (!context || this.destroyed) return false;
    try {
      await Promise.race([
        context.suspend(),
        new Promise((resolve) => setTimeout(resolve, this.resumeTimeoutMs)),
      ]);
    } catch {
      // ignore: resume below still runs
    }
    return this.prepare();
  }

  /**
   * Play a voice stream/clip. Confirms AudioContext is really "running" before
   * fetching; if still paused/interrupted, holds the line ready for
   * "Tap to hear her" instead of playing into a dead clock.
   */
  async play(url: string, meta: PlayMeta = {}): Promise<PlayResult> {
    if (this.destroyed) return "stopped";
    const stopReason: VoiceStopReason =
      meta.source === "replay"
        ? "replay"
        : meta.source === "touch"
          ? "touch"
          : meta.source === "tap_to_hear"
            ? "superseded"
            : "new_message";
    this.stop(stopReason);
    // Option 2A: while muted, skip fetching/generating new speech entirely.
    if (this.muted) return "stopped";
    // When the voice engine is turned off, skip live /speech/ synthesis requests
    // (saved recordings and pre-recorded clips can still play).
    if (!this.voiceEnabled && /\/speech\//.test(url)) return "stopped";
    const generation = this.generation;
    const source: VoiceLineSource = meta.source ?? "other";
    this.ensureContext();
    const stateBefore = this.contextState();
    const wakeStart = performance.now();
    const running = await this.prepare();
    const wakeMs = Math.max(0, Math.round(performance.now() - wakeStart));
    const stateAfter = this.contextState();

    if (this.destroyed || generation !== this.generation) return "stopped";

    reportVoiceDiag(
      {
        event: "line_arrived",
        reply_id: meta.replyId,
        source,
        state_before: stateBefore,
        state_after: stateAfter,
        woke: running,
        ...(stateBefore !== "running" ? { wake_ms: wakeMs } : {}),
      },
      { bucketKey: generation },
    );

    if (!running) {
      reportVoiceDiag(
        {
          event: "wake_failed",
          reply_id: meta.replyId,
          source,
          state: stateAfter,
          wake_ms: wakeMs,
        },
        { bucketKey: generation },
      );
      if (meta.allowTapFallback !== false) {
        this.setPending({ url, replyId: meta.replyId, source });
        reportVoiceDiag(
          {
            event: "tap_to_hear_shown",
            reply_id: meta.replyId,
            source,
            state: stateAfter,
          },
          { bucketKey: generation },
        );
      }
      return "blocked";
    }

    this.busy = true;
    const abort = new AbortController();
    this.abort = abort;
    const requestedAtMs = performance.now();

    let response: Response;
    try {
      response = await fetch(url, { signal: abort.signal });
    } catch (error) {
      if (this.isStale(generation)) return "stopped";
      reportVoiceDiag(
        {
          event: "stopped_early",
          reply_id: meta.replyId,
          source,
          reason: "error",
          started: false,
          played_s: 0,
        },
        { bucketKey: generation },
      );
      this.fail();
      throw error instanceof Error ? error : new Error(PLAYBACK_FAILED);
    }
    if (this.isStale(generation)) return "stopped";
    if (!response.ok || !response.body) {
      if (response.status === 503) {
        // Voice engine is intentionally turned off on the backend: stay quiet.
        this.fail();
        return "stopped";
      }
      reportVoiceDiag(
        {
          event: "stopped_early",
          reply_id: meta.replyId,
          source,
          reason: "error",
          started: false,
          played_s: 0,
        },
        { bucketKey: generation },
      );
      this.fail();
      throw new Error(PLAYBACK_FAILED);
    }

    // Which voice language this line was made in. Older backends send no
    // header - Japanese, and the learned values apply as before.
    const lang = voiceLangFromHeader(response.headers.get("X-Amadeus-Voice-Lang"));
    const chars = Number(response.headers.get("X-Amadeus-Voice-Chars"));
    const length = Number(response.headers.get("Content-Length"));
    const reader = response.body.getReader();

    return new Promise<PlayResult>((resolve, reject) => {
      const line: Line = {
        generation,
        url,
        replyId: meta.replyId,
        source,
        allowTapFallback: meta.allowTapFallback !== false,
        requestedAtMs,
        lang,
        format: null,
        head: new Uint8Array(0),
        wholeFile: false,
        carry: new Uint8Array(0),
        pending: [],
        pendingFrames: 0,
        receivedFrames: 0,
        decodedDuration: 0,
        firstAt: null,
        lastAt: null,
        chars: Number.isFinite(chars) && chars > 0 ? chars : null,
        contentLength: Number.isFinite(length) && length > 0 ? length : null,
        playing: false,
        started: false,
        soundStarted: false,
        firstScheduledAt: null,
        scheduledAtMs: null,
        scheduledClock: 0,
        completedDuration: 0,
        ranDry: false,
        arrivals: [],
        ended: false,
        waitingSince: performance.now(),
        preparingShown: false,
        resolveStart: resolve,
        rejectStart: reject,
      };
      this.line = line;
      void this.pump(line, reader);
    });
  }

  /**
   * Called from the "Tap to hear her" button click: resumes AudioContext and
   * plays the held line from the start.
   */
  async playPending(): Promise<PlayResult> {
    const held = this.pendingLine;
    if (!held || this.destroyed) {
      reportVoiceDiag({ event: "tap_to_hear_tapped", outcome: "stale" });
      return "stopped";
    }
    const running = await this.prepare();
    const stateAfter = this.contextState();
    if (this.destroyed || this.pendingLine !== held) {
      reportVoiceDiag({
        event: "tap_to_hear_tapped",
        reply_id: held.replyId,
        state: stateAfter,
        outcome: "stale",
      });
      return "stopped";
    }
    if (!running) {
      reportVoiceDiag({
        event: "tap_to_hear_tapped",
        reply_id: held.replyId,
        state: stateAfter,
        outcome: "still_blocked",
      });
      return "blocked";
    }
    this.clearPending();
    reportVoiceDiag({
      event: "tap_to_hear_tapped",
      reply_id: held.replyId,
      state: stateAfter,
      outcome: "played",
    });
    return this.play(held.url, {
      replyId: held.replyId,
      source: "tap_to_hear",
      allowTapFallback: true,
    });
  }

  /** Is a line loading or still being spoken? */
  isBusy(): boolean {
    return this.busy && !this.destroyed;
  }

  speechRevision(): number {
    return this.generation;
  }

  /** Report if the page is being hidden/unloaded while a line is active. */
  reportPageHide(): void {
    const active = this.line;
    if (!active || this.destroyed) return;
    this.checkSoundStarted(active);
    reportVoiceDiag(
      {
        event: "stopped_early",
        reply_id: active.replyId,
        source: active.source,
        reason: "page_hidden",
        started: active.soundStarted,
        played_s: this.playedSeconds(active),
        audio_s: this.audioSeconds(active),
        hidden: true,
      },
      { bucketKey: active.generation, preferBeacon: true },
    );
  }

  stop(reason: VoiceStopReason = "other"): void {
    this.generation++;
    this.busy = false;
    this.clearPending();
    this.abort?.abort();
    this.abort = null;
    this.stopSoundStartTimer();
    const line = this.line;
    this.line = null;
    if (line) {
      this.checkSoundStarted(line);
      reportVoiceDiag(
        {
          event: "stopped_early",
          reply_id: line.replyId,
          source: line.source,
          reason,
          started: line.soundStarted,
          played_s: this.playedSeconds(line),
          audio_s: this.audioSeconds(line),
        },
        { bucketKey: line.generation },
      );
      this.showPreparing(line, null);
      // A caller still awaiting the start: it was stopped, not broken.
      line.resolveStart("stopped");
    }
    for (const source of this.sources.keys()) {
      source.onended = null;
      try {
        source.stop();
      } catch {
        // already stopped
      }
      source.disconnect();
    }
    this.sources.clear();
    this.nextTime = 0;
    this.finishSpeaking();
  }

  private setPending(next: PendingSpeech | null): void {
    this.pendingLine = next;
    if (!this.destroyed) this.callbacks.onPendingChange?.(next);
  }

  private isStale(generation: number): boolean {
    return this.destroyed || generation !== this.generation;
  }

  private audioSeconds(line: Line): number {
    if (line.format && line.receivedFrames > 0) {
      return line.receivedFrames / line.format.sampleRate;
    }
    return line.decodedDuration;
  }

  private playedSeconds(line: Line): number {
    let total = line.completedDuration;
    const now = this.context ? this.context.currentTime : 0;
    for (const span of this.sources.values()) {
      if (now > span.at) {
        total += Math.min(span.duration, now - span.at);
      }
    }
    return Math.max(0, total);
  }

  /** How much of this line she has said, 0..1. Null before its first sound and when it is over. */
  progress(url: string): number | null {
    const line = this.line;
    if (!line || line.url !== url || !line.soundStarted) return null;
    const ready = this.audioSeconds(line);
    const total = line.ended ? ready : Math.max(ready, this.estimateTotal(line) ?? 0);
    return total > 0 ? Math.min(1, this.playedSeconds(line) / total) : 0;
  }

  private checkSoundStarted(line: Line): void {
    if (line.soundStarted || line.firstScheduledAt === null || !this.context) return;
    if (this.context.currentTime >= line.firstScheduledAt) {
      line.soundStarted = true;
      this.stopSoundStartTimer();
      reportVoiceDiag(
        {
          event: "sound_started",
          reply_id: line.replyId,
          source: line.source,
          delay_ms: Math.max(0, Math.round(performance.now() - line.requestedAtMs)),
        },
        { bucketKey: line.generation },
      );
      // stop() also comes by here, for a line that is already over.
      if (this.line === line) this.callbacks.onSoundStart?.(line.url);
    }
  }

  private startSoundStartTimer(line: Line): void {
    if (this.soundStartTimer !== null || typeof window === "undefined") return;
    this.soundStartTimer = setInterval(() => {
      if (this.line !== line || this.destroyed) {
        this.stopSoundStartTimer();
        return;
      }
      this.checkSoundStarted(line);
      if (!line.soundStarted) this.checkStall(line);
    }, SOUND_START_POLL_MS);
  }

  /** Watchdog: the first piece is overdue and the clock is (nearly) frozen. */
  private checkStall(line: Line): void {
    if (!this.context || line.scheduledAtMs === null || this.line !== line) return;
    if (typeof document !== "undefined" && document.visibilityState !== "visible") {
      // Hidden pages may legitimately pause: measure again from when it is back.
      line.scheduledAtMs = performance.now();
      line.scheduledClock = this.context.currentTime;
      return;
    }
    const elapsedMs = performance.now() - line.scheduledAtMs;
    if (elapsedMs < STALL_TIMEOUT_MS) return;
    const clockMovedMs = (this.context.currentTime - line.scheduledClock) * 1000;
    if (clockMovedMs >= elapsedMs * STALL_MIN_CLOCK_RATIO) return;
    const held: PendingSpeech = {
      url: line.url,
      replyId: line.replyId,
      source: line.source,
      stalled: true,
    };
    const state = this.contextState();
    this.stop("stall");
    this.clockStalled = true;
    if (line.allowTapFallback) {
      this.setPending(held);
      reportVoiceDiag(
        { event: "tap_to_hear_shown", reply_id: line.replyId, source: line.source, state, reason: "stall" },
        { bucketKey: line.generation },
      );
    }
  }

  private stopSoundStartTimer(): void {
    if (this.soundStartTimer !== null) {
      clearInterval(this.soundStartTimer);
      this.soundStartTimer = null;
    }
  }

  private fail(message?: string): void {
    this.busy = false;
    this.line = null;
    this.stopSoundStartTimer();
    this.finishSpeaking();
    if (message && !this.destroyed) this.callbacks.onError?.(message);
  }

  private async pump(line: Line, reader: ReadableStreamDefaultReader<Uint8Array>): Promise<void> {
    try {
      for (;;) {
        const { done, value } = await reader.read();
        if (this.isStale(line.generation)) {
          void reader.cancel().catch(() => undefined);
          return;
        }
        if (done) break;
        if (value && value.length) this.receive(line, value);
      }
      line.ended = true;
      if (line.wholeFile || !line.format) {
        await this.decodeWhole(line);
      } else {
        this.learn(line);
        this.advance(line);
      }
    } catch (error) {
      if (this.isStale(line.generation)) return;
      this.showPreparing(line, null);
      this.checkSoundStarted(line);
      reportVoiceDiag(
        {
          event: "stopped_early",
          reply_id: line.replyId,
          source: line.source,
          reason: "error",
          started: line.soundStarted,
          played_s: this.playedSeconds(line),
          audio_s: this.audioSeconds(line),
        },
        { bucketKey: line.generation },
      );
      if (line.started) {
        // Cut off mid-line: whatever is already scheduled plays out.
        line.ended = true;
        if (this.sources.size === 0) this.endLine(line);
      } else {
        this.fail(PLAYBACK_FAILED);
        line.rejectStart(error instanceof Error ? error : new Error(PLAYBACK_FAILED));
      }
    }
  }

  private receive(line: Line, chunk: Uint8Array): void {
    if (line.wholeFile || !line.format) {
      line.head = concat(line.head, chunk);
      if (line.wholeFile) return;
      const parsed = parseWavHeader(line.head);
      if (parsed === "need-more") return;
      if (parsed === null) {
        line.wholeFile = true;
        return;
      }
      line.format = parsed;
      const rest = line.head.subarray(parsed.dataOffset);
      line.head = new Uint8Array(0);
      if (rest.length) this.addPcm(line, rest);
    } else {
      this.addPcm(line, chunk);
    }
    this.advance(line);
  }

  private addPcm(line: Line, bytes: Uint8Array): void {
    const format = line.format!;
    const all = line.carry.length ? concat(line.carry, bytes) : bytes;
    const frames = Math.floor(all.length / format.frameBytes);
    line.carry = all.slice(frames * format.frameBytes);
    if (!frames) return;
    const view = new DataView(all.buffer, all.byteOffset, frames * format.frameBytes);
    const channels: Float32Array[] = [];
    for (let c = 0; c < format.channels; c++) channels.push(new Float32Array(frames));
    for (let i = 0; i < frames; i++) {
      for (let c = 0; c < format.channels; c++) {
        channels[c][i] = view.getInt16((i * format.channels + c) * 2, true) / 32768;
      }
    }
    line.pending.push(channels);
    line.pendingFrames += frames;
    line.receivedFrames += frames;
    const now = performance.now();
    if (line.firstAt === null) line.firstAt = now;
    line.lastAt = now;
    line.arrivals.push([(now - line.firstAt) / 1000, line.receivedFrames / format.sampleRate]);
  }

  /** Start, carry on, or keep waiting - and keep the "preparing" bar current. */
  private advance(line: Line): void {
    if (this.isStale(line.generation) || !line.format || !this.context) return;
    if (line.playing) {
      this.flush(line);
      return;
    }
    const rate = line.format.sampleRate;
    const ahead = Math.max(0, this.nextTime - this.context.currentTime) + line.pendingFrames / rate;
    const total = this.estimateTotal(line);
    const keys = pacingKeys(line.lang);
    const leadRatio = readNumber(keys.lead);
    const decision = decide({
      mode: this.mode,
      received: line.receivedFrames / rate,
      ahead,
      elapsed: line.firstAt === null ? 0 : (performance.now() - line.firstAt) / 1000,
      total,
      ended: line.ended,
      priorRate: readNumber(keys.rate),
      // Only at the start of a line (a dry spell mid-line uses the speed).
      // A fast PC needs (almost) none: no wait at all below 0.15 s.
      lead: !line.ranDry ? leadFor(leadRatio, total ?? line.receivedFrames / rate) : null,
    });
    if (decision.go) {
      this.showPreparing(line, null);
      line.playing = true;
      this.flush(line);
    } else {
      this.showPreparing(line, decision.progress);
    }
    if (line.ended && line.pendingFrames === 0 && this.sources.size === 0) this.endLine(line);
  }

  private flush(line: Line): void {
    const context = this.context;
    const analyser = this.analyser;
    if (!context || !analyser || !line.format || line.pendingFrames === 0) return;
    const { channels, sampleRate } = line.format;
    const buffer = context.createBuffer(channels, line.pendingFrames, sampleRate);
    for (let c = 0; c < channels; c++) {
      const target = buffer.getChannelData(c);
      let offset = 0;
      for (const piece of line.pending) {
        target.set(piece[c], offset);
        offset += piece[c].length;
      }
    }
    line.pending = [];
    line.pendingFrames = 0;
    this.schedule(line, buffer);
  }

  private schedule(line: Line, buffer: AudioBuffer): void {
    const context = this.context!;
    if (!line.started && !this.isContextRunning()) {
      const state = this.contextState();
      this.busy = false;
      this.line = null;
      this.abort?.abort();
      this.abort = null;
      this.showPreparing(line, null);
      reportVoiceDiag(
        {
          event: "wake_failed",
          reply_id: line.replyId,
          source: line.source,
          state,
        },
        { bucketKey: line.generation },
      );
      if (line.allowTapFallback) {
        this.setPending({ url: line.url, replyId: line.replyId, source: line.source });
        reportVoiceDiag(
          {
            event: "tap_to_hear_shown",
            reply_id: line.replyId,
            source: line.source,
            state,
          },
          { bucketKey: line.generation },
        );
      }
      line.resolveStart("blocked");
      return;
    }
    const source = context.createBufferSource();
    source.buffer = buffer;
    source.connect(this.analyser!);
    const at = Math.max(this.nextTime, context.currentTime + START_LEAD_S);
    source.start(at);
    this.nextTime = at + buffer.duration;
    this.sources.set(source, { at, duration: buffer.duration });
    source.onended = () => this.pieceEnded(line, source);
    if (line.firstScheduledAt === null) {
      line.firstScheduledAt = at;
      line.scheduledAtMs = performance.now();
      line.scheduledClock = context.currentTime;
      this.startSoundStartTimer(line);
    }
    if (!line.started) {
      line.started = true;
      line.resolveStart("started");
    }
    this.startSpeaking();
  }

  private pieceEnded(line: Line, source: AudioBufferSourceNode): void {
    const span = this.sources.get(source);
    this.sources.delete(source);
    source.disconnect();
    if (span) line.completedDuration += span.duration;
    this.checkSoundStarted(line);
    if (this.isStale(line.generation) || this.sources.size > 0) return;
    if (line.ended && line.pendingFrames === 0) {
      this.endLine(line);
      return;
    }
    // Ran dry: more is still being made. Mouth closed; wait as at the start,
    // and stop trusting the length guess (it was too short).
    line.playing = false;
    line.ranDry = true;
    line.waitingSince = performance.now();
    this.finishSpeaking();
    this.advance(line);
  }

  /** Not a plain 16-bit WAV stream (or no header at all): decode it whole. */
  private async decodeWhole(line: Line): Promise<void> {
    const context = this.context;
    if (!context || !line.head.length) {
      this.showPreparing(line, null);
      this.endLine(line);
      return;
    }
    let buffer: AudioBuffer;
    try {
      buffer = await context.decodeAudioData(line.head.slice().buffer);
    } catch {
      if (this.isStale(line.generation)) return;
      this.showPreparing(line, null);
      reportVoiceDiag(
        {
          event: "stopped_early",
          reply_id: line.replyId,
          source: line.source,
          reason: "error",
          started: false,
          played_s: 0,
        },
        { bucketKey: line.generation },
      );
      this.fail(PLAYBACK_FAILED);
      line.rejectStart(new Error(PLAYBACK_FAILED));
      return;
    }
    if (this.isStale(line.generation)) return;
    line.decodedDuration = buffer.duration;
    this.showPreparing(line, null);
    line.playing = true;
    this.schedule(line, buffer);
  }

  private estimateTotal(line: Line): number | null {
    const format = line.format;
    if (!format) return null;
    if (line.contentLength !== null) {
      return Math.max(0, line.contentLength - format.dataOffset) / (format.frameBytes * format.sampleRate);
    }
    // A fresh browser (or a voice language it has not heard yet) falls back
    // to that language's TUNABLES start value (voicePacing).
    const keys = pacingKeys(line.lang);
    let guess = line.chars !== null
      ? lineLengthGuess(line.lang, line.chars, readNumber(keys.secPerChar))
      : null;
    if (line.ranDry) {
      // The guess was too short: count on at least half as much again as
      // what already arrived.
      const received = line.receivedFrames / format.sampleRate;
      guess = Math.max(guess ?? 0, received * 1.5);
    }
    return guess;
  }

  /** Remember this PC's voice speed and speech length (streamed lines only). */
  private learn(line: Line): void {
    if (line.contentLength !== null || !line.format || line.firstAt === null || line.lastAt === null) return;
    // Each voice language learns into its own keys (Japanese: the originals).
    const keys = pacingKeys(line.lang);
    const seconds = line.receivedFrames / line.format.sampleRate;
    const making = (line.lastAt - line.firstAt) / 1000;
    if (seconds >= 1.5 && making > 0.2) {
      writeNumber(keys.rate, blend(readNumber(keys.rate), seconds / making));
    }
    if (seconds >= 1 && line.chars) {
      writeNumber(keys.secPerChar, blend(readNumber(keys.secPerChar), seconds / line.chars));
    }
    if (seconds >= 1.5) {
      // Careful on purpose: a bigger head start wins at once, a smaller one
      // only half way (one lucky line must not bring the gaps back).
      const ratio = neededLead(line.arrivals) / seconds;
      const before = readNumber(keys.lead);
      const next = before === null ? ratio : Math.max(ratio, blend(before, ratio, 0.5));
      // 0 is never stored (readNumber ignores it): keep a tiny value instead.
      writeNumber(keys.lead, Math.max(next, 0.0001));
    }
  }

  private showPreparing(line: Line, progress: number | null): void {
    if (progress === null) {
      if (line.preparingShown) {
        line.preparingShown = false;
        this.callbacks.onPreparing?.(null);
      }
      return;
    }
    // Right away never waits on purpose: no bar for its dry spells.
    if (this.mode === "instant") return;
    // Nothing heard from the engine yet: that wait is "she is thinking", not
    // a slow voice. Count from the first sound (or the dry spell).
    if (!line.preparingShown) {
      if (line.firstAt === null) return;
      if (performance.now() - Math.max(line.waitingSince, line.firstAt) < SHOW_PREPARING_MS) return;
    }
    line.preparingShown = true;
    this.callbacks.onPreparing?.(progress);
  }

  private endLine(line: Line): void {
    if (this.line === line) this.line = null;
    this.busy = false;
    this.abort = null;
    this.stopSoundStartTimer();
    this.checkSoundStarted(line);
    reportVoiceDiag(
      {
        event: "line_finished",
        reply_id: line.replyId,
        source: line.source,
        started: line.soundStarted,
        played_s: this.playedSeconds(line),
        audio_s: this.audioSeconds(line),
      },
      { bucketKey: line.generation },
    );
    this.showPreparing(line, null);
    this.nextTime = 0;
    this.finishSpeaking();
    // A line with no sound at all still settles its caller.
    line.resolveStart(line.started ? "started" : "stopped");
  }

  private startSpeaking(): void {
    if (this.destroyed || this.speaking) return;
    this.speaking = true;
    this.lastFrameTime = performance.now();
    this.smoothedAmplitude = 0;
    this.callbacks.onSpeakingChange(true);
    this.updateAmplitude();
  }

  private updateAmplitude = (): void => {
    if (
      this.destroyed ||
      !this.speaking ||
      !this.analyser ||
      !this.samples
    ) {
      return;
    }
    if (this.line) this.checkSoundStarted(this.line);

    this.analyser.getByteTimeDomainData(this.samples);

    let sumSquares = 0;
    for (const sample of this.samples) {
      const normalized = (sample - 128) / 128;
      sumSquares += normalized * normalized;
    }

    const rms = Math.sqrt(sumSquares / this.samples.length);
    const target = Math.min(1, Math.max(0, rms - 0.012) * 11);
    const now = performance.now();
    const dt = Math.min((now - this.lastFrameTime) / 1000, 0.1);
    this.lastFrameTime = now;
    const smoothing = 1 - Math.exp(-dt / (target > this.smoothedAmplitude ? 0.028 : 0.067));
    this.smoothedAmplitude +=
      (target - this.smoothedAmplitude) * smoothing;

    this.callbacks.onAmplitude(this.smoothedAmplitude);
    this.animationFrame = requestAnimationFrame(this.updateAmplitude);
  };

  private finishSpeaking(): void {
    cancelAnimationFrame(this.animationFrame);
    this.animationFrame = 0;
    this.smoothedAmplitude = 0;
    this.callbacks.onAmplitude(0);

    if (this.speaking) {
      this.speaking = false;
      this.callbacks.onSpeakingChange(false);
    }
  }

  destroy(): void {
    if (this.destroyed) return;

    this.stop("destroyed");
    this.destroyed = true;
    for (const cancel of [...this.wakeCancels]) cancel();
    this.wakeCancels.clear();

    this.analyser?.disconnect();
    this.analyser = null;
    this.gainNode?.disconnect();
    this.gainNode = null;
    this.limiterNode?.disconnect();
    this.limiterNode = null;
    this.samples = null;

    if (this.context) {
      if (this.contextStateHandler && typeof this.context.removeEventListener === "function") {
        this.context.removeEventListener("statechange", this.contextStateHandler);
      }
      this.contextStateHandler = null;
      void this.context.close();
      this.context = null;
    }
  }
}

/** Seconds to wait after the first sound for a line of `total` seconds. */
function leadFor(ratio: number | null, total: number): number | null {
  if (ratio === null) return null;
  const lead = ratio * total;
  return lead < 0.15 ? null : lead + MARGIN_S;
}

function concat(a: Uint8Array, b: Uint8Array): Uint8Array {
  const out = new Uint8Array(a.length + b.length);
  out.set(a, 0);
  out.set(b, a.length);
  return out;
}

/**
 * The format of a 16-bit PCM WAV header; "need-more" until the start of the
 * sound data has arrived; null when this is not a 16-bit PCM WAV (decoded
 * whole instead). The size fields are ignored: a streamed line says "0" or
 * "0xFFFFFFFF" there (backend/tts.py _browser_stream).
 */
export function parseWavHeader(head: Uint8Array): WavFormat | null | "need-more" {
  if (head.length < 12) return "need-more";
  const ascii = (at: number) => String.fromCharCode(head[at], head[at + 1], head[at + 2], head[at + 3]);
  if (ascii(0) !== "RIFF" || ascii(8) !== "WAVE") return null;
  const view = new DataView(head.buffer, head.byteOffset, head.length);
  let pos = 12;
  let format: Omit<WavFormat, "dataOffset"> | null = null;
  while (pos + 8 <= head.length) {
    const id = ascii(pos);
    const size = view.getUint32(pos + 4, true);
    if (id === "fmt ") {
      if (pos + 8 + 16 > head.length) return "need-more";
      const audioFormat = view.getUint16(pos + 8, true);
      const channels = view.getUint16(pos + 10, true);
      const sampleRate = view.getUint32(pos + 12, true);
      const bits = view.getUint16(pos + 22, true);
      if ((audioFormat !== 1 && audioFormat !== 0xfffe) || bits !== 16 || !channels || !sampleRate) return null;
      format = { channels, sampleRate, frameBytes: channels * 2 };
    } else if (id === "data") {
      return format ? { ...format, dataOffset: pos + 8 } : null;
    }
    pos += 8 + size + (size % 2);
    if (pos > 4096) return null;
  }
  return head.length > 4096 ? null : "need-more";
}

function readNumber(key: string): number | null {
  try {
    const value = Number(localStorage.getItem(key));
    return Number.isFinite(value) && value > 0 ? value : null;
  } catch {
    return null;
  }
}

function writeNumber(key: string, value: number): void {
  try {
    if (Number.isFinite(value) && value > 0) localStorage.setItem(key, value.toFixed(4));
  } catch {
    // not saved: next line starts from the defaults again
  }
}

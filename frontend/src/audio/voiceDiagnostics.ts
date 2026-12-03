import { API_BASE } from "../api";

// ---- TUNABLES ---------------------------------------------------------------
/** Master switch for browser -> backend "[Voice]" diagnostic events. */
export const VOICE_DIAG_ENABLED = true;
/** Maximum diagnostic events sent per reply (or untracked line). */
export const MAX_EVENTS_PER_REPLY = 10;
/** How long to wait for AudioContext.resume() to reach "running" (ms). */
export const WAKE_CONFIRM_TIMEOUT_MS = 500;
/** Fallback poll interval while waiting for first audio buffer to play (ms). */
export const SOUND_START_POLL_MS = 100;
/** Bounded history of per-reply event counts kept in memory. */
export const TRACKED_REPLIES_CAP = 50;
// -----------------------------------------------------------------------------

export type VoiceDiagEventName =
  | "line_arrived"
  | "wake_failed"
  | "sound_started"
  | "line_finished"
  | "stopped_early"
  | "tap_to_hear_shown"
  | "tap_to_hear_tapped"
  | "replay_tapped"
  | "context_state";

export type VoiceDeviceKind = "phone" | "tablet" | "pc" | "unknown";

export type VoiceLineSource =
  | "reply"
  | "greeting"
  | "touch"
  | "attach"
  | "replay"
  | "aside"
  | "poke"
  | "regenerate"
  | "tap_to_hear"
  | "other";

export type AudioStateLabel =
  | "running"
  | "suspended"
  | "interrupted"
  | "closed"
  | "none"
  | "unknown";

export type VoiceStopReason =
  | "replay"
  | "new_message"
  | "touch"
  | "chat_switch"
  | "page_hidden"
  | "error"
  | "destroyed"
  | "superseded"
  | "visibility"
  | "gesture"
  | "stall"
  | "other";

export type VoiceDiagOutcome =
  | "ok"
  | "played"
  | "playing_saved"
  | "voicing"
  | "silent"
  | "audio_blocked"
  | "still_blocked"
  | "no_id"
  | "no_player"
  | "stale"
  | "superseded"
  | "failed"
  | "error";

export type VoiceDiagEvent = {
  event: VoiceDiagEventName;
  reply_id?: number;
  device?: VoiceDeviceKind;
  source?: VoiceLineSource;
  state?: AudioStateLabel;
  state_before?: AudioStateLabel;
  state_after?: AudioStateLabel;
  woke?: boolean;
  started?: boolean;
  reason?: VoiceStopReason;
  outcome?: VoiceDiagOutcome;
  delay_ms?: number;
  wake_ms?: number;
  played_s?: number;
  audio_s?: number;
  hidden?: boolean;
};

export type VoiceDiagOptions = {
  /** Group key for the per-reply cap when reply_id is unknown (e.g. line generation). */
  bucketKey?: string | number;
  /** Prefer navigator.sendBeacon (e.g. when the page is hiding). */
  preferBeacon?: boolean;
};

type DiagSink = (payload: VoiceDiagEvent, preferBeacon: boolean) => void;

const counts = new Map<string, number>();
let customSink: DiagSink | null = null;

/** Normalize a Web Audio AudioContextState (incl. Safari/iOS "interrupted"). */
export function normalizeAudioState(state: string | null | undefined): AudioStateLabel {
  if (!state) return "none";
  if (
    state === "running" ||
    state === "suspended" ||
    state === "interrupted" ||
    state === "closed"
  ) {
    return state;
  }
  return "unknown";
}

/** Coarse device class from userAgent (never sends the raw UA string). */
export function detectDeviceKind(ua?: string): VoiceDeviceKind {
  const source =
    ua ?? (typeof navigator !== "undefined" ? navigator.userAgent : "");
  if (!source) return "unknown";
  if (/ipad|tablet|playbook|silk/i.test(source) || (/android/i.test(source) && !/mobile/i.test(source))) {
    return "tablet";
  }
  if (/mobi|iphone|ipod|android.*mobile|windows phone/i.test(source)) {
    return "phone";
  }
  return "pc";
}

function isPageHidden(): boolean | undefined {
  if (typeof document === "undefined") return undefined;
  return document.visibilityState !== "visible";
}

function takeQuota(bucket: string): boolean {
  const used = counts.get(bucket) ?? 0;
  if (used >= MAX_EVENTS_PER_REPLY) return false;
  counts.set(bucket, used + 1);
  if (counts.size > TRACKED_REPLIES_CAP) {
    const oldest = counts.keys().next().value;
    if (oldest !== undefined) counts.delete(oldest);
  }
  return true;
}

function sendToBackend(payload: VoiceDiagEvent, preferBeacon: boolean): void {
  // Never hit the network (or a Node test's global fetch mock) outside a browser.
  if (typeof window === "undefined") return;
  const url = `${API_BASE}/voice/diag`;
  const body = JSON.stringify(payload);
  try {
    if (
      preferBeacon &&
      typeof navigator !== "undefined" &&
      typeof navigator.sendBeacon === "function" &&
      typeof Blob !== "undefined"
    ) {
      // text/plain is CORS-safelisted (no preflight/credentials failure across ports).
      const queued = navigator.sendBeacon(url, new Blob([body], { type: "text/plain" }));
      if (queued) return;
    }
    if (typeof fetch !== "function") return;
    void fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body,
      keepalive: true,
    }).catch(() => undefined);
  } catch {
    // Fire-and-forget: never disrupt playback or the page.
  }
}

/** Send one small diagnostic event to the backend (bounded, fire-and-forget). */
export function reportVoiceDiag(
  event: VoiceDiagEvent,
  options: VoiceDiagOptions = {},
): boolean {
  if (!VOICE_DIAG_ENABLED) return false;
  const bucket =
    event.reply_id != null
      ? `reply:${event.reply_id}`
      : options.bucketKey != null
        ? `line:${options.bucketKey}`
        : `misc:${event.event}`;
  if (!takeQuota(bucket)) return false;

  const hidden = event.hidden ?? isPageHidden();
  const payload: VoiceDiagEvent = {
    ...event,
    device: event.device ?? detectDeviceKind(),
    ...(hidden !== undefined ? { hidden } : {}),
  };

  if (customSink) {
    try {
      customSink(payload, Boolean(options.preferBeacon));
    } catch {
      // ignore sink errors
    }
    return true;
  }

  sendToBackend(payload, Boolean(options.preferBeacon));
  return true;
}

export function setVoiceDiagSinkForTest(sink: DiagSink | null): void {
  customSink = sink;
}

export function resetVoiceDiagStateForTest(): void {
  counts.clear();
}

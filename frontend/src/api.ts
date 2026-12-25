import { isCeremonyWaitLine } from "./greetingFlow";
import { codedMessage } from "./i18n";
import { currentDevice } from "./clientContext";
import type { ClientDevice } from "./clientContext";
import { normalizeSources } from "./sources";
import { normalizeThoughts, type Thoughts } from "./thoughts";
import { normalizeInnerThought, type InnerThought } from "./innerThought";
import type { SourceEntry } from "./sources";
import type { PictureInfo, RecalledAttachment } from "./attachments";
import type { TouchBurst, TouchMode } from "./touchBursts";
import type { TouchDetail } from "./touchMessages";
import type { TouchMenuMetadata } from "./touchMenu";
import { placeTouchOutcomes } from "./touchMessages";
import type { TouchOutcome } from "./touchMessages";

export type Conversation = {
  id: number;
  title: string;
  created_at?: string;
  updated_at?: string;
  group_id?: number | null;
  archived?: boolean;
};

export type ConversationGroup = { id: number; name: string };
export type ConversationList = {
  conversations: Conversation[];
  groups: ConversationGroup[];
  active_id: number;
};
export type ConversationOrganization = { group_id: number | null } | { archived: boolean };

export type MemoryMessage = {
  id?: number;
  role: string;
  content: string;
  created_at?: string;
  conversation_id?: number;
  client?: ClientDevice;
  request_id?: string;
  reply_to?: number;
  reply_outcome?: "cancelled" | "failed" | "dismissed";
  touch_outcome_id?: string;
  /** A local user bubble with no confirmed server row. */
  not_sent?: boolean;
  audio_url?: string;
  has_japanese?: boolean;
  /** Her spoken Japanese line (assistant rows; "" when none). */
  japanese?: string;
  active?: boolean;
  version?: number;
  total_versions?: number;
  /** Greetings only: false for a scripted first-launch line, which can
   *  never be regenerated. */
  greeting_regenerable?: boolean;
  version_ids?: number[];
  is_greeting?: boolean;
  /** The web pages / live data her reply used (web access ON); shown under it. */
  sources?: SourceEntry[];
  /** What went through her mind as she said this (Show her thoughts ON). */
  inner_thought?: InnerThought;
  /** It is still being written (waitForInnerThought fetches it). */
  inner_thought_pending?: boolean;
  /** The model's reasoning for this message (Show model reasoning ON). */
  thoughts?: Thoughts;
  /** How the translation of this message was thought out (Show model reasoning ON). */
  translation_thoughts?: Thoughts;
  /** What she read of a long document for this reply ("Read: Document 1: notes + pages 54-55"). */
  doc_reads?: string;
  recalled_attachments?: RecalledAttachment[];
  /** Her "hold on, let me check" line before a web answer (own line, no Regenerate). */
  is_aside?: boolean;
  is_touch?: boolean;
  touch_detail?: TouchDetail[];
  translation_failed?: boolean;
  /** Your message's pictures (user rows). */
  attachments?: PictureInfo[];
  /** Screen-only: her voice started before the display line arrived. */
  translating?: boolean;
  /** Screen-only (2026-11-19): the display line is waiting for a retry
   *  after a rate limit ("pending"), or never came ("failed" - the page
   *  offers "Translate again"). Her Japanese line is shown meanwhile. */
  translation?: "pending" | "failed";
};

export type MessageReply = {
  response: string;
  japanese?: string;
  speechUrl?: string;
  userId?: number;
  assistantId?: number;
  audioRelUrl?: string;
  conversationId?: number;
  /** The web pages / live data the reply used (web-ON replies). */
  sources?: SourceEntry[];
  /** Her passing thought behind this reply (Show her thoughts ON). */
  innerThought?: InnerThought;
  innerThoughtPending?: boolean;
  /** The model's reasoning for this reply (Show model reasoning ON). */
  thoughts?: Thoughts;
  /** How its translation was thought out (Show model reasoning ON). */
  translationThoughts?: Thoughts;
  /** What she read of a long document ("" / absent when none). */
  docReads?: string;
  recalledAttachments?: RecalledAttachment[];
};

/** The thoughts a new line of hers arrived with, as fields of its chat row
 *  (each only present while its switch is on). */
export function thoughtFields(
  reply: { innerThought?: InnerThought; innerThoughtPending?: boolean; thoughts?: Thoughts; translationThoughts?: Thoughts },
): Pick<MemoryMessage, "inner_thought" | "inner_thought_pending" | "thoughts" | "translation_thoughts"> {
  return {
    ...(reply.innerThought ? { inner_thought: reply.innerThought } : {}),
    ...(reply.innerThoughtPending ? { inner_thought_pending: true } : {}),
    ...(reply.thoughts ? { thoughts: reply.thoughts } : {}),
    ...(reply.translationThoughts ? { translation_thoughts: reply.translationThoughts } : {}),
  };
}

/** The thoughts fields of a backend answer, normalized (absent when none). */
export function readThoughtFields(data: { inner_thought?: unknown; inner_thought_pending?: unknown; thoughts?: unknown; translation_thoughts?: unknown }) {
  const innerThought = normalizeInnerThought(data.inner_thought);
  const thoughts = normalizeThoughts(data.thoughts);
  const translationThoughts = normalizeThoughts(data.translation_thoughts);
  return {
    ...(innerThought ? { innerThought } : {}),
    ...(!innerThought && data.inner_thought_pending === true ? { innerThoughtPending: true } : {}),
    ...(thoughts ? { thoughts } : {}),
    ...(translationThoughts ? { translationThoughts } : {}),
  };
}

// On the PC the backend is at 127.0.0.1:5050. Opened from another device through
// Tailscale (`tailscale serve`, https), the backend is the same host on port 8443.
// No window at all (the Node test runner) counts as local.
const REMOTE_BACKEND_PORT = 8443;
export const isLocalPage = typeof window === "undefined" ||
  ["127.0.0.1", "localhost", "[::1]", ""].includes(window.location.hostname);

export const API_BASE = isLocalPage
  ? "http://127.0.0.1:5050"
  : `${window.location.protocol}//${window.location.hostname}:${REMOTE_BACKEND_PORT}`;

export async function getPersonality(): Promise<string> {
  const data = await parseResponse(await fetch(`${API_BASE}/getPersonality`, { cache: "no-store" }));
  if (typeof data.personality !== "string") throw new Error("Could not read personality");
  return data.personality;
}

export async function setPersonality(personality: string): Promise<string> {
  const data = await parseResponse(await fetch(`${API_BASE}/setPersonality`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ personality }),
  }));
  if (typeof data.personality !== "string") throw new Error("Could not confirm saved personality");
  return data.personality;
}

// Files the user edited while a newer default shipped (personality / voice
// rules): Settings shows a one-time note for each.
export type DefaultNotice = { name: "personality" | "voice"; label: string };

export async function getDefaultNotices(): Promise<DefaultNotice[]> {
  const data = await parseResponse(await fetch(`${API_BASE}/defaults/notices`, { cache: "no-store" }));
  return Array.isArray(data.notices) ? (data.notices as DefaultNotice[]) : [];
}

export async function answerDefaultNotice(
  name: DefaultNotice["name"], choice: "use_new" | "keep_mine",
): Promise<string> {
  const data = await parseResponse(await fetch(`${API_BASE}/defaults/answer`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name, choice }),
  }));
  return typeof data.backup === "string" ? data.backup : "";
}

export async function getApiKeyStatus(): Promise<boolean> {
  const response = await fetch(`${API_BASE}/api_key_status`, { cache: "no-store" });
  const data = await parseResponse(response);
  if (typeof data.configured !== "boolean") throw new Error("Could not read API key status");
  return data.configured;
}

export async function setApiKey(key: string): Promise<void> {
  await parseResponse(await fetch(`${API_BASE}/set_key`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ key }),
  }));
}

export const REPLY_BUSY = "She's still answering...";
export class ReplyConflict extends Error {
  constructor(readonly code: "reply_busy" | "reply_interrupted") {
    super(code === "reply_busy" ? REPLY_BUSY : "She didn't answer");
  }
}

async function parseResponse(response: Response) {
  const data = await response.json().catch(() => ({}));

  if (!response.ok) {
    if (response.status === 409 && (data.code === "reply_busy" || data.code === "reply_interrupted")) {
      throw new ReplyConflict(data.code);
    }
    throw new Error(codedMessage(data, `Request failed (${response.status})`));
  }

  return data;
}

export type MessageTurn = {
  /** Resolves at the voice event or when a combined reply arrives. */
  reply: MessageReply;
  /** Display text arrives with a combined reply or after the voice event.
   * Japanese display can reuse the source, which also serves as fallback. */
  text: Promise<string>;
  /** Resolves when the backend says the display line is waiting for a
   *  retry after a rate limit (voice-first only; otherwise never). */
  pending: Promise<void>;
  /** Resolves with the text: true when no display line came (the text is
   *  then her Japanese line). */
  translationFailed: Promise<boolean>;
  /** True when a final reply or translation frame arrived. */
  complete: Promise<boolean>;
  /** After `text`: how that display line was thought out (voice-first,
   *  Show model reasoning on); undefined when none came. */
  textThoughts?: () => Thoughts | undefined;
  /** Her passing thought: written beside the display line, so it comes with it. */
  textInnerThought?: () => Pick<MessageReply, "innerThought" | "innerThoughtPending">;
};

/** What a live web-ON reply reports while it is being written. */
export type StreamHooks = {
  onTranslationError?: (message: string) => void;
  /** A real step: "Searching the web: ...", "Reading game8.co...", ... */
  onStatus?: (text: string, step: string) => void;
  onReady?: (jobId: string, userId?: number) => void;
  onCommitted?: () => void;
  /** Her "hold on, let me check" line (saved; speak it at once). */
  onAside?: (aside: MessageReply) => void;
};

export async function sendMessage(
  userInput: string, hooks: StreamHooks = {}, attachmentIds: number[] = [],
  voiceEarly = false, options?: { conversationId: number; requestId: string; signal?: AbortSignal; voiceMuted?: boolean },
): Promise<MessageTurn> {
  const response = await fetch(`${API_BASE}/`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
    },
    body: JSON.stringify({
      user_input: userInput,
      conversation_id: options?.conversationId,
      request_id: options?.requestId,
      ...(options ? { live_reply: true } : {}),
      client: currentDevice(),
      // The pictures sent with this message (uploaded when attached).
      ...(attachmentIds.length ? { attachment_ids: attachmentIds } : {}),
      // Her voice starts before the display line (Voice playback: Early /
      // Right away): on a processor voice the backend then writes the
      // display line after she has spoken, so the two never share the PC.
      ...(voiceEarly ? { voice_early: true } : {}),
      ...(options?.voiceMuted ? { voice_muted: true } : {}),
    }),
    signal: options?.signal,
  });

  return readMessageTurn(response, hooks);
}

export async function askAgain(
  conversationId: number, messageId: number, hooks: StreamHooks, voiceEarly: boolean,
  signal?: AbortSignal, voiceMuted = false,
): Promise<MessageTurn> {
  const response = await fetch(`${API_BASE}/conversations/${conversationId}/messages/${messageId}/ask-again`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      voice_early: voiceEarly,
      live_reply: true,
      ...(voiceMuted ? { voice_muted: true } : {}),
    }),
    signal,
  });
  return readMessageTurn(response, hooks);
}

async function readMessageTurn(response: Response, hooks: StreamHooks): Promise<MessageTurn> {
  // Voice-first sends "voice" before "text". A combined turn sends "reply".
  // Live streams can include progress. A replay can return saved JSON.
  const contentType = (response.headers.get("content-type") || "").toLowerCase();
  if (contentType.includes("text/event-stream")) {
    return await readVoiceFirstStream(response, hooks);
  }

  const data = await parseResponse(response);
  if (typeof data.response !== "string") {
    throw new Error("Backend returned an invalid response");
  }

  const reply = {
    response: data.response,
    japanese: typeof data.japanese === "string" ? data.japanese : undefined,
    speechUrl:
      typeof data.speech_id === "string"
        ? `${API_BASE}/speech/${encodeURIComponent(data.speech_id)}`
        : undefined,
    userId: typeof data.user_id === "number" ? data.user_id : undefined,
    assistantId: typeof data.assistant_id === "number" ? data.assistant_id : undefined,
    conversationId:
      typeof data.conversation_id === "number" ? data.conversation_id : undefined,
    sources: normalizeSources(data.sources),
    ...readThoughtFields(data),
    docReads: typeof data.doc_reads === "string" ? data.doc_reads : undefined,
    recalledAttachments: Array.isArray(data.recalled_attachments) ? data.recalled_attachments : undefined,
  };
  return { reply, text: Promise.resolve(reply.response), pending: new Promise<void>(() => undefined),
           translationFailed: Promise.resolve(false), complete: Promise.resolve(true) };
}

type VoiceFirstEvent = {
  phase?: string;
  job_id?: string;
  speech_id?: string;
  user_id?: number;
  assistant_id?: number;
  conversation_id?: number;
  response?: string;
  japanese?: string;
  step?: string;
  text?: string;
  message?: string;
  sources?: unknown;
  inner_thought?: unknown;
  inner_thought_pending?: unknown;
  thoughts?: unknown;
  translation_thoughts?: unknown;
  doc_reads?: string;
  recalled_attachments?: RecalledAttachment[];
  translation_failed?: boolean;
  incomplete?: boolean;
};

export class ReplyCancelled extends Error {
  constructor() { super("Response cancelled"); }
}

function replyFromEvent(event: VoiceFirstEvent, response: string): MessageReply {
  return {
    response,
    japanese: typeof event.japanese === "string" ? event.japanese : undefined,
    speechUrl:
      typeof event.speech_id === "string"
        ? `${API_BASE}/speech/${encodeURIComponent(event.speech_id)}`
        : undefined,
    userId: typeof event.user_id === "number" ? event.user_id : undefined,
    assistantId: typeof event.assistant_id === "number" ? event.assistant_id : undefined,
    conversationId:
      typeof event.conversation_id === "number" ? event.conversation_id : undefined,
    ...(typeof event.doc_reads === "string" && event.doc_reads ? { docReads: event.doc_reads } : {}),
    ...(Array.isArray(event.recalled_attachments) ? { recalledAttachments: event.recalled_attachments } : {}),
    ...readThoughtFields(event),
  };
}

function eventStreamReader(response: Response) {
  const reader = response.body?.getReader();
  if (!reader) {
    throw new Error("This browser does not support streaming responses");
  }
  return reader;
}

async function* readSseEvents<T>(reader: ReadableStreamDefaultReader<Uint8Array>) {
  const decoder = new TextDecoder();
  let buffer = "";
  try {
    for (;;) {
      const { done, value } = await reader.read();
      if (done) return;
      buffer += decoder.decode(value, { stream: true });
      // Events are "data: <json>" frames terminated by a blank line.
      let cut: number;
      while ((cut = buffer.indexOf("\n\n")) !== -1) {
        const frame = buffer.slice(0, cut);
        buffer = buffer.slice(cut + 2);
        for (const line of frame.split("\n")) {
          if (!line.startsWith("data: ")) continue;
          let event: T;
          try {
            event = JSON.parse(line.slice(6)) as T;
          } catch {
            continue;
          }
          if (event && typeof event === "object") yield event;
        }
      }
    }
  } finally {
    reader.releaseLock();
  }
}

// A voice event releases the turn while the reader waits for display text.
// A combined reply settles both promises together. Web lookups can also
// report status and an aside before the reply.
export async function readVoiceFirstStream(
  response: Response, hooks: StreamHooks = {},
): Promise<MessageTurn> {
  if (!response.ok) {
    const data = await parseResponse(response);
    throw new Error(codedMessage(data, `Request failed (${response.status})`));
  }
  const reader = eventStreamReader(response);

  let resolveReply: ((reply: MessageReply) => void) | null = null;
  let rejectReply: ((error: unknown) => void) | null = null;
  let resolveText: ((text: string) => void) | null = null;
  const replyPromise = new Promise<MessageReply>((resolve, reject) => {
    resolveReply = resolve;
    rejectReply = reject;
  });
  const textPromise = new Promise<string>((r) => (resolveText = r));
  let resolvePending: (() => void) | null = null;
  const pendingPromise = new Promise<void>((r) => (resolvePending = r));
  let resolveFailed: ((failed: boolean) => void) | null = null;
  const failedPromise = new Promise<boolean>((r) => (resolveFailed = r));
  let textFailed = false;
  let completed = false;
  let resolveComplete!: (complete: boolean) => void;
  const complete = new Promise<boolean>((resolve) => { resolveComplete = resolve; });

  let reply: MessageReply | null = null;
  let text = "";
  let textThoughts: Thoughts | undefined;
  let textInnerThought: Pick<MessageReply, "innerThought" | "innerThoughtPending"> = {};
  let replySettled = false;
  let textSettled = false;

  const settleReply = () => {
    if (!replySettled && reply && resolveReply) {
      replySettled = true;
      resolveReply(reply);
    }
  };
  const settleText = (value: string) => {
    if (!textSettled && resolveText) {
      textSettled = true;
      resolveText(value);
      (resolveFailed as ((failed: boolean) => void) | null)?.(textFailed || !value);
    }
  };

  const pump = async () => {
    let failure: unknown = null;
    try {
      for await (const event of readSseEvents<VoiceFirstEvent>(reader)) {
        if (event.phase === "voice") {
          hooks.onCommitted?.();
          reply = replyFromEvent(event, "");
          settleReply();
        } else if (event.phase === "text_pending") {
          (resolvePending as (() => void) | null)?.();
        } else if (event.phase === "text") {
          if (typeof event.response === "string") text = event.response;
          textThoughts = normalizeThoughts(event.translation_thoughts);
          const { innerThought, innerThoughtPending } = readThoughtFields(event);
          textInnerThought = { innerThought, innerThoughtPending };
          completed = typeof event.response === "string" && event.incomplete !== true;
          textFailed = event.translation_failed === true || !completed;
          if (event.message) hooks.onTranslationError?.(event.message);
          settleText(text);
        } else if (event.phase === "status") {
          if (typeof event.text === "string") hooks.onStatus?.(event.text, event.step ?? "");
        } else if (event.phase === "ready") {
          if (typeof event.job_id === "string") hooks.onReady?.(event.job_id, event.user_id);
        } else if (event.phase === "cancelled") {
          failure = new ReplyCancelled();
          break;
        } else if (event.phase === "aside") {
          if (typeof event.response === "string") {
            hooks.onAside?.(replyFromEvent(event, event.response));
          }
        } else if (event.phase === "reply") {
          hooks.onCommitted?.();
          const full = typeof event.response === "string" ? event.response : "";
          completed = typeof event.response === "string";
          reply = { ...replyFromEvent(event, full), sources: normalizeSources(event.sources) };
          text = full;
          settleReply();
          settleText(full);
        } else if (event.phase === "error") {
          failure = new Error(codedMessage(event, "The reply failed. Please try again."));
        }
      }
    } catch (error) {
      failure = error;
    } finally {
      resolveComplete(completed);
    }
    // The server always sends both events (the text event is bounded by a
    // server-side timeout and then carries her Japanese line). If the stream
    // ends early, the display text falls back to her Japanese line, and a
    // missing voice phase surfaces as an error.
    settleReply();
    settleText(text || reply?.japanese || "");
    if (!replySettled && rejectReply) {
      replySettled = true;
      (rejectReply as (error: unknown) => void)(
        failure ?? new Error("The backend stream ended before the voice event"));
    }
  };
  void pump();

  const resolvedReply = await replyPromise;
  return { reply: resolvedReply, text: textPromise, pending: pendingPromise,
           translationFailed: failedPromise, complete, textThoughts: () => textThoughts,
           textInnerThought: () => textInnerThought };
}

/** Rebuild display text from the stored Japanese reply (with how the new
 *  translation was thought out, while Show model reasoning is on). */
export async function translateMessage(
  messageId: number,
): Promise<{ text: string; translationThoughts?: Thoughts }> {
  const data = await parseResponse(await fetch(`${API_BASE}/messages/${messageId}/translate`, {
    method: "POST",
  }));
  if (typeof data.response !== "string") throw new Error("Backend returned an invalid response");
  const { translationThoughts } = readThoughtFields(data);
  return { text: data.response, ...(translationThoughts ? { translationThoughts } : {}) };
}

/** A reply shown without its display line: still waiting for a retry, or
 *  failed (also an older reply saved with her Japanese line as its text). */
export function untranslatedState(m: MemoryMessage): "pending" | "failed" | null {
  if (m.role === "user" || !m.japanese || m.translating) return m.translation === "pending" ? "pending" : null;
  if (m.translation) return m.translation;
  if (m.translation_failed) return "failed";
  const text = (m.content || "").trim();
  if (!text || (!m.is_touch && text === m.japanese.trim())) return "failed";
  return null;
}

export type GreetingReply = {
  ready: boolean;
  reason?: string;
  response?: string;
  speechUrl?: string;
  assistantId?: number;
  conversationId?: number;
  /** Where the first-launch ceremony stands ("intro" | "connecting" |
   *  "done"); absent from backends that predate the ceremony. */
  ceremony?: string;
  /** Which line this report carries: "intro" | "trying" | "reminder"
   *  (ceremony wait-lines that do NOT finish the ceremony), "wake" |
   *  "fallback" (ceremony finished), or absent (ordinary greeting). */
  kind?: string;
  /** A first-launch WAIT line (spoken, the ceremony goes on, the box stays
   *  locked) - newer backends flag every such line, incl. the built-in ones. */
  wait?: boolean;
  /** True when the user sent a message while the greeting was being
   *  written: the backend dropped the line (not an error, no retry). */
  superseded?: boolean;
  busy?: boolean;
  /** Her thoughts for the line and its translation's (Show model reasoning ON). */
  thoughts?: Thoughts;
  translationThoughts?: Thoughts;
};

async function fetchGreetingReport(
  path: string,
  body: Record<string, unknown> = {},
): Promise<GreetingReply> {
  const response = await fetch(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ ...body, client: currentDevice() }),
  });
  const data = await parseResponse(response);
  if (typeof data.ready !== "boolean") {
    throw new Error("Backend returned an invalid greeting report");
  }
  const ceremony = typeof data.ceremony === "string" ? data.ceremony : undefined;
  if (!data.ready) {
    // A fixed first-launch wait-line (intro / trying / need_name / ...) ships in the
    // report even while the model is DOWN: those lines need no model, and on a
    // fresh install the model is down until the user connects it - which is
    // exactly what the intro line teaches. Carry the line through instead of
    // dropping it (2026-10-07: the fresh-box run lost the welcome this way).
    // Every such line counts - the backend flags them all with wait=true
    // (2026-10-24 VM test: the new "name received" line and the built-in
    // waiting lines were dropped here, only the three named ones passed).
    const kind = typeof data.kind === "string" ? data.kind : undefined;
    const wait = data.wait === true;
    const isWaitLine =
      isCeremonyWaitLine(kind, wait) && typeof data.response === "string";
    if (!isWaitLine) {
      return {
        ready: false,
        reason: typeof data.reason === "string" ? data.reason : undefined,
        ceremony,
        superseded: data.superseded === true,
        busy: data.busy === true,
      };
    }
    return {
      ready: false,
      reason: typeof data.reason === "string" ? data.reason : undefined,
      response: data.response,
      speechUrl:
        typeof data.speech_id === "string"
          ? `${API_BASE}/speech/${encodeURIComponent(data.speech_id)}`
          : undefined,
      assistantId: typeof data.assistant_id === "number" ? data.assistant_id : undefined,
      conversationId:
        typeof data.conversation_id === "number" ? data.conversation_id : undefined,
      ceremony,
      kind,
      wait,
    };
  }
  if (typeof data.response !== "string") {
    throw new Error("Backend returned an invalid greeting");
  }
  return {
    ready: true,
    response: data.response,
    speechUrl:
      typeof data.speech_id === "string"
        ? `${API_BASE}/speech/${encodeURIComponent(data.speech_id)}`
        : undefined,
    assistantId: typeof data.assistant_id === "number" ? data.assistant_id : undefined,
    conversationId:
      typeof data.conversation_id === "number" ? data.conversation_id : undefined,
    ceremony,
    kind: typeof data.kind === "string" ? data.kind : undefined,
    wait: data.wait === true,
    ...readThoughtFields(data),
  };
}

export async function getGreeting(
  justSaved = false, restarted = false, conversationId?: number | null,
): Promise<GreetingReply> {
  // just_saved tells the backend the user JUST saved connection settings
  // (a fresh attempt: re-say "checking the line", restart its reminder
  // clock) - the 30 s probes send nothing. restarted: the page reloaded
  // after a restart from Settings, so she says she is back.
  return fetchGreetingReport(`${API_BASE}/greet`, {
    conversation_id: conversationId ?? undefined,
    ...(justSaved ? { just_saved: true } : {}),
    ...(restarted ? { restarted: true } : {}),
  });
}

/** How many seconds after her last startup greeting a reopen, refresh, or
 *  reconnect of the app keeps that greeting instead of a new one
 *  (0 = always greet). Rejects against an older backend without the route. */
export async function getGreetingCooldown(): Promise<number> {
  const data = await parseResponse(await fetch(`${API_BASE}/greetingCooldown`, { cache: "no-store" }));
  if (typeof data.value !== "number") {
    throw new Error("Backend returned an invalid greeting cooldown");
  }
  return data.value;
}

export async function setGreetingCooldown(seconds: number): Promise<number> {
  const data = await parseResponse(await fetch(`${API_BASE}/greetingCooldown`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ value: seconds }),
  }));
  if (typeof data.value !== "number") {
    throw new Error("Backend returned an invalid greeting cooldown");
  }
  return data.value;
}

// Settings -> System (2026-11-01): her parts' live state and the restart.
export type UpdateStatus = {
  app_version: string | null;
  version: string | null;
  release: { tag: string; title: string; url: string; intro: string; banner: string | null } | null;
  unseen: boolean;
  checked_at: string | null;
  check_error: boolean;
  check_at_start: boolean;
  can_update: boolean;
  update_session: string;
  update_restarting: boolean;
  update_download_failed: boolean;
};

const UPDATE_API = `${API_BASE}/system/update`;

export async function getUpdateStatus(signal?: AbortSignal): Promise<UpdateStatus> {
  return parseResponse(await fetch(UPDATE_API, { cache: "no-store", signal }));
}

async function postUpdate(path: string, body: object = {}) {
  return parseResponse(await fetch(`${UPDATE_API}/${path}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  }));
}

export const checkForUpdates = (): Promise<UpdateStatus> => postUpdate("check");
export const markUpdateSeen = (tag: string): Promise<UpdateStatus> => postUpdate("seen", { tag });
export const setCheckAtStart = (enabled: boolean): Promise<UpdateStatus> =>
  postUpdate("preferences", { check_at_start: enabled });
export const startUpdate = (): Promise<{ ok: true; update_session: string }> => postUpdate("start");

export type PartState =
  "ready" | "offline" | "waiting" | "stopping" | "starting" | "failed" | "off" | "disabled";

export type RestartStatus = {
  state: "requested" | "running" | "done" | "partial" | "failed";
  started: number;
  finished: number | null;
  message: string;
  parts: Record<"brain" | "voice" | "memory", PartState>;
};

export type ServiceName = "decision" | "builtin" | "memory" | "voice";
export type ServiceAction = "load" | "unload";
export type Services = {
  control: boolean;
  decision: Pick<DecisionModelStatus, "device" | "state"> & { check: "idle" | "ok" | "fallback" };
  builtin: BuiltinServerState;
  inUse: boolean;
  memoryInstalled: boolean;
};

export async function serviceAction(part: ServiceName, action: ServiceAction) {
  await parseResponse(await fetch(API_BASE + "/system/service", {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ part, action }),
  }));
}

export type SystemStatus = {
  services?: Services;
  launcher: boolean;
  /** The launcher can shut everything down (Quit on the PC). */
  shutdown?: boolean;
  parts: Record<"brain" | "voice" | "memory", PartState>;
  restart: RestartStatus | null;
};

export async function getSystemStatus(): Promise<SystemStatus> {
  const data = await parseResponse(await fetch(`${API_BASE}/system/status`, { cache: "no-store" }));
  if (typeof data.launcher !== "boolean" || typeof data.parts !== "object" || !data.parts) {
    throw new Error("Backend returned an invalid status report");
  }
  return data as SystemStatus;
}

export async function requestRestart(): Promise<RestartStatus> {
  const data = await parseResponse(await fetch(`${API_BASE}/system/restart`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: "{}",
  }));
  return data.restart as RestartStatus;
}

export async function requestShutdown(): Promise<void> {
  await parseResponse(await fetch(`${API_BASE}/system/shutdown`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: "{}",
  }));
}

export type VoiceEngineState =
  "running" | "starting" | "stopping" | "off" | "offline" | "failed";

export type VoiceEngineStatus = {
  enabled: boolean;
  running: boolean;
  state: VoiceEngineState;
  launcher: boolean;
  message: string;
};

export async function getVoiceEngineStatus(): Promise<VoiceEngineStatus> {
  const data = await parseResponse(await fetch(`${API_BASE}/voice/engine`, { cache: "no-store" }));
  return {
    enabled: Boolean(data.enabled),
    running: Boolean(data.running),
    state: (typeof data.state === "string" ? data.state : "offline") as VoiceEngineState,
    launcher: Boolean(data.launcher),
    message: typeof data.message === "string" ? data.message : "",
  };
}

export async function setVoiceEngineEnabled(enabled: boolean): Promise<VoiceEngineStatus> {
  const data = await parseResponse(await fetch(`${API_BASE}/voice/engine`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ enabled }),
  }));
  return {
    enabled: Boolean(data.enabled),
    running: Boolean(data.running),
    state: (typeof data.state === "string" ? data.state : enabled ? "starting" : "stopping") as VoiceEngineState,
    launcher: Boolean(data.launcher),
    message: typeof data.message === "string" ? data.message : "",
  };
}

// Remote access through Tailscale (backend/remote_access.py). "funnel" is
// set whenever Funnel is on: her page would then be on the public internet.
export type RemoteAccess = { funnel?: boolean } & (
  | { state: "on"; address: string; backend: string }
  | { state: "partly"; host: string; page: boolean; backend: boolean }
  | { state: "off" | "missing" });

export type RemoteSetupResult =
  | { ok: true; access: RemoteAccess }
  | { ok: false; reason: "missing" }
  | { ok: false; reason: "enable"; link: string }
  | { ok: false; reason: "failed"; message: string };

export async function getRemoteAccess(): Promise<RemoteAccess> {
  return (await parseResponse(await fetch(`${API_BASE}/remote/access`, { cache: "no-store" }))) as RemoteAccess;
}

/** Runs the two fixed `tailscale serve` commands (on) or their "off" pair. PC only. */
export async function changeRemoteAccess(action: "on" | "off"): Promise<RemoteSetupResult> {
  return (await parseResponse(await fetch(`${API_BASE}/remote/setup`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ action }),
  }))) as RemoteSetupResult;
}

// "I'm here": the window is visible. Feeds her "last seen" (a greeting
// never mistakes a quiet visit for an absence). Fire-and-forget: a failed
// ping is simply skipped.
export async function sendPresence(conversationId?: number | null): Promise<void> {
  try {
    await fetch(`${API_BASE}/presence`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(typeof conversationId === "number" ? { conversation_id: conversationId } : {}),
    });
  } catch {
    // The backend may be down; the next ping tries again.
  }
}

// A new version of her latest greeting, written for the same moment. Errors
// (not her latest line, scripted, model down) throw with a plain message.
export async function regenerateGreeting(messageId: number, conversationId?: number): Promise<GreetingReply> {
  return fetchGreetingReport(`${API_BASE}/greetings/${messageId}/regenerate`,
    { conversation_id: conversationId });
}

// previousId = the tab the user LEFT. The client activates the target tab
// before asking for the greeting, so the backend can no longer see it.
export async function getConversationGreeting(
  id: number,
  previousId?: number | null,
): Promise<GreetingReply> {
  return fetchGreetingReport(
    `${API_BASE}/conversations/${id}/greet`,
    typeof previousId === "number" ? { previous_id: previousId } : {},
  );
}

// The user poked her (the Poke button or a tap on her shoulders): she starts
// talking in that tab. Same report shape as a greeting.
export async function pokeConversation(id: number): Promise<GreetingReply> {
  return fetchGreetingReport(`${API_BASE}/conversations/${id}/poke`, {});
}

// The user changed her outfit in Settings: she reacts naturally to what she
// is wearing now. Same report shape as a greeting.
export async function reactToOutfitChange(
  id: number,
  previousOutfit: string | null,
  outfit: string,
): Promise<GreetingReply> {
  return fetchGreetingReport(`${API_BASE}/conversations/${id}/outfit-reaction`, {
    previous_outfit: previousOutfit,
    outfit,
  });
}

export async function getMemory(conversationId?: number | null, signal?: AbortSignal): Promise<MemoryMessage[]> {
  const response = await fetch(`${API_BASE}/getMemory`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ conversation_id: conversationId ?? undefined }),
    signal,
  });

  const data = await parseResponse(response);
  const messages: MemoryMessage[] = Array.isArray(data.messages) ? data.messages : [];
  const outcomes = Array.isArray(data.touch_outcomes) ? data.touch_outcomes as TouchOutcome[] : [];
  return placeTouchOutcomes(messages.map((m) => {
    const withSources = m.sources === undefined ? m : { ...m, sources: normalizeSources(m.sources) };
    const { thoughts: rawThoughts, translation_thoughts: rawTranslation, inner_thought: rawInner,
      ...rest } = withSources;
    const inner = rawInner === undefined ? undefined : normalizeInnerThought(rawInner);
    const thoughts = rawThoughts === undefined ? undefined : normalizeThoughts(rawThoughts);
    const translation = rawTranslation === undefined ? undefined : normalizeThoughts(rawTranslation);
    return {
      ...rest,
      ...(inner ? { inner_thought: inner } : {}),
      ...(thoughts ? { thoughts } : {}),
      ...(translation ? { translation_thoughts: translation } : {}),
    };
  }), outcomes);
}

/** A touch reaction still running in the chat (shown again after a reload). */
export type TouchJob = {
  job_id: string; step: string; text?: string; slow?: boolean;
  detail: TouchDetail[]; retry_id?: string | null;
};

export async function getTouchJobs(conversationId: number, signal?: AbortSignal): Promise<TouchJob[]> {
  const data = await parseResponse(await fetch(`${API_BASE}/conversations/${conversationId}/touch-jobs`,
    { cache: "no-store", signal }));
  return Array.isArray(data.jobs) ? data.jobs as TouchJob[] : [];
}

export type ReplyStatus = {
  busy: boolean;
  state: "busy" | "done" | "interrupted" | "cancelled" | "failed" | "unknown";
  assistant_id?: number;
  job_id?: string | null;
  step?: string;
  text?: string;
  slow?: boolean;
};

export async function cancelReply(conversationId: number, jobId: string): Promise<{ state: string }> {
  return parseResponse(await fetch(
    `${API_BASE}/conversations/${conversationId}/reply-jobs/${encodeURIComponent(jobId)}/cancel`,
    { method: "POST" },
  ));
}

export async function dismissReplyOutcome(conversationId: number, messageId: number): Promise<void> {
  await parseResponse(await fetch(
    `${API_BASE}/conversations/${conversationId}/messages/${messageId}/reply-outcome`,
    { method: "DELETE" },
  ));
}

export async function getReplyStatus(
  conversationId: number, requestId?: string, signal?: AbortSignal,
): Promise<ReplyStatus> {
  const query = requestId ? `?request_id=${encodeURIComponent(requestId)}` : "";
  const timeout = new AbortController();
  const abort = () => timeout.abort();
  if (signal?.aborted) abort();
  signal?.addEventListener("abort", abort, { once: true });
  const timer = setTimeout(abort, 10_000);
  try {
    return await parseResponse(await fetch(`${API_BASE}/conversations/${conversationId}/reply-status${query}`,
      { cache: "no-store", signal: timeout.signal }));
  } finally {
    clearTimeout(timer);
    signal?.removeEventListener("abort", abort);
  }
}

export async function resetMemory(conversationId?: number): Promise<void> {
  const response = await fetch(`${API_BASE}/memory_reset`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
    },
    body: JSON.stringify({ conversation_id: conversationId ?? null }),
  });

  await parseResponse(response);
}

export async function getCurrentModel(): Promise<string> {
  const response = await fetch(`${API_BASE}/getCurrLLMModel`);

  const data = await parseResponse(response);
  return data.message ?? "";
}

export async function setModel(model: string): Promise<void> {
  const response = await fetch(`${API_BASE}/setLLMModel`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
    },
    body: JSON.stringify({
      model,
    }),
  });

  await parseResponse(response);
}

export async function getWebAccess(): Promise<boolean> {
  const data = await parseResponse(await fetch(`${API_BASE}/getWebAccess`, { cache: "no-store" }));
  if (typeof data.enabled !== "boolean") throw new Error("Could not read web access state");
  return data.enabled;
}

export async function setWebAccess(enabled: boolean): Promise<void> {
  await parseResponse(await fetch(`${API_BASE}/setWebAccess`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ enabled }),
  }));
}

/** How she reads pages after a search: "thorough" (reader mode, default) or
 *  "quick"; `effective` is what is used right now ("quick" on a model server
 *  that runs one task at a time) and `reason` says why, for Settings. */
export type WebReading = { mode: "thorough" | "quick"; effective: string; reason: string };

export async function getWebReading(): Promise<WebReading> {
  const data = await parseResponse(await fetch(`${API_BASE}/webReading`, { cache: "no-store" }));
  if (data.mode !== "thorough" && data.mode !== "quick") throw new Error("Could not read the web reading setting");
  return { mode: data.mode, effective: String(data.effective ?? ""), reason: String(data.reason ?? "") };
}

export async function setWebReading(mode: "thorough" | "quick"): Promise<void> {
  await parseResponse(await fetch(`${API_BASE}/webReading`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ mode }),
  }));
}

/** Settings -> Preferences -> Web video links behaviour (backend youtube.py). */
export type WebVideoMode = "auto" | "lightweight" | "download";

export async function getWebVideoMode(): Promise<WebVideoMode> {
  const data = await parseResponse(await fetch(`${API_BASE}/webVideoMode`, { cache: "no-store" }));
  if (data.mode !== "auto" && data.mode !== "lightweight" && data.mode !== "download") {
    return "auto";
  }
  return data.mode;
}

export async function setWebVideoMode(mode: WebVideoMode): Promise<WebVideoMode> {
  const data = await parseResponse(await fetch(`${API_BASE}/webVideoMode`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ mode }),
  }));
  if (data.mode !== "auto" && data.mode !== "lightweight" && data.mode !== "download") {
    return mode;
  }
  return data.mode;
}

/** Settings -> Preferences -> File recall check (backend decision_server.py):
 *  the decision model that picks which earlier file a message is about. */
export type DownloadInfo = {
  state: "idle" | "downloading" | "failed" | "done";
  percent: number;
  supported: boolean;
};

export async function decisionDownload(start: boolean): Promise<DownloadInfo> {
  const response = await fetch(`${API_BASE}/decisionModel/download`, start ? {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ action: "install" }),
  } : { cache: "no-store" });
  const info = await parseResponse(response);
  if (!["idle", "downloading", "failed", "done"].includes(info?.state) ||
      typeof info.supported !== "boolean" || !Number.isInteger(info.percent) ||
      info.percent < 0 || info.percent > 100) {
    throw new Error("Invalid download status");
  }
  return { state: info.state, percent: info.percent, supported: info.supported };
}

export type DecisionChoice = "auto" | "card" | "processor" | "off";
export type DecisionModelStatus = {
  state: "not_installed" | "off" | "loading" | "ready" | "failed";
  device: "card" | "processor" | "";
  note: string;
  choice: DecisionChoice;
  recommended: "card" | "processor" | "off";
  installed: boolean;
};

const DECISION_STATES = ["not_installed", "off", "loading", "ready", "failed"];
const DECISION_CHOICES = ["auto", "card", "processor", "off"];

export function toDecisionModelStatus(data: Record<string, unknown>): DecisionModelStatus {
  if (!DECISION_STATES.includes(data.state as string)) {
    throw new Error("Backend returned an invalid file recall status");
  }
  const device = data.device === "card" || data.device === "processor" ? data.device : "";
  const recommended = data.recommended === "card" || data.recommended === "processor" ? data.recommended : "off";
  return {
    state: data.state as DecisionModelStatus["state"],
    device,
    note: typeof data.note === "string" ? data.note : "",
    choice: DECISION_CHOICES.includes(data.choice as string) ? data.choice as DecisionChoice : "auto",
    recommended,
    installed: data.installed === true,
  };
}

export async function getDecisionModel(): Promise<DecisionModelStatus> {
  return toDecisionModelStatus(await parseResponse(await fetch(`${API_BASE}/decisionModel`, { cache: "no-store" })));
}

export async function setDecisionModel(choice: DecisionChoice): Promise<DecisionModelStatus> {
  return toDecisionModelStatus(await parseResponse(await fetch(`${API_BASE}/decisionModel`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ choice }),
  })));
}

/** Settings -> Preferences: cross-tab memory (backend cross_tab.py). */
export type CrossTab = { catch_up: boolean; search: boolean };

export async function getCrossTab(): Promise<CrossTab> {
  const data = await parseResponse(await fetch(`${API_BASE}/crossTab`, { cache: "no-store" }));
  return { catch_up: data.catch_up !== false, search: data.search !== false };
}

export async function setCrossTab(changes: Partial<CrossTab>): Promise<CrossTab> {
  const data = await parseResponse(await fetch(`${API_BASE}/crossTab`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(changes),
  }));
  return { catch_up: data.catch_up !== false, search: data.search !== false };
}

export type ReasoningLevel = "off" | "low" | "medium" | "high";
export type ReasoningKey = "replies_builtin" | "replies_custom" | "translations";
export type ReasoningInfo = Record<ReasoningKey, ReasoningLevel> & {
  /** Which brain is active: her replies' level is the one for this brain. */
  mode: "builtin" | "custom";
  custom_is_cloud: boolean;
  edit_rewrite_is_cloud?: boolean;
};

// Settings -> Connection -> Reasoning (replaced the Deep thinking switch).
export async function getReasoning(signal?: AbortSignal): Promise<ReasoningInfo> {
  return await parseResponse(await fetch(`${API_BASE}/reasoning`, { cache: "no-store", signal }));
}

export async function setReasoning(levels: Partial<Record<ReasoningKey, ReasoningLevel>>): Promise<ReasoningInfo> {
  return await parseResponse(await fetch(`${API_BASE}/reasoning`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(levels),
  }));
}

// Settings -> Show model reasoning (backend thoughts.py): off by default.
export async function getShowThoughts(signal?: AbortSignal): Promise<boolean> {
  const data = await parseResponse(await fetch(`${API_BASE}/show_thoughts`, { cache: "no-store", signal }));
  if (typeof data.on !== "boolean") throw new Error("Could not read the Show model reasoning setting");
  return data.on;
}

export async function setShowThoughts(on: boolean): Promise<boolean> {
  const data = await parseResponse(await fetch(`${API_BASE}/show_thoughts`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ on }),
  }));
  return data.on === true;
}

// Settings -> Show her thoughts (backend inner_thoughts.py): on by default.
export async function getShowInnerThoughts(signal?: AbortSignal): Promise<boolean> {
  const data = await parseResponse(await fetch(`${API_BASE}/inner_thoughts`, { cache: "no-store", signal }));
  if (typeof data.on !== "boolean") throw new Error("Could not read the Show her thoughts setting");
  return data.on;
}

export async function setShowInnerThoughts(on: boolean): Promise<boolean> {
  const data = await parseResponse(await fetch(`${API_BASE}/inner_thoughts`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ on }),
  }));
  return data.on === true;
}

/** Wait for a thought that is still being written. "pending" = not yet, ask
 *  again; undefined = there is none. */
export async function waitForInnerThought(messageId: number, hold = true): Promise<InnerThought | "pending" | undefined> {
  const data = await parseResponse(await fetch(
    `${API_BASE}/messages/${messageId}/inner_thought${hold ? "" : "?wait=0"}`, { cache: "no-store" }));
  return normalizeInnerThought(data.inner_thought) ?? (data.inner_thought_pending === true ? "pending" : undefined);
}

/** Ask her to show a thought she kept private. She may say no: that is an
 *  answer, not an error (an error means she was not asked). */
export async function askInnerThought(messageId: number): Promise<InnerThought> {
  const data = await parseResponse(await fetch(`${API_BASE}/messages/${messageId}/ask_thought`, { method: "POST" }));
  const thought = normalizeInnerThought(data.inner_thought);
  if (!thought) throw new Error("Backend returned an invalid response");
  return thought;
}

function readTouchMode(value: unknown): TouchMode {
  if (value === "natural" || value === "pre-recorded") return value;
  throw new Error("Invalid touch reaction setting");
}

export async function getTouchMode(): Promise<TouchMode> {
  const data = await parseResponse(await fetch(`${API_BASE}/touchReactionSetting`, { cache: "no-store" }));
  return readTouchMode(data.value);
}

export async function setTouchMode(value: TouchMode): Promise<TouchMode> {
  const data = await parseResponse(await fetch(`${API_BASE}/touchReactionSetting`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ value }),
  }));
  return readTouchMode(data.value);
}

type TouchAccepted = { detail: TouchDetail[]; joined: boolean; jobId?: string };
export type TouchReply = {
  reply: MessageReply & { assistantId: number; userId: number; japanese: string };
  detail?: TouchDetail[];
  translationFailed?: boolean;
};
type TouchSuperseded = { superseded: true; mode?: TouchMode };
type TouchResult = TouchReply | TouchSuperseded;

export class TouchRetryRequiresNatural extends Error {}

type TouchEvent = {
  phase?: string;
  touch_detail?: TouchDetail[];
  joined?: boolean;
  response?: string;
  response_id?: number;
  event_id?: number;
  conversation_id?: number;
  japanese?: string;
  translation_failed?: boolean;
  audio_url?: string;
  speech_id?: string;
  superseded?: boolean;
  mode?: unknown;
  message?: string;
  message_key?: string;
  job_id?: string;
  step?: string;
  text?: string;
  thoughts?: unknown;
  translation_thoughts?: unknown;
};

function readTouchSuperseded(data: TouchEvent): TouchSuperseded {
  if (data.superseded !== true) throw new Error("Touch reaction failed");
  return { superseded: true, mode: data.mode === undefined ? undefined : readTouchMode(data.mode) };
}

function readTouchReply(data: TouchEvent, conversationId: number): TouchReply {
  if (typeof data.response !== "string" || typeof data.response_id !== "number" ||
      typeof data.event_id !== "number" || data.conversation_id !== conversationId ||
      typeof data.japanese !== "string") {
    throw new Error("Invalid touch reaction response");
  }
  const audioRelUrl = typeof data.audio_url === "string" && data.audio_url.startsWith("/reaction_audio/")
    ? data.audio_url : undefined;
  const speechUrl = audioRelUrl ? `${API_BASE}${audioRelUrl}`
    : typeof data.speech_id === "string" ? `${API_BASE}/speech/${encodeURIComponent(data.speech_id)}`
    : undefined;
  return { reply: {
    response: data.response,
    japanese: data.japanese,
    speechUrl,
    userId: data.event_id,
    assistantId: data.response_id,
    conversationId,
    audioRelUrl,
    ...readThoughtFields(data),
  }, detail: Array.isArray(data.touch_detail) ? data.touch_detail : undefined,
    ...(data.translation_failed === true ? { translationFailed: true } : {}) };
}

export async function readTouchStream(
  response: Response, conversationId: number, onAccepted?: (accepted: TouchAccepted) => void,
  onStatus?: StreamHooks["onStatus"],
): Promise<TouchResult> {
  if (!response.ok) await parseResponse(response);
  for await (const event of readSseEvents<TouchEvent>(eventStreamReader(response))) {
    switch (event.phase) {
      case "accepted":
        if (!Array.isArray(event.touch_detail) || !event.touch_detail.length ||
            typeof event.joined !== "boolean") {
          throw new Error("Invalid touch acceptance");
        }
        onAccepted?.({ detail: event.touch_detail, joined: event.joined, jobId: event.job_id });
        break;
      case "status":
        if (typeof event.text === "string") onStatus?.(event.text, event.step ?? "");
        break;
      case "cancelled":
        throw new ReplyCancelled();
      case "reply":
        return readTouchReply(event, conversationId);
      case "superseded":
        return readTouchSuperseded(event);
      case "error":
        if (event.message_key === "error.touch_retry_requires_natural") {
          throw new TouchRetryRequiresNatural(codedMessage(event, "Touch reaction failed"));
        }
        throw new Error(codedMessage(event, "Touch reaction failed"));
    }
  }
  throw new Error("The backend stream ended before the touch reply");
}

export async function sendTouchReaction(
  conversationId: number,
  mode: TouchMode,
  bursts: TouchBurst[],
  afterUserId: number,
  interrupted: boolean,
  chestBurst?: TouchBurst,
  onAccepted?: (accepted: TouchAccepted) => void,
  onStatus?: StreamHooks["onStatus"],
): Promise<TouchResult> {
  const response = await fetch(`${API_BASE}/conversations/${conversationId}/touch`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      ...(mode === "natural" ? { bursts, chest_burst: chestBurst, stream: true,
        ...(onStatus ? { live_reply: true } : {}),
        interrupted: interrupted ? true : undefined } : { ...bursts[0], busy_taps: 0 }),
      mode, after_user_id: afterUserId,
    }),
  });
  if ((response.headers.get("content-type") || "").toLowerCase().includes("text/event-stream")) {
    return readTouchStream(response, conversationId, onAccepted, onStatus);
  }
  if (response.status === 409) return readTouchSuperseded(await response.json());
  return readTouchReply(await parseResponse(response), conversationId);
}

function touchOutcomeUrl(conversationId: number, id: string) {
  return `${API_BASE}/conversations/${conversationId}/touch-outcomes/${encodeURIComponent(id)}`;
}

export async function retryTouch(conversationId: number, id: string,
                                 onAccepted: (accepted: TouchAccepted) => void,
                                 onStatus: NonNullable<StreamHooks["onStatus"]>): Promise<TouchResult> {
  const response = await fetch(touchOutcomeUrl(conversationId, id), { method: "POST" });
  return readTouchStream(response, conversationId, onAccepted, onStatus);
}

export async function deleteTouchOutcome(conversationId: number, id: string): Promise<void> {
  await parseResponse(await fetch(touchOutcomeUrl(conversationId, id), { method: "DELETE" }));
}

// ---- TUNABLES: message edits ----
export const EDIT_SAVE_TIMEOUT_MS = 45_000;
export const EDIT_READ_TIMEOUT_MS = 10_000;

export type SavedMessageEdit = { content: string; japanese?: string; role?: string };
export class EditSaveRejected extends Error {}

export async function getSavedMessageEdit(conv: number, id: number): Promise<SavedMessageEdit> {
  return await parseResponse(await fetch(`${API_BASE}/memory/${id}?conversation_id=${conv}`, {
    cache: "no-store",
    signal: AbortSignal.timeout(EDIT_READ_TIMEOUT_MS),
  }));
}

/** Saves both the display text and, for her replies, the rewritten Japanese. */
export async function editMessage(id: number, content: string,
                                  controller: AbortController, timeoutMs = EDIT_SAVE_TIMEOUT_MS): Promise<SavedMessageEdit> {
  const timer = globalThis.setTimeout(() => controller.abort(), timeoutMs);
  try {
    const response = await fetch(`${API_BASE}/memory/${id}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ content }),
      signal: controller.signal,
    });
    const data = await response.json();
    if (!response.ok && typeof data?.message === "string") {
      throw new EditSaveRejected(codedMessage(data, "Could not save the edit"));
    }
    if (!response.ok || data?.status !== "ok") throw new Error("Could not save the edit");
    return { content: typeof data.content === "string" ? data.content : content,
      japanese: typeof data.japanese === "string" ? data.japanese : undefined };
  } finally {
    globalThis.clearTimeout(timer);
  }
}

export async function deleteMessage(id: number, keepAttachments = false): Promise<number[]> {
  const query = keepAttachments ? "?keep_attachments=1" : "";
  const data = await parseResponse(await fetch(`${API_BASE}/memory/${id}${query}`, { method: "DELETE" }));
  return Array.isArray(data.deleted_ids) ? data.deleted_ids : [id];
}

export type UndoResult = {
  /** "deleted_version" = a version of a multi-version line was removed for
   *  good and the version before it is now shown (UNDO_DELETES_VERSION). */
  action: "switch" | "deleted" | "deleted_version";
  deleted_id: number | null;
  activated_id?: number;
};

export async function undoLastReply(conversationId?: number | null): Promise<UndoResult | null> {
  const data = await parseResponse(await fetch(`${API_BASE}/memory/undo`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ conversation_id: conversationId ?? undefined }),
  }));
  if (typeof data.action !== "string") return null;
  return {
    action: data.action as UndoResult["action"],
    deleted_id: typeof data.deleted_id === "number" ? data.deleted_id : null,
    activated_id: typeof data.activated_id === "number" ? data.activated_id : undefined,
  };
}

export async function regenerate(hooks: StreamHooks = {}, conversationId?: number): Promise<MessageReply> {
  const response = await fetch(`${API_BASE}/regenerate`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ conversation_id: conversationId, client: currentDevice() }),
  });
  // Web ON: the same live stream as a new reply (status steps, then "reply").
  if ((response.headers.get("content-type") || "").toLowerCase().includes("text/event-stream")) {
    return (await readVoiceFirstStream(response, hooks)).reply;
  }
  const data = await parseResponse(response);
  if (typeof data.response !== "string") throw new Error("Backend returned an invalid response");
  return {
    response: data.response,
    speechUrl:
      typeof data.speech_id === "string"
        ? `${API_BASE}/speech/${encodeURIComponent(data.speech_id)}`
        : undefined,
    assistantId: typeof data.assistant_id === "number" ? data.assistant_id : undefined,
  };
}

export async function activateReplyVersion(messageId: number): Promise<number> {
  const data = await parseResponse(
    await fetch(`${API_BASE}/memory/versions/activate`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ message_id: messageId }),
    })
  );
  if (typeof data.activated_id !== "number") throw new Error("Could not switch reply version");
  return data.activated_id;
}

export async function regenerateMessageVoice(messageId: number): Promise<string> {
  const data = await parseResponse(
    await fetch(`${API_BASE}/memory/${messageId}/voice`, { method: "POST" })
  );
  if (typeof data.audio_url !== "string") throw new Error("Could not regenerate the voice line");
  return data.audio_url;
}

/** Replay one of her lines: its saved clip when there is one (audioUrl),
 *  else a stream of the same line (speechUrl) - first sound in seconds,
 *  and kept as the clip when heard to the end (2026-10-24). */
export async function speakMessage(
  messageId: number,
): Promise<{ audioUrl?: string; speechUrl?: string }> {
  const data = await parseResponse(
    await fetch(`${API_BASE}/memory/${messageId}/speak`, { method: "POST" })
  );
  if (data.silent === true) return {};
  if (typeof data.audio_url === "string") return { audioUrl: data.audio_url };
  if (typeof data.speech_id === "string") {
    return { speechUrl: `${API_BASE}/speech/${encodeURIComponent(data.speech_id)}` };
  }
  throw new Error("Could not replay the voice line");
}

export async function getVoiceRetention(): Promise<number> {
  const data = await parseResponse(await fetch(`${API_BASE}/getVoiceRetention`, { cache: "no-store" }));
  return typeof data.limit === "number" ? data.limit : 100;
}

export async function setVoiceRetention(limit: number): Promise<number> {
  const data = await parseResponse(
    await fetch(`${API_BASE}/setVoiceRetention`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ limit }),
    })
  );
  return typeof data.limit === "number" ? data.limit : limit;
}

// Null draft means untouched. Only an explicitly emptied field selects Automatic.
export function parsePromptCap(text: string): number | null | undefined {
  if (text === "") return null;
  if (!/^[0-9]+$/.test(text)) return undefined;
  const cap = Number(text);
  return cap >= 500 && cap <= 1_000_000 ? cap : undefined;
}

export async function getContextBudget(): Promise<number> {
  const info = await getContextBudgetInfo();
  return info.budget ?? info.defaultBudget;
}

export type ContextBudgetInfo = {
  budget: number | null;
  defaultBudget: number;
  replyReserve: number | null;
  usableInput: number | null;
  capIgnored: boolean;
  modelLimit: number | null;
  modelInputLimit: number | null;
  estimated: boolean;
  usesPromptCap: boolean;
};

export async function getContextBudgetInfo(): Promise<ContextBudgetInfo> {
  const data = await parseResponse(await fetch(`${API_BASE}/getContextBudget`, { cache: "no-store" }));
  if (!Number.isSafeInteger(data.default) || data.default <= 0 ||
      (data.budget !== null && !Number.isSafeInteger(data.budget))) {
    throw new Error("Could not load the prompt cap.");
  }
  return {
    budget: data.budget,
    defaultBudget: data.default,
    replyReserve: typeof data.reply_reserve === "number" ? data.reply_reserve : null,
    usableInput: typeof data.usable_input === "number" ? data.usable_input : null,
    capIgnored: data.cap_ignored === true,
    modelLimit: typeof data.model_limit === "number" ? data.model_limit : null,
    modelInputLimit: typeof data.model_input_limit === "number" ? data.model_input_limit : null,
    estimated: data.estimated === true,
    usesPromptCap: data.uses_prompt_cap === true,
  };
}

export async function setContextBudget(budget: number | null): Promise<number | null> {
  if (budget !== null && (!Number.isSafeInteger(budget) || parsePromptCap(String(budget)) !== budget)) {
    throw new Error("Enter a whole number from 500 to 1,000,000.");
  }
  const data = await parseResponse(
    await fetch(`${API_BASE}/setContextBudget`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ budget }),
    })
  );
  if (data.budget !== budget) throw new Error("Could not save settings");
  return data.budget;
}

// ---- Voice language (Settings -> Preferences, 2026-11-21) -------------------
// The language her VOICE speaks - the text on the screen is unchanged. The
// backend keeps the choice (GET/POST /voice_language, e.g. "ja", "en",
// "zh", "yue", "ko"). OLDER backends have no such route: the page then hides
// the setting (her voice stays Japanese, exactly as before).
export type VoiceLanguageChoice = { code: string; name: string };

export type VoiceLanguageInfo = {
  /** The voice language in use ("ja" until changed). */
  code: string;
  /** What the picker offers, in the backend's order. */
  choices: VoiceLanguageChoice[];
  /** The page's display language code (the screen text - unaffected). */
  display: string;
  /** Her voice speaks another language than her screen line: each reply
   *  needs an extra translation pass. */
  extra_translation: boolean;
};

function voiceLanguageFrom(data: Record<string, unknown>): VoiceLanguageInfo | null {
  if (typeof data.code !== "string") return null;
  const choices = (Array.isArray(data.choices) ? (data.choices as unknown[]) : [])
    .filter((c): c is Record<string, unknown> => typeof c === "object" && c !== null)
    .map((c) => ({
      code: typeof c.code === "string" ? c.code : "",
      name: typeof c.name === "string" ? c.name : "",
    }))
    .filter((c) => c.code && c.name);
  return {
    code: data.code,
    choices,
    display: typeof data.display === "string" ? data.display : "",
    extra_translation: data.extra_translation === true,
  };
}

export async function getVoiceLanguage(): Promise<VoiceLanguageInfo> {
  const data = await parseResponse(await fetch(`${API_BASE}/voice_language`, { cache: "no-store" }));
  const info = voiceLanguageFrom(data);
  if (!info) throw new Error("Could not read the voice language setting");
  return info;
}

export async function setVoiceLanguage(code: string): Promise<VoiceLanguageInfo> {
  const data = await parseResponse(await fetch(`${API_BASE}/voice_language`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ code }),
  }));
  const info = voiceLanguageFrom(data);
  if (!info) throw new Error("Could not confirm the voice language");
  return info;
}

// ---- Model sampling settings ------------------------------------------------
export type SamplingEntry = { enabled: boolean; value: number | null };
export type SamplingSettings = Record<string, SamplingEntry>;
export type SamplingParamSpec = { min: number; max: number; step: number; integer: boolean };

export type SamplingConfig = {
  sampling: SamplingSettings;
  params: Record<string, SamplingParamSpec>;
  local_only: string[];
  rejected: string[];
};

export async function getSampling(): Promise<SamplingConfig> {
  const data = await parseResponse(await fetch(`${API_BASE}/getSampling`, { cache: "no-store" }));
  if (typeof data?.sampling !== "object" || data.sampling === null) {
    throw new Error("Backend returned invalid sampling settings");
  }
  return {
    sampling: data.sampling as SamplingSettings,
    params: typeof data.params === "object" && data.params !== null ? (data.params as Record<string, SamplingParamSpec>) : {},
    local_only: Array.isArray(data.local_only) ? data.local_only : [],
    rejected: Array.isArray(data.rejected) ? data.rejected : [],
  };
}

export async function setSampling(sampling: SamplingSettings): Promise<void> {
  await parseResponse(
    await fetch(`${API_BASE}/setSampling`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(sampling),
    })
  );
}

export type ConnectionStatus = {
  address: string;
  configured: boolean;
  reachable: boolean;
  models: string[];
  configured_model: string;
  model_configured: boolean;
  model_found: boolean;
  batch_warning?: string;
  error?: string;
  /** The server is up but says it is still loading the model. */
  loading?: boolean;
  /** Is the voice engine answering? undefined from older backends. */
  voice_reachable?: boolean;
  /** She thinks with the built-in model (installer option A). */
  builtin?: boolean;
  /** Built-in mode, but its model / llama.cpp is not on disk. */
  builtin_model_missing?: boolean;
  /** Her built-in model's server, run by the app: "unloaded" | "loading" | "loaded" | "failed". */
  builtin_state?: BuiltinServerState | null;
};

/** How she thinks: the built-in model the installer set up, or the user's
 *  own / a cloud model ("custom"). */
export type BrainMode = {
  /** The installer set a built-in model up on this install (option A). */
  available: boolean;
  mode: "builtin" | "custom" | "chatgpt";
  model_label: string;
  model_missing: boolean;
  /** llama.cpp itself is missing (not only a model file). */
  runner_missing: boolean;
  context: number | null;
  /** A Mac with an Apple chip: one shared memory, no graphics card. */
  shared_memory: boolean;
  /** Only after a switch: the change fully applies after a restart. */
  restart_needed?: boolean;
};

function toBrainMode(data: Record<string, unknown>): BrainMode {
  return {
    available: data.available === true,
    mode: data.mode === "builtin" || data.mode === "chatgpt" ? data.mode : "custom",
    model_label: typeof data.model_label === "string" ? data.model_label : "",
    model_missing: data.model_missing === true,
    runner_missing: data.runner_missing === true,
    context: typeof data.context === "number" ? data.context : null,
    shared_memory: data.shared_memory === true,
    restart_needed: data.restart_needed === true,
  };
}

export async function getBrainMode(): Promise<BrainMode> {
  return toBrainMode(await parseResponse(await fetch(`${API_BASE}/brainMode`, { cache: "no-store" })));
}

export async function setBrainMode(mode: BrainMode["mode"]): Promise<BrainMode> {
  return toBrainMode(
    await parseResponse(
      await fetch(`${API_BASE}/setBrainMode`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ mode }),
      })
    )
  );
}

export const CHATGPT_USAGE_URL = "https://chatgpt.com/settings/usage";

export const CHATGPT_REASONING_LEVELS = ["low", "medium", "high", "xhigh", "max"] as const;
export type ChatGPTReasoningLevel = typeof CHATGPT_REASONING_LEVELS[number];

type ChatGPTSelection = {
  model: string;
  level: ChatGPTReasoningLevel;
  reasoning_levels: Record<string, ChatGPTReasoningLevel[]>;
};

export type ChatGPTStatus = ChatGPTSelection & {
  signed_in: boolean;
  email: string;
  background_use_allowed: boolean;
  welcome_seen: boolean;
  sign_in_error?: string;
};

export type ChatGPTModel = { id: string; name: string; reasoning_levels?: ChatGPTReasoningLevel[] };

async function chatgptRequest(path: string, options?: RequestInit) {
  return parseResponse(await fetch(`${API_BASE}/chatgpt/${path}`, { cache: "no-store", ...options }));
}

export function getChatGPTStatus(signal?: AbortSignal): Promise<ChatGPTStatus> {
  return chatgptRequest("status", { signal });
}

export function getChatGPTModels(signal?: AbortSignal): Promise<ChatGPTSelection & { models: ChatGPTModel[] }> {
  return chatgptRequest("models", { signal });
}

function postChatGPT(path: string, body?: object, signal?: AbortSignal) {
  return chatgptRequest(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body ?? {}),
    signal,
  });
}

export function startChatGPTSignIn(signal: AbortSignal): Promise<{ url: string }> {
  return postChatGPT("signin", undefined, signal);
}

export function signOutChatGPT(): Promise<ChatGPTStatus & { revocation_confirmed: boolean }> {
  return postChatGPT("signout");
}

export function setChatGPTModel(model: string): Promise<ChatGPTSelection> {
  return postChatGPT("model", { model });
}

export function setChatGPTReasoning(level: ChatGPTReasoningLevel): Promise<{ level: ChatGPTReasoningLevel }> {
  return postChatGPT("reasoning", { level });
}

export function setChatGPTBackground(allowed: boolean): Promise<{ background_use_allowed: boolean }> {
  return postChatGPT("background", { allowed });
}

export function seeChatGPTWelcome(): Promise<{ welcome_seen: boolean }> {
  return postChatGPT("welcome-seen");
}

// ---- Model providers (Settings -> Connection -> Custom Model) ----------------
// The backend keeps a table of well-known providers (backend/providers.py):
// local servers, OpenAI-compatible cloud providers, Google Vertex AI (JSON
// key) and a free-form custom address. Keys are stored per provider;
// api_key.txt stays "the key in use" for the memory sidecar.

export type ProviderKind = "local" | "cloud" | "vertex" | "custom";

export type ProviderRow = {
  id: string;
  label: string;
  kind: ProviderKind;
  /** The server address this provider uses ("" = auto-detect / none). */
  url: string;
  /** A key (or, for Vertex, a JSON pass) is saved for it. */
  has_key: boolean;
};

/** Google Vertex AI sign-in state (never the key itself). */
export type VertexInfo = {
  configured: boolean;
  project: string;
  region: string;
  address: string;
};

export type ProviderListing = {
  providers: ProviderRow[];
  /** The provider Amadeus is using right now. */
  active: string;
  /** The saved server address (the custom one when "custom" is active). */
  address: string;
  vertex: VertexInfo;
  /** This client may see saved keys (the PC / the user's own tunnel). */
  can_reveal: boolean;
  /** The custom address in use, or the last one used ("" = none yet). */
  custom_address: string;
  /** The model last used on each connection ("auto", "vertex" or its address). */
  remembered_models: Record<string, string>;
};

/** What a provider's server answered (or tried to). */
export type LocalModelInfo = {
  engine: "basalt" | "strata";
  context: number | null;
  output: number | null;
  state: string;
  media: string[];
  levels: string[];
  minimum: boolean;
};

export type ProviderProbe = {
  /** The Custom address this answer came from (set by the page). */
  address?: string;
  local_models?: Record<string, LocalModelInfo>;
  /** Models on another local server (llama.cpp) that can't switch thinking off. */
  always_think?: string[];
  reachable: boolean;
  models: string[];
  /** The server is up but says it is still loading its model. */
  loading: boolean;
  error: string | null;
  /** The listing the check loaded really needed a key (a bogus key is
   * refused by the same /models endpoint). */
  key_checked?: boolean;
  /** A key is saved for this provider. */
  has_key?: boolean;
  /** Vertex only: the list came from Google's own catalogue of the chosen
   * endpoint (true), or from the fixed fallback list the app keeps when
   * the catalogue could not be loaded (false). A listed model can still
   * 404 - the Test button stays the proof. */
  catalogue?: boolean;
};

function providerRow(data: Record<string, unknown>): ProviderRow | null {
  if (typeof data.id !== "string" || typeof data.label !== "string") return null;
  const kind: ProviderKind =
    data.kind === "local" || data.kind === "cloud" || data.kind === "vertex"
      ? data.kind
      : "custom";
  return {
    id: data.id,
    label: data.label,
    kind,
    url: typeof data.url === "string" ? data.url : "",
    has_key: data.has_key === true,
  };
}

function vertexInfo(data: unknown): VertexInfo {
  const d = (typeof data === "object" && data !== null ? data : {}) as Record<string, unknown>;
  return {
    configured: d.configured === true,
    project: typeof d.project === "string" ? d.project : "",
    region: typeof d.region === "string" && d.region ? d.region : "global",
    address: typeof d.address === "string" ? d.address : "",
  };
}

function probeFrom(data: Record<string, unknown>): ProviderProbe {
  return {
    ...(data.local_models && typeof data.local_models === "object"
      ? { local_models: data.local_models as Record<string, LocalModelInfo> } : {}),
    ...(Array.isArray(data.always_think)
      ? { always_think: data.always_think.filter((m): m is string => typeof m === "string") } : {}),
    reachable: data.reachable === true,
    models: Array.isArray(data.models)
      ? data.models.filter((m): m is string => typeof m === "string")
      : [],
    loading: data.loading === true,
    error: typeof data.error === "string" ? data.error : null,
    key_checked: data.key_checked === true,
    has_key: data.has_key === true,
    catalogue: data.catalogue === true,
  };
}

/** The provider table, who is active, and Vertex's sign-in state. */
export async function getProviders(): Promise<ProviderListing> {
  const data = await parseResponse(await fetch(`${API_BASE}/llm/providers`, { cache: "no-store" }));
  const providers = (Array.isArray(data.providers) ? (data.providers as Record<string, unknown>[]) : [])
    .map(providerRow)
    .filter((r): r is ProviderRow => r !== null);
  if (providers.length === 0) {
    throw new Error("Could not read the provider list");
  }
  return {
    providers,
    active: typeof data.active === "string" ? data.active : "auto",
    address: typeof data.address === "string" ? data.address : "",
    custom_address: typeof data.custom_address === "string" ? data.custom_address : "",
    remembered_models: Object.fromEntries(
      Object.entries((data.remembered_models ?? {}) as Record<string, unknown>)
        .filter((entry): entry is [string, string] => typeof entry[1] === "string")),
    vertex: vertexInfo(data.vertex),
    can_reveal: data.can_reveal === true,
  };
}

/** The top "Save" (or Enter in the key / address box): stores the key for
 * the provider (an empty one leaves the saved key untouched) and makes
 * THAT provider the active connection at once - no half-saved state. The
 * reply carries the check of its server (what models it offers) plus the
 * fresh listing fields (active, address, has_key) and the model now saved
 * (settled against the server's model list). */
export type ProviderSaveResult = {
  status: string;
  /** The provider this save made active. */
  active: string;
  /** The server address the active provider now uses. */
  address: string;
  /** The model saved after the switch ("" = "No Model Selected."). */
  model: string;
} & ProviderProbe;

/** `model` = the model picked in Settings: stored as THE choice (absent =
 * the saved one is kept or cleared against the new server's list). */
export async function saveProviderKey(
  provider: string, key: string, address = "", model = "",
): Promise<ProviderSaveResult> {
  const data = await parseResponse(await fetch(`${API_BASE}/llm/key`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      provider, key,
      ...(address ? { address } : {}),
      ...(model ? { model } : {}),
    }),
  }));
  return {
    status: typeof data.status === "string" ? data.status : "ok",
    active: typeof data.active === "string" ? data.active : "",
    address: typeof data.address === "string" ? data.address : "",
    model: typeof data.model === "string" ? data.model : "",
    ...probeFrom(data),
  };
}

/** Ask one provider's server which models it offers (no chat, no model call). */
export async function probeProvider(provider: string, address = ""): Promise<ProviderProbe> {
  const data = await parseResponse(await fetch(`${API_BASE}/llm/models`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ provider, ...(address ? { address } : {}) }),
  }));
  return probeFrom(data);
}

/** The Settings "Test" button's answer: how one short message through the
 * chosen model went, in plain words. */
export type ProviderTestResult = {
  ok: boolean;
  /** ok | no_model | no_key | bad_key | model_missing | no_credit |
   * rate_limited | wrong_format | unreachable | error */
  outcome: string;
  message: string;
  model: string;
  seconds: number;
};

function testResultFrom(data: Record<string, unknown>): ProviderTestResult {
  return {
    ok: data.ok === true,
    outcome: typeof data.outcome === "string" ? data.outcome : "error",
    message: typeof data.message === "string" ? data.message : "The test could not be run.",
    model: typeof data.model === "string" ? data.model : "",
    seconds: typeof data.seconds === "number" ? data.seconds : 0,
  };
}

/** The Settings "Test" button: one short message through the chosen model
 * in Amadeus's own reply format (proves the provider, the key and the
 * model for her - the model list alone does not). The reply says how it
 * went in plain words. */
export async function testProviderModel(
  provider: string, model: string, address = "",
): Promise<ProviderTestResult> {
  const data = await parseResponse(await fetch(`${API_BASE}/llm/test`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ provider, model, ...(address ? { address } : {}) }),
  }));
  return testResultFrom(data);
}

/** The saved key for one provider. The backend refuses (with a message)
 * away from the user's own devices. The caller must never log the key. */
export async function revealProviderKey(provider: string): Promise<string> {
  const data = await parseResponse(
    await fetch(`${API_BASE}/llm/key?provider=${encodeURIComponent(provider)}`, { cache: "no-store" })
  );
  if (typeof data.key !== "string") throw new Error("Could not read the saved key");
  return data.key;
}

export type VertexSave = {
  /** The JSON key file's contents (absent = keep the saved key). */
  json?: string;
  /** The region, e.g. "global" (absent = keep the saved one). */
  region?: string;
  /** The model picked in Settings, stored as THE choice (absent = the saved
   * one is kept or cleared against the endpoint's catalogue). */
  model?: string;
};

export type VertexSaveResult = {
  status: string;
  vertex: VertexInfo;
  /** The active provider after the save (a saved JSON key - or, with a key
   * standing, a chosen endpoint - makes Vertex active at once; a sign-in
   * failure keeps the previous one). */
  active: string;
  /** The model saved after the save, settled against the endpoint's
   * catalogue ("" = "No Model Selected."). */
  model: string;
  reachable: boolean;
  models: string[];
  loading: boolean;
  error: string | null;
  /** Signing in failed (the saved key stands; the switch did not happen). */
  message?: string;
} & ProviderProbe;

/** Save Google Vertex's JSON key (or, with a key already saved, just its
 * endpoint). Either way Vertex becomes the active provider at once (like
 * the top Save); the reply carries the sign-in state, a check that the
 * pass works, the model saved after the settle, and the active provider. */
export async function saveVertex(fields: VertexSave): Promise<VertexSaveResult> {
  const data = await parseResponse(await fetch(`${API_BASE}/llm/vertex`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      ...(fields.json ? { json: fields.json } : {}),
      ...(fields.region ? { region: fields.region } : {}),
      ...(fields.model ? { model: fields.model } : {}),
    }),
  }));
  if (data.vertex === undefined || data.vertex === null) {
    throw new Error("Could not confirm the Google Vertex key");
  }
  return {
    status: typeof data.status === "string" ? data.status : "ok",
    vertex: vertexInfo(data.vertex),
    active: typeof data.active === "string" ? data.active : "vertex",
    model: typeof data.model === "string" ? data.model : "",
    ...probeFrom(data),
    ...(typeof data.message === "string" ? { message: data.message } : {}),
  };
}

/** The Vertex endpoints Settings may offer: "global" first, then the
 * regions (the multi-regions are left out - they refuse chat calls).
 * Without a saved key only "global" is offered. `region` is the endpoint
 * the saved key uses right now. */
export async function getVertexLocations(): Promise<{ locations: string[]; region: string }> {
  const data = await parseResponse(
    await fetch(`${API_BASE}/llm/vertex/locations`, { cache: "no-store" })
  );
  return {
    locations: Array.isArray(data.locations)
      ? (data.locations as unknown[]).filter((l): l is string => typeof l === "string")
      : ["global"],
    region: typeof data.region === "string" && data.region ? data.region : "global",
  };
}

/** The Google Vertex "Priority" switch (Settings -> Custom Model; off by
 * default). When on, Google serves the app's Vertex calls from its
 * on-demand-priority capacity: fewer "busy" errors, at a higher rate.
 * Rejects against an older backend without the route. */
export async function getVertexPriority(): Promise<boolean> {
  const data = await parseResponse(
    await fetch(`${API_BASE}/llm/vertex/priority`, { cache: "no-store" })
  );
  if (typeof data.on !== "boolean") {
    throw new Error("Could not read the Google Vertex priority setting");
  }
  return data.on;
}

export async function setVertexPriority(on: boolean): Promise<boolean> {
  const data = await parseResponse(await fetch(`${API_BASE}/llm/vertex/priority`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ on }),
  }));
  if (typeof data.on !== "boolean") {
    throw new Error("Could not confirm the Google Vertex priority setting");
  }
  return data.on;
}

export interface GeminiCacheSettings {
  on: boolean;
  ttl_minutes: number;
  ttl_options: number[];
}

export type GoogleTier = "standard" | "flex" | "priority";

export interface GoogleTierRejection {
  provider: string;
  model: string;
  tier: GoogleTier;
}

export interface GoogleTierSettings {
  replies: GoogleTier;
  background: GoogleTier;
  options: GoogleTier[];
  rejected: GoogleTierRejection[];
}

const GOOGLE_TIERS: GoogleTier[] = ["standard", "flex", "priority"];

function parseGoogleTier(value: unknown): GoogleTier {
  return value === "flex" || value === "priority" ? value : "standard";
}

function parseGoogleTierSettings(data: Record<string, unknown>, errMsg: string): GoogleTierSettings {
  if (typeof data.replies !== "string" || typeof data.background !== "string") {
    throw new Error(errMsg);
  }
  const options = Array.isArray(data.options)
    ? data.options.filter((v: unknown): v is GoogleTier => v === "standard" || v === "flex" || v === "priority")
    : GOOGLE_TIERS;
  const rejected: GoogleTierRejection[] = Array.isArray(data.rejected)
    ? data.rejected
        .filter((item): item is Record<string, unknown> => typeof item === "object" && item !== null)
        .map((item) => ({
          provider: typeof item.provider === "string" ? item.provider : "",
          model: typeof item.model === "string" ? item.model : "",
          tier: parseGoogleTier(item.tier),
        }))
        .filter((item) => item.provider && item.model)
    : [];
  return {
    replies: parseGoogleTier(data.replies),
    background: parseGoogleTier(data.background),
    options: options.length > 0 ? options : GOOGLE_TIERS,
    rejected,
  };
}

/** Google Vertex AI / Gemini API service tier settings (Replies + Background). */
export async function getGoogleTier(): Promise<GoogleTierSettings> {
  const data = await parseResponse(
    await fetch(`${API_BASE}/llm/google/tier`, { cache: "no-store" })
  );
  return parseGoogleTierSettings(data, "Could not read the Google service tier setting");
}

export async function setGoogleTier(
  patch: { replies?: GoogleTier; background?: GoogleTier }
): Promise<GoogleTierSettings> {
  const data = await parseResponse(await fetch(`${API_BASE}/llm/google/tier`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(patch),
  }));
  return parseGoogleTierSettings(data, "Could not confirm the Google service tier setting");
}

export type HelperMode = "same" | "provider_model" | "builtin" | "custom_server";

export interface HelperSettings {
  mode: HelperMode;
  model: string;
  server_url: string;
  has_key: boolean;
  modes: HelperMode[];
  builtin_available: boolean;
  active_for_main: boolean;
  /** The server does not have the helper model: the main model stands in. */
  missing: boolean;
}

export interface HelperTestResult {
  ok: boolean;
  models: string[];
  error: string | null;
}

const HELPER_MODES: HelperMode[] = ["same", "provider_model", "builtin", "custom_server"];

function parseHelperMode(value: unknown): HelperMode {
  return value === "provider_model" || value === "builtin" || value === "custom_server"
    ? value
    : "same";
}

function parseHelperSettings(data: Record<string, unknown>, errMsg: string): HelperSettings {
  if (typeof data.mode !== "string") {
    throw new Error(errMsg);
  }
  const modes = Array.isArray(data.modes)
    ? data.modes.filter(
        (v: unknown): v is HelperMode =>
          v === "same" || v === "provider_model" || v === "builtin" || v === "custom_server"
      )
    : HELPER_MODES;
  return {
    mode: parseHelperMode(data.mode),
    model: typeof data.model === "string" ? data.model : "",
    server_url: typeof data.server_url === "string" ? data.server_url : "",
    has_key: data.has_key === true,
    modes: modes.length > 0 ? modes : HELPER_MODES,
    builtin_available: data.builtin_available === true,
    active_for_main: data.active_for_main !== false,
    missing: data.missing === true,
  };
}

/** Optional helper model for background tasks (Custom Model & ChatGPT Sign-In). */
export async function getHelperSettings(): Promise<HelperSettings> {
  const data = await parseResponse(
    await fetch(`${API_BASE}/llm/helper`, { cache: "no-store" })
  );
  return parseHelperSettings(data, "Could not read the helper model setting");
}

export async function setHelperSettings(patch: {
  mode?: HelperMode;
  model?: string;
  server_url?: string;
  api_key?: string;
  clear_key?: boolean;
}): Promise<HelperSettings> {
  const data = await parseResponse(await fetch(`${API_BASE}/llm/helper`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(patch),
  }));
  return parseHelperSettings(data, "Could not save the helper model setting");
}

export async function testHelperServer(
  server_url: string,
  api_key = "",
  model = ""
): Promise<HelperTestResult> {
  const response = await fetch(`${API_BASE}/llm/helper/test`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ server_url, api_key, model }),
  });
  let data: Record<string, unknown> = {};
  try {
    data = (await response.json()) as Record<string, unknown>;
  } catch {
    // Non-JSON response falls through to generic error below.
  }
  const models = Array.isArray(data.models)
    ? data.models.filter((m: unknown): m is string => typeof m === "string")
    : [];
  const ok = response.ok && data.ok === true;
  const error = typeof data.error === "string"
    ? data.error
    : typeof data.message === "string"
      ? data.message
      : ok
        ? null
        : "Could not reach the helper server";
  return { ok, models, error };
}

/** Explicit context caching for Google Vertex AI and Google Gemini API
 * (Settings -> Custom Model; off by default). Rejects against an older
 * backend without the route. */
export async function getGeminiCache(): Promise<GeminiCacheSettings> {
  const data = await parseResponse(
    await fetch(`${API_BASE}/llm/gemini/cache`, { cache: "no-store" })
  );
  if (typeof data.on !== "boolean" || typeof data.ttl_minutes !== "number") {
    throw new Error("Could not read the Prompt cache setting");
  }
  const ttl_options = Array.isArray(data.ttl_options)
    ? data.ttl_options.filter((n: unknown): n is number => typeof n === "number")
    : [15, 30, 60];
  return { on: data.on, ttl_minutes: data.ttl_minutes, ttl_options };
}

export async function setGeminiCache(
  patch: { on?: boolean; ttl_minutes?: number }
): Promise<GeminiCacheSettings> {
  const data = await parseResponse(await fetch(`${API_BASE}/llm/gemini/cache`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(patch),
  }));
  if (typeof data.on !== "boolean" || typeof data.ttl_minutes !== "number") {
    throw new Error("Could not confirm the Prompt cache setting");
  }
  const ttl_options = Array.isArray(data.ttl_options)
    ? data.ttl_options.filter((n: unknown): n is number => typeof n === "number")
    : [15, 30, 60];
  return { on: data.on, ttl_minutes: data.ttl_minutes, ttl_options };
}

/** Make one provider the active brain: the address comes from the table
 * (a custom address may ride along), and - when given - the model name is
 * saved with it. Omitting the model keeps today's "no model yet" behaviour. */
export async function activateProvider(
  id: string, address = "", model = "",
): Promise<{ status: string; active: string; address: string; model: string }> {
  const data = await parseResponse(await fetch(`${API_BASE}/llm/provider`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      id,
      ...(address ? { address } : {}),
      ...(model ? { model } : {}),
    }),
  }));
  if (typeof data.active !== "string") {
    throw new Error("Could not switch the model provider");
  }
  return {
    status: typeof data.status === "string" ? data.status : "ok",
    active: data.active,
    address: typeof data.address === "string" ? data.address : "",
    model: typeof data.model === "string" ? data.model : "",
  };
}

// ---- Her built-in model's server (Settings -> Connection -> Built-in) --------
export type BuiltinServerState = "unloaded" | "loading" | "loaded" | "failed";

export type BuiltinModel = {
  state: BuiltinServerState;
  /** The file it runs (or tried to). */
  file: string;
  /** Why it could not load (state "failed"). */
  error: string;
  /** She runs with her vision file (can see pictures); why not when false. */
  pictures: boolean;
  /** Where her pictures are read: "card" / "processor" ("" without pictures). */
  picturesWhere: string;
  picturesNote: string;
  /** Her model has thinking levels but can't switch thinking off. */
  alwaysReasons: boolean;
  /** The vision file name she runs with ("" without pictures). */
  picturesFile: string;
  /** Every chat-model GGUF in her models folder. */
  files: { file: string; name: string; gb: number }[];
  /** The file she loads by default (the one last loaded fine). */
  selected: string;
  folder: string;
  /** "Get more models": the official files, with browser download links. */
  catalog: CatalogModel[];
  /** The vision-file GGUFs in her models folder (Settings' Vision file picker). */
  visionFiles: { file: string; name: string; gb: number }[];
  /** The saved Vision file choice: "" = Automatic, "none" = no pictures, else a file name. */
  visionChoice: string;
  /** What Automatic finds for the model she loads ("" = none found). */
  visionAuto: string;
  /** The context size picked in Settings, 0 = Automatic. */
  contextChoice: number;
  /** Automatic: the installer's size for this PC. */
  contextAuto: number;
  /** What the next Load uses (never more than the model was made for). */
  contextNext: number;
  /** The choice she was loaded with: Load is needed when it differs from contextChoice. */
  contextAsked: number;
  /** The sizes offered for this model. */
  contextSizes: number[];
  /** The picked size could not start, she runs on Automatic. */
  contextTooBig: boolean;
};

export type CatalogModel = {
  key: string;
  label: string;
  file: string;
  gb: number;
  url: string;
  installed: boolean;
  /** Compared with the model the installer picked for this PC. */
  fit: "recommended" | "smaller" | "bigger" | "";
};

function toBuiltinModel(data: Record<string, unknown>): BuiltinModel {
  const server = (data.server ?? {}) as Record<string, unknown>;
  const state = server.state;
  return {
    state: state === "loading" || state === "loaded" || state === "failed" ? state : "unloaded",
    file: typeof server.file === "string" ? server.file : "",
    error: typeof server.error === "string" ? server.error : "",
    pictures: server.pictures === true,
    picturesWhere: typeof server.pictures_where === "string" ? server.pictures_where : "",
    picturesNote: typeof server.pictures_note === "string" ? server.pictures_note : "",
    picturesFile: typeof server.pictures_file === "string" ? server.pictures_file : "",
    alwaysReasons: server.always_reasons === true,
    files: Array.isArray(data.files)
      ? (data.files as Record<string, unknown>[])
          .filter((f) => typeof f.name === "string")
          .map((f) => ({ file: String(f.file ?? ""), name: String(f.name), gb: Number(f.gb) || 0 }))
      : [],
    selected: typeof data.selected === "string" ? data.selected : "",
    folder: typeof data.folder === "string" ? data.folder : "",
    visionFiles: Array.isArray(data.vision_files)
      ? (data.vision_files as Record<string, unknown>[])
          .filter((f) => typeof f.name === "string")
          .map((f) => ({ file: String(f.file ?? ""), name: String(f.name), gb: Number(f.gb) || 0 }))
      : [],
    visionChoice: typeof data.vision_choice === "string" ? data.vision_choice : "",
    visionAuto: typeof data.vision_auto === "string" ? data.vision_auto : "",
    contextChoice: Number(data.context_choice) || 0,
    contextAuto: Number(data.context_auto) || 0,
    contextNext: Number(data.context_next) || 0,
    contextAsked: Number(server.context_asked) || 0,
    contextSizes: Array.isArray(data.context_sizes) ? data.context_sizes.map(Number).filter((n) => n > 0) : [],
    contextTooBig: server.context_note === "too_big",
    catalog: Array.isArray(data.catalog)
      ? (data.catalog as Record<string, unknown>[])
          .filter((m) => typeof m.file === "string" && typeof m.url === "string")
          .map((m) => ({
            key: String(m.key ?? ""),
            label: String(m.label ?? m.file),
            file: String(m.file),
            gb: Number(m.gb) || 0,
            url: String(m.url),
            installed: m.installed === true,
            fit: m.fit === "recommended" || m.fit === "smaller" || m.fit === "bigger" ? m.fit : "",
          }))
      : [],
  };
}

export async function getBuiltinModel(): Promise<BuiltinModel> {
  return toBuiltinModel(await parseResponse(await fetch(`${API_BASE}/builtinModel`, { cache: "no-store" })));
}

/** Load (or switch to) a model file from her models folder; it loads in the background. */
export async function loadBuiltinModel(name: string): Promise<void> {
  await parseResponse(
    await fetch(`${API_BASE}/builtinModel/load`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ file: name }),
    })
  );
}

/** Save the Vision file choice: "" = Automatic, "none" = no pictures, else a
 *  file name from /builtinModel's visionFiles. She runs with it on the next Load. */
export async function setBuiltinModelVision(name: string): Promise<void> {
  await parseResponse(
    await fetch(`${API_BASE}/builtinModel/vision`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ file: name }),
    })
  );
}

/** Save her model's context size (0 = Automatic). She runs with it on the next Load. */
export async function setBuiltinModelContext(size: number): Promise<void> {
  await parseResponse(
    await fetch(`${API_BASE}/builtinModel/context`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ size }),
    })
  );
}

/** Open her models folder in Explorer / Finder. */
export async function openModelsFolder(): Promise<void> {
  await parseResponse(await fetch(`${API_BASE}/builtinModel/openFolder`, { method: "POST" }));
}

/** Stop her model and free its graphics memory. */
export async function unloadBuiltinModel(): Promise<void> {
  await parseResponse(await fetch(`${API_BASE}/builtinModel/unload`, { method: "POST" }));
}

export async function getLLMServer(): Promise<string> {
  const data = await parseResponse(await fetch(`${API_BASE}/getLLMServer`, { cache: "no-store" }));
  return typeof data.address === "string" ? data.address : "";
}

export async function setLLMServer(address: string): Promise<string> {
  const data = await parseResponse(
    await fetch(`${API_BASE}/setLLMServer`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ address }),
    })
  );
  return typeof data.address === "string" ? data.address : address;
}

/** What the user goes by and how she SAYS it (kana reading for her voice;
 *  "" = not set). Personal, like the other connection settings. */
export type UsernameInfo = { name: string; reading: string };

function usernameInfo(data: Record<string, unknown>, fallback: UsernameInfo): UsernameInfo {
  return {
    name: typeof data.username === "string" ? data.username : fallback.name,
    reading: typeof data.reading === "string" ? data.reading : fallback.reading,
  };
}

export async function getUsername(): Promise<UsernameInfo> {
  const data = await parseResponse(await fetch(`${API_BASE}/getUsername`, { cache: "no-store" }));
  return usernameInfo(data, { name: "", reading: "" });
}

export async function setUsername(name: string, reading: string): Promise<UsernameInfo> {
  const data = await parseResponse(
    await fetch(`${API_BASE}/setUsername`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ username: name, reading }),
    })
  );
  return usernameInfo(data, { name, reading });
}

/** The user's pronouns ("" = not set) and what she calls them ("auto" =
 *  let her decide from trust, "san"/"kun"/"chan"/"none"/"senpai"/"sama",
 *  or "custom:<text>"), and their home town ("" = not set; where "here" is
 *  for the weather). */
export type UserProfile = { pronouns: string; address: string; town: string };

function userProfile(data: Record<string, unknown>, fallback: UserProfile): UserProfile {
  return {
    pronouns: typeof data.pronouns === "string" ? data.pronouns : fallback.pronouns,
    address: typeof data.address === "string" ? data.address : fallback.address,
    town: typeof data.town === "string" ? data.town : fallback.town,
  };
}

export async function getUserProfile(): Promise<UserProfile> {
  const data = await parseResponse(await fetch(`${API_BASE}/getUserProfile`, { cache: "no-store" }));
  return userProfile(data, { pronouns: "", address: "auto", town: "" });
}

export async function setUserProfile(profile: UserProfile): Promise<UserProfile> {
  const data = await parseResponse(
    await fetch(`${API_BASE}/setUserProfile`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(profile),
    })
  );
  return userProfile(data, profile);
}

/** Settings -> Preferences -> Names she knows: how a name is written in her
 *  Japanese line (and said by her voice, and spelled in the display line). */
export type NameEntry = { word: string; reading: string };

function nameEntries(data: Record<string, unknown>): NameEntry[] {
  const rows = Array.isArray(data.names) ? data.names : [];
  return rows
    .filter((r): r is Record<string, unknown> => typeof r === "object" && r !== null)
    .map((r) => ({
      word: typeof r.word === "string" ? r.word : "",
      reading: typeof r.reading === "string" ? r.reading : "",
    }));
}

export async function getNames(): Promise<NameEntry[]> {
  return nameEntries(await parseResponse(await fetch(`${API_BASE}/getNames`, { cache: "no-store" })));
}

export async function setNames(names: NameEntry[]): Promise<NameEntry[]> {
  const data = await parseResponse(
    await fetch(`${API_BASE}/setNames`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ names }),
    })
  );
  return nameEntries(data);
}

/** A suggested reading for a name as typed (not saved yet); saves nothing.
 *  "" = no reading could be made. Used by the Settings "Suggest" button. */
export async function suggestNameReading(name: string): Promise<string> {
  const data = await parseResponse(
    await fetch(`${API_BASE}/suggestNameReading`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name }),
    })
  );
  return typeof data.reading === "string" ? data.reading : "";
}

/** Ask the backend to fill in a reading for the saved name when it has
 *  none ("" = it could not make one; the user can type it). */
export async function suggestUsernameReading(): Promise<string> {
  const data = await parseResponse(
    await fetch(`${API_BASE}/suggestUsernameReading`, { method: "POST" })
  );
  return typeof data.reading === "string" ? data.reading : "";
}

export async function testConnection(): Promise<ConnectionStatus> {
  const data = await parseResponse(await fetch(`${API_BASE}/testConnection`, { cache: "no-store" }));
  if (typeof data.reachable !== "boolean" || typeof data.address !== "string") {
    throw new Error("Backend returned an invalid connection report");
  }
  return {
    address: data.address,
    configured: data.configured !== false,
    reachable: data.reachable,
    models: Array.isArray(data.models) ? data.models.filter((m: unknown) => typeof m === "string") : [],
    configured_model: typeof data.configured_model === "string" ? data.configured_model : "",
    model_configured: data.model_configured !== false,
    model_found: data.model_found === true,
    batch_warning: typeof data.batch_warning === "string" ? data.batch_warning : undefined,
    error: typeof data.error === "string" ? data.error : undefined,
    loading: data.loading === true,
    voice_reachable: typeof data.voice_reachable === "boolean" ? data.voice_reachable : undefined,
  };
}

function conversationList(data: Awaited<ReturnType<typeof parseResponse>>): ConversationList {
  return {
    conversations: Array.isArray(data.conversations) ? data.conversations : [],
    groups: Array.isArray(data.groups) ? data.groups : [],
    active_id: typeof data.active_id === "number" ? data.active_id : -1,
  };
}

export async function listConversations(): Promise<ConversationList> {
  return conversationList(await parseResponse(await fetch(`${API_BASE}/conversations`, { cache: "no-store" })));
}

export async function organizeConversation(id: number, change: ConversationOrganization): Promise<ConversationList> {
  const data = await parseResponse(await fetch(`${API_BASE}/conversations/${id}/organization`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(change),
  }));
  return conversationList(data);
}

export async function saveConversationGroup(name: string, id?: number): Promise<ConversationList> {
  const url = id == null ? "conversation-groups" : `conversation-groups/${id}`;
  const data = await parseResponse(await fetch(`${API_BASE}/${url}`, {
    method: id == null ? "POST" : "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name }),
  }));
  return conversationList(data);
}

export async function deleteConversationGroup(id: number): Promise<ConversationList> {
  return conversationList(await parseResponse(await fetch(`${API_BASE}/conversation-groups/${id}`, {
    method: "DELETE",
  })));
}

export async function createConversation(title?: string): Promise<number> {
  const data = await parseResponse(await fetch(`${API_BASE}/conversations`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ title: title ?? null }),
  }));
  if (typeof data.id !== "number") throw new Error("Could not create conversation");
  return data.id;
}

export async function activateConversation(id: number): Promise<number> {
  const data = await parseResponse(await fetch(`${API_BASE}/conversations/${id}/activate`, { method: "POST" }));
  return typeof data.active_id === "number" ? data.active_id : id;
}

export async function renameConversation(id: number, title: string): Promise<void> {
  await parseResponse(await fetch(`${API_BASE}/conversations/${id}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ title }),
  }));
}

export async function deleteConversation(id: number): Promise<number | null> {
  const data = await parseResponse(await fetch(`${API_BASE}/conversations/${id}`, { method: "DELETE" }));
  return typeof data.active_id === "number" ? data.active_id : null;
}


export type StatInfo = {
  key: string;
  label: string;
  value: number;
  min: number;
  max: number;
  scale?: number; // what Settings shows it "out of" (trust: 100, though max is 110)
  description?: string;
  tier?: string;
};

export async function getTouchMenuStats(): Promise<{ stats: StatInfo[]; touch_menu?: TouchMenuMetadata }> {
  const data = await parseResponse(await fetch(`${API_BASE}/stats`, { cache: "no-store" }));
  return { stats: Array.isArray(data.stats) ? data.stats : [], touch_menu: data.touch_menu };
}

export async function getStats(): Promise<StatInfo[]> {
  return (await getTouchMenuStats()).stats;
}

export type Concern = {
  index: number;
  text: string;
  status: "open" | "quiet" | "done";
  added: string | null;
  due: string | null;
  done: string | null;
};

export type MoodLevels = { mood: number; irritation: number; worry: number; playfulness: number };
export type Mood = { feelings: string[]; concerns: Concern[]; levels?: MoodLevels };

// Which feeling one of her lines shows, for her reaction. null = none.
export async function getReplyFeeling(text: string, signal?: AbortSignal): Promise<string | null> {
  const data = await parseResponse(await fetch(`${API_BASE}/avatar/feeling`, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ text }), signal,
  }));
  return typeof data.feeling === "string" ? data.feeling : null;
}

// Settings -> Personality & mood: her mood right now (plain words) and the
// things on her mind about you.
export async function getMood(signal?: AbortSignal): Promise<Mood> {
  const data = await parseResponse(await fetch(`${API_BASE}/mood`, { cache: "no-store", signal }));
  const { mood, irritation, worry, playfulness } = data.levels ?? {};
  return {
    feelings: Array.isArray(data.feelings) ? data.feelings : [],
    concerns: Array.isArray(data.concerns) ? data.concerns : [],
    levels: [mood, irritation, worry, playfulness].every(Number.isFinite)
      ? { mood, irritation, worry, playfulness } : undefined,
  };
}

export async function deleteConcern(index: number): Promise<void> {
  await parseResponse(await fetch(`${API_BASE}/concerns/${index}`, { method: "DELETE" }));
}

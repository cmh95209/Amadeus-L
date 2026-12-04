import { getReplyStatus } from "./api";
import type { MemoryMessage, ReplyStatus } from "./api";
import { currentDevice } from "./clientContext";
import type { ClientDevice } from "./clientContext";
import type { ComposerBoxHandle } from "./components/ComposerBox";

// ---- TUNABLES ----
const POLL_MS = 1200;
export const SEND_TIMEOUT_MS = 750_000;
const DRAFT_PREFIX = "amadeus.pendingTurn.";
const CONVERSATION_KEY = "amadeus.displayedConversation";

export type PendingTurn = {
  id: string;
  text: string;
  attachments: number[];
  pictures?: MemoryMessage["attachments"];
  client?: ClientDevice | null;
  notSent?: boolean;
  sentText?: string;
};
const pendingInMemory = new Map<number, PendingTurn[]>();

export function newRequestId(): string {
  if (typeof crypto.randomUUID === "function") return crypto.randomUUID();
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  bytes[6] = (bytes[6] & 15) | 64;
  bytes[8] = (bytes[8] & 63) | 128;
  const hex = Array.from(bytes, (byte) => byte.toString(16).padStart(2, "0")).join("");
  return hex.replace(/^(.{8})(.{4})(.{4})(.{4})(.{12})$/, "$1-$2-$3-$4-$5");
}

export function readPendingTurns(conversation: number): PendingTurn[] {
  const memory = pendingInMemory.get(conversation);
  if (memory) return memory;
  try {
    const saved = JSON.parse(localStorage.getItem(DRAFT_PREFIX + conversation) ?? "null");
    // Older pages stored a single pending turn per conversation.
    return (Array.isArray(saved) ? saved : [saved]).filter((turn) =>
      typeof turn?.id === "string" && typeof turn.text === "string" &&
      Array.isArray(turn.attachments) && turn.attachments.every(Number.isInteger));
  } catch { /* Storage can be unavailable. */ }
  return [];
}

function writePendingTurns(conversation: number, turns: PendingTurn[]) {
  try {
    const key = DRAFT_PREFIX + conversation;
    if (turns.length) localStorage.setItem(key, JSON.stringify(turns));
    else localStorage.removeItem(key);
    pendingInMemory.delete(conversation);
  } catch {
    pendingInMemory.set(conversation, turns);
  }
}

export function beginPendingTurn(
  conversation: number, turn: PendingTurn, composer: Pick<ComposerBoxHandle, "clear"> | null, replacedId = turn.id,
) {
  const turns = readPendingTurns(conversation);
  const index = turns.findIndex(({ id }) => id === replacedId);
  if (index === -1) turns.push(turn);
  else turns[index] = turn;
  writePendingTurns(conversation, turns);
  composer?.clear();
}

export function removePendingTurn(conversation: number, id: string) {
  writePendingTurns(conversation, readPendingTurns(conversation).filter((turn) => turn.id !== id));
}

export function editPendingTurn(conversation: number, id: string, text: string) {
  const turns = readPendingTurns(conversation);
  writePendingTurns(conversation, turns.map((turn) => turn.id === id && turn.text !== text
    ? { ...turn, text, sentText: turn.sentText ?? turn.text } : turn));
}

export function pendingResend(turn: PendingTurn, makeId = newRequestId): PendingTurn {
  const { sentText, ...draft } = turn;
  return { ...draft, id: sentText !== undefined && sentText !== draft.text ? makeId() : draft.id, notSent: false };
}

export function markNotSent(conversation: number, turn: PendingTurn) {
  beginPendingTurn(conversation, { ...turn, notSent: true }, null);
}

export function reconcilePendingTurns(conversation: number, history: MemoryMessage[]) {
  const saved = new Set(history.filter((message) => message.role === "user" && !message.is_touch)
    .map((message) => message.request_id));
  const pending = readPendingTurns(conversation);
  if (pending.length) {
    writePendingTurns(conversation, pending.filter((turn) => !saved.has(turn.id))
      .map((turn) => ({ ...turn, notSent: true })));
  }
}

export function unansweredUserMessageId(history: MemoryMessage[]): number | undefined {
  const answers = new Set<number>();
  for (let i = history.length - 1; i >= 0; i--) {
    const message = history[i];
    if (message.id == null || message.is_touch) continue;
    if (message.role === "user") {
      return message.reply_outcome === "dismissed" || answers.has(message.id) ? undefined : message.id;
    }
    if (message.role === "assistant" && !message.is_aside && !message.is_greeting) {
      if (message.reply_to === undefined) return undefined;
      answers.add(message.reply_to);
    }
  }
}

export function optimisticUserMessage(
  turn: PendingTurn,
): MemoryMessage {
  const client = turn.client === undefined ? currentDevice() : turn.client;
  return {
    role: "user",
    content: turn.text,
    request_id: turn.id,
    ...(client ? { client } : {}),
    ...(Array.isArray(turn.pictures) && turn.pictures.length ? { attachments: turn.pictures } : {}),
    ...(turn.notSent ? { not_sent: true } : {}),
  };
}

export function withNotSentMessages(history: MemoryMessage[], turns: PendingTurn[]): MemoryMessage[] {
  const visible = new Set(history.filter((message) => message.role === "user" && !message.is_touch)
    .map((message) => message.request_id));
  return [...history, ...turns.filter((turn) => turn.notSent && !visible.has(turn.id))
    .map(optimisticUserMessage)];
}

export function keepSentDevice(saved: MemoryMessage, sent: MemoryMessage): MemoryMessage {
  return saved.role === "user" && !saved.client && sent.client
    ? { ...saved, client: sent.client }
    : saved;
}

export function readDisplayedConversation(): number | null {
  try {
    const id = Number(sessionStorage.getItem(CONVERSATION_KEY));
    return Number.isInteger(id) && id > 0 ? id : null;
  } catch {
    return null;
  }
}

export function rememberDisplayedConversation(id: number) {
  try { sessionStorage.setItem(CONVERSATION_KEY, String(id)); } catch { /* Storage can be unavailable. */ }
}

export async function replyStatusBeforeSend(conversation: number, requestId?: string): Promise<ReplyStatus> {
  try {
    return await getReplyStatus(conversation, requestId);
  } catch {
    // The send route still guards against overlapping replies.
    return { busy: false, state: "unknown" };
  }
}

export async function waitForReply(
  conversation: number, pending: PendingTurn | null, onBusy: (status: ReplyStatus) => void, signal?: AbortSignal,
) {
  let status = await getReplyStatus(conversation, pending?.id, signal);
  while (status.busy) {
    onBusy(status);
    await new Promise<void>((resolve) => setTimeout(resolve, POLL_MS));
    status = await getReplyStatus(conversation, pending?.id, signal);
  }
  return status;
}

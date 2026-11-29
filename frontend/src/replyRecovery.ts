import { getReplyStatus } from "./api";
import type { MemoryMessage, ReplyStatus } from "./api";
import { currentDevice } from "./clientContext";
import type { ComposerBoxHandle } from "./components/ComposerBox";

// ---- TUNABLES ----
const POLL_MS = 1200;
export const SEND_TIMEOUT_MS = 750_000;
const DRAFT_PREFIX = "amadeus.pendingTurn.";
const CONVERSATION_KEY = "amadeus.displayedConversation";

export type PendingTurn = { id: string; text: string; attachments: number[]; composer: boolean };
const pendingInMemory = new Map<number, PendingTurn>();

export function newRequestId(): string {
  if (typeof crypto.randomUUID === "function") return crypto.randomUUID();
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  bytes[6] = (bytes[6] & 15) | 64;
  bytes[8] = (bytes[8] & 63) | 128;
  const hex = Array.from(bytes, (byte) => byte.toString(16).padStart(2, "0")).join("");
  return hex.replace(/^(.{8})(.{4})(.{4})(.{4})(.{12})$/, "$1-$2-$3-$4-$5");
}

export function matchingTurn(pending: PendingTurn | null, text: string, ids: number[]): PendingTurn | null {
  return pending?.text === text && pending.attachments.length === ids.length &&
    ids.every((id, index) => pending.attachments[index] === id) ? pending : null;
}

export function readPendingTurn(conversation: number): PendingTurn | null {
  const memory = pendingInMemory.get(conversation);
  if (memory) return memory;
  try {
    const turn = JSON.parse(sessionStorage.getItem(DRAFT_PREFIX + conversation) ?? "null");
    if (typeof turn?.id === "string" && typeof turn.text === "string" &&
        typeof turn.composer === "boolean" && Array.isArray(turn.attachments) &&
        turn.attachments.every(Number.isInteger)) return turn;
  } catch { /* Storage can be unavailable. */ }
  return null;
}

export function beginPendingTurn(conversation: number, turn: PendingTurn, composer: ComposerBoxHandle | null) {
  pendingInMemory.set(conversation, turn);
  try { sessionStorage.setItem(DRAFT_PREFIX + conversation, JSON.stringify(turn)); } catch { /* In-memory fallback. */ }
  if (turn.composer) composer?.clear();
}

function forgetPendingTurn(conversation: number, id: string) {
  if (readPendingTurn(conversation)?.id !== id) return;
  pendingInMemory.delete(conversation);
  try { sessionStorage.removeItem(DRAFT_PREFIX + conversation); } catch { /* Storage can be unavailable. */ }
}

export function settlePendingTurn(
  conversation: number, turn: PendingTurn, state: ReplyStatus["state"], composer: ComposerBoxHandle | null,
) {
  if (state === "done" || state === "interrupted") forgetPendingTurn(conversation, turn.id);
  if ((state === "unknown" || state === "interrupted") && turn.composer && turn.text &&
      composer?.text() === "") {
    composer.insert(turn.text);
  }
}

export function optimisticUserMessage(
  turn: PendingTurn, attachments: NonNullable<MemoryMessage["attachments"]>,
): MemoryMessage {
  const client = currentDevice();
  return {
    role: "user",
    content: turn.text,
    request_id: turn.id,
    ...(client ? { client } : {}),
    ...(attachments.length ? { attachments } : {}),
  };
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

export async function waitForReply(
  conversation: number, pending: PendingTurn | null, onBusy: () => void, signal?: AbortSignal,
) {
  let status = await getReplyStatus(conversation, pending?.id, signal);
  while (status.busy) {
    onBusy();
    await new Promise<void>((resolve) => setTimeout(resolve, POLL_MS));
    status = await getReplyStatus(conversation, pending?.id, signal);
  }
  return status;
}

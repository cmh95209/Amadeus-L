import type { SavedMessageEdit } from "./api";

const PENDING_EDIT_KEY = "amadeus.pendingEdit";
export type PendingReplyEdit = { conv: number; id: number; text: string };

export function readPendingReplyEdit(): PendingReplyEdit | null {
  try {
    const edit = JSON.parse(sessionStorage.getItem(PENDING_EDIT_KEY) ?? "null");
    if (Number.isSafeInteger(edit?.conv) && Number.isSafeInteger(edit?.id) && typeof edit.text === "string") {
      return edit;
    }
  } catch { /* The page can still save when storage is unavailable. */ }
  return null;
}

export function rememberPendingReplyEdit(edit: PendingReplyEdit | null) {
  try {
    if (edit) sessionStorage.setItem(PENDING_EDIT_KEY, JSON.stringify(edit));
    else sessionStorage.removeItem(PENDING_EDIT_KEY);
  } catch { /* The running edit can still be checked in this page. */ }
}

export function savedEditMatches(edit: PendingReplyEdit, saved: SavedMessageEdit, isUser = saved.role === "user") {
  return saved.content === edit.text && (isUser || Boolean(saved.japanese?.trim()));
}

export type ReplyProgress = {
  step: string;
  text?: string;
  slow?: boolean;
  jobId?: string;
};

const STEP_LINES: Record<string, string> = {
  thinking: "Amadeus is thinking...",
  ready: "Amadeus is thinking...",
  // Sent by the backend only when a touch really waits behind another reply.
  queued: "Waiting for her to finish her current reply…",
  asking_again: "No answer yet. Asking again…",
  standard_lane: "Google is busy. Using the standard lane…",
  writing_english: "Writing the English line…",
  preparing_voice: "Preparing her voice…",
};

export function replyProgressText(progress?: ReplyProgress | null): string {
  return progress ? progress.text || STEP_LINES[progress.step] || "" : "";
}

export function updateReplyProgress(progress: ReplyProgress | undefined | null, text: string, step: string): ReplyProgress {
  if (step === "slow") return { ...(progress ?? { step: "thinking" }), slow: true };
  return { ...progress, step, text };
}

export async function saveReplyEdit<R>(text: string, save: (text: string) => Promise<R>,
                                       apply: (result: R) => void, send?: (text: string) => void) {
  const result = await save(text);
  apply(result);
  send?.(text);
}

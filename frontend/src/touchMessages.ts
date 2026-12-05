import type { MemoryMessage, TouchJob, TouchReply } from "./api";
import type { InteractionName } from "./interactions";
import type { TouchSpot } from "./touchBursts";
import { isMenuSpot, menuItemForSpot } from "./touchMenu";
import { updateReplyProgress } from "./replyProgress";
import type { ReplyProgress } from "./replyProgress";

type ScreenSpot = InteractionName | "arm";
export type TouchDetail = { spot: TouchSpot | "arm"; count: number; hold_ms?: number | null };

// recovered: shown again from the backend's running jobs after a reload or a
// tab switch (no stream of its own; the page polls its status instead).
export type PendingTouch = {
  requestId: number; detail?: TouchDetail[]; progress?: ReplyProgress; retryId?: string; recovered?: boolean;
};
type PendingTouchAction =
  | { type: "queued"; requestId: number; retryId?: string }
  | { type: "accepted"; requestId: number; detail: TouchDetail[]; jobId?: string }
  | { type: "status"; requestId: number; step: string; text: string }
  | { type: "settled"; requestId: number }
  | { type: "sync"; jobs: (TouchJob & { requestId: number })[] }
  | { type: "clear" };

function jobProgress(job: TouchJob): ReplyProgress {
  return { step: job.step || "thinking", text: job.text || "", slow: !!job.slow, jobId: job.job_id };
}

/** Running touch jobs from the backend -> recovered pending touches. Touches
 * this page still streams are left alone; recovered ones follow the list. */
function syncTouchJobs(pending: PendingTouch[], jobs: (TouchJob & { requestId: number })[]): PendingTouch[] {
  const byId = new Map(jobs.map((job) => [job.job_id, job]));
  const kept = pending.flatMap((touch) => {
    if (!touch.recovered) return [touch];
    const job = touch.progress?.jobId ? byId.get(touch.progress.jobId) : undefined;
    return job ? [{ ...touch, detail: job.detail, progress: jobProgress(job) }] : [];
  });
  // A live touch not yet accepted may be one of these jobs: add nothing yet.
  if (kept.some((touch) => !touch.recovered && !touch.progress?.jobId)) return kept;
  const known = new Set(kept.map((touch) => touch.progress?.jobId));
  const added = jobs.filter((job) => !known.has(job.job_id)).map((job): PendingTouch => ({
    requestId: job.requestId, detail: job.detail, progress: jobProgress(job), recovered: true,
    ...(job.retry_id ? { retryId: job.retry_id } : {}),
  }));
  return added.length || kept.length !== pending.length || kept.some((touch, i) => touch !== pending[i])
    ? [...kept, ...added] : pending;
}

export function pendingTouchReducer(pending: PendingTouch[], action: PendingTouchAction): PendingTouch[] {
  switch (action.type) {
    case "queued":
      return [...pending, { requestId: action.requestId,
        ...(action.retryId ? { retryId: action.retryId } : {}) }];
    case "sync":
      return syncTouchJobs(pending, action.jobs);
    case "accepted":
      // The backend's first status event says "queued" only when it really waits.
      const accepted: PendingTouch = { requestId: action.requestId, detail: action.detail,
        ...(action.jobId ? { progress: { step: "thinking", jobId: action.jobId } } : {}) };
      if (pending.some((touch) => touch.requestId === action.requestId)) {
        return pending.map((touch) => touch.requestId === action.requestId ? { ...touch, ...accepted } : touch);
      }
      return [...pending, accepted];
    case "status":
      return pending.map((touch) => touch.requestId === action.requestId
        ? { ...touch, progress: updateReplyProgress(touch.progress, action.text, action.step) } : touch);
    case "settled": {
      const remaining = pending.filter((touch) => touch.requestId !== action.requestId);
      return remaining.length === pending.length ? pending : remaining;
    }
    case "clear":
      return pending.length ? [] : pending;
  }
}

const TAP: Record<ScreenSpot, string> = {
  head: "You patted her head",
  chest: "You touched her chest",
  left_breast: "You brushed your hand against her left breast",
  right_breast: "You brushed your hand against her right breast",
  lips: "You touched her lips gently",
  left_cheek: "You poked her left cheek",
  right_cheek: "You poked her right cheek",
  neck: "You tickled her neck",
  belly: "You rubbed her belly",
  arm: "You poked her arm",
  left_arm: "You poked her left arm",
  right_arm: "You poked her right arm",
  left_shoulder: "You poked her left shoulder",
  right_shoulder: "You poked her right shoulder",
  left_hand: "You touched her left hand",
  right_hand: "You touched her right hand",
  left_waist: "You touched the left side of her waist",
  right_waist: "You touched the right side of her waist",
};

const HOLD: Partial<Record<ScreenSpot, string>> = {
  chest: "You held your hand over her chest for {1} s",
  left_breast: "You touched her left breast for {1} s",
  right_breast: "You touched her right breast for {1} s",
  lips: "You gently brushed your finger across her lips for {1} s",
  left_cheek: "You caressed her left cheek for {1} s",
  right_cheek: "You caressed her right cheek for {1} s",
  head: "You stroked her head for {1} s",
  left_arm: "You held her left arm for {1} s",
  right_arm: "You held her right arm for {1} s",
  neck: "You caressed her neck for {1} s",
  belly: "You rubbed her belly for {1} s",
  left_shoulder: "You massaged her left shoulder for {1} s",
  right_shoulder: "You massaged her right shoulder for {1} s",
  left_hand: "You held her left hand for {1} s",
  right_hand: "You held her right hand for {1} s",
  left_waist: "You held the left side of her waist for {1} s",
  right_waist: "You held the right side of her waist for {1} s",
};

const SECONDS_PRECISION = 1;
const MS_PER_SECOND = 1000;
const GENERIC = "You touched her";

export function touchLines(detail: TouchDetail[] | undefined,
                           translate: (key: string, vars?: Record<string, string>) => string,
                           language: string): string[] {
  if (!Array.isArray(detail) || !detail.length) return [translate(GENERIC)];
  const number = new Intl.NumberFormat(language, { maximumFractionDigits: SECONDS_PRECISION });
  return detail.map((burst) => {
    const spot = burst?.spot;
    if (typeof spot !== "string") return translate(GENERIC);
    const { quickBubble, holdBubble } = isMenuSpot(spot)
      ? menuItemForSpot(spot) ?? {} : { quickBubble: TAP[spot], holdBubble: HOLD[spot] };
    if (typeof quickBubble !== "string") return translate(GENERIC);
    const line = burst.hold_ms && holdBubble
      ? translate(holdBubble, { "1": number.format(burst.hold_ms / MS_PER_SECOND) })
      : translate(quickBubble);
    return burst.count > 1 ? translate("{1} (x{2})", { "1": line, "2": number.format(burst.count) }) : line;
  });
}

export function latestRealUserId(messages: MemoryMessage[]): number {
  return messages.reduce((last, row) =>
    row.role === "user" && !row.is_touch ? Math.max(last, row.id ?? 0) : last, 0);
}

export type TouchOutcome = {
  id: string; outcome: "cancelled" | "failed";
  detail: TouchDetail[]; after_user_id?: number; anchor_id?: number; touched_at?: number | null;
};

function touchOutcomeMessage(outcome: TouchOutcome): MemoryMessage {
  return { role: "user", content: "", is_touch: true, reply_outcome: outcome.outcome,
    touch_detail: outcome.detail, touch_outcome_id: outcome.id };
}

/** Failed/cancelled touch bubbles go where the touch happened: right after
 * the newest saved row at that time (anchor_id), not after every message. */
export function placeTouchOutcomes(messages: MemoryMessage[], outcomes: TouchOutcome[]): MemoryMessage[] {
  if (!outcomes.length) return messages;
  const anchored = outcomes.map((outcome, order) => ({
    message: touchOutcomeMessage(outcome), order,
    anchor: outcome.anchor_id ?? outcome.after_user_id ?? Number.MAX_SAFE_INTEGER,
    at: outcome.touched_at ?? 0,
  })).sort((a, b) => a.anchor - b.anchor || a.at - b.at || a.order - b.order);
  const out: MemoryMessage[] = [];
  let next = 0;
  for (const message of messages) {
    while (next < anchored.length && message.id != null && message.id > anchored[next].anchor) {
      out.push(anchored[next++].message);
    }
    out.push(message);
  }
  return [...out, ...anchored.slice(next).map(({ message }) => message)];
}

export function savedTouchRows(conversationId: number, { reply, detail, translationFailed }: TouchReply) {
  return [
    {
      role: "user", content: "", id: reply.userId, conversation_id: conversationId,
      is_touch: true, touch_detail: detail,
    },
    {
      role: "assistant", content: translationFailed ? "" : reply.response,
      id: reply.assistantId, conversation_id: conversationId,
      japanese: reply.japanese, has_japanese: !!reply.japanese,
      audio_url: reply.audioRelUrl, is_touch: true,
      ...(translationFailed ? { translation_failed: true } : {}),
    },
  ];
}

export function mergeTouchRows(messages: MemoryMessage[], rows: (MemoryMessage & { id: number })[],
                               deleted: ReadonlySet<number>): MemoryMessage[] {
  return rows.reduce((current, row) => {
    if (deleted.has(row.id) || current.some((message) => message.id === row.id)) return current;
    // A newer saved row or a typed message still being sent marks the place.
    // Failed/cancelled touch bubbles have no id either, but they belong where
    // the old touch happened and must not pull a new reply up the chat.
    const next = current.findIndex((message) => message.id == null
      ? !message.touch_outcome_id : message.id > row.id);
    return next < 0 ? [...current, row] : [...current.slice(0, next), row, ...current.slice(next)];
  }, messages);
}

import type { MemoryMessage, TouchReply } from "./api";
import type { InteractionName } from "./interactions";
import { updateReplyProgress } from "./replyProgress";
import type { ReplyProgress } from "./replyProgress";

type TouchSpot = InteractionName | "arm";
export type TouchDetail = { spot: TouchSpot; count: number; hold_ms?: number | null };

type PendingTouch = { requestId: number; detail?: TouchDetail[]; progress?: ReplyProgress; retryId?: string };
type PendingTouchAction =
  | { type: "queued"; requestId: number; retryId?: string }
  | { type: "accepted"; requestId: number; detail: TouchDetail[]; jobId?: string }
  | { type: "status"; requestId: number; step: string; text: string }
  | { type: "settled"; requestId: number }
  | { type: "clear" };

export function pendingTouchReducer(pending: PendingTouch[], action: PendingTouchAction): PendingTouch[] {
  switch (action.type) {
    case "queued":
      return [...pending, { requestId: action.requestId,
        ...(action.retryId ? { retryId: action.retryId } : {}) }];
    case "accepted":
      const accepted: PendingTouch = { requestId: action.requestId, detail: action.detail,
        ...(action.jobId ? { progress: { step: "queued", jobId: action.jobId } } : {}) };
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

const TAP: Record<TouchSpot, string> = {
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

const HOLD: Partial<Record<TouchSpot, string>> = {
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
    const hold = HOLD[burst?.spot];
    const tap = TAP[burst?.spot];
    if (typeof tap !== "string") return translate(GENERIC);
    const line = burst.hold_ms && hold
      ? translate(hold, { "1": number.format(burst.hold_ms / MS_PER_SECOND) })
      : translate(tap);
    return burst.count > 1 ? translate("{1} (x{2})", { "1": line, "2": number.format(burst.count) }) : line;
  });
}

export function latestRealUserId(messages: MemoryMessage[]): number {
  return messages.reduce((last, row) =>
    row.role === "user" && !row.is_touch ? Math.max(last, row.id ?? 0) : last, 0);
}

export function savedTouchRows(conversationId: number, { reply, detail }: TouchReply) {
  return [
    {
      role: "user", content: "", id: reply.userId, conversation_id: conversationId,
      is_touch: true, touch_detail: detail,
    },
    {
      role: "assistant", content: reply.response, id: reply.assistantId, conversation_id: conversationId,
      japanese: reply.japanese, has_japanese: !!reply.japanese,
      audio_url: reply.audioRelUrl, is_touch: true,
    },
  ];
}

export function mergeTouchRows(messages: MemoryMessage[], rows: (MemoryMessage & { id: number })[],
                               deleted: ReadonlySet<number>): MemoryMessage[] {
  return rows.reduce((current, row) => {
    if (deleted.has(row.id) || current.some((message) => message.id === row.id)) return current;
    const next = current.findIndex((message) => message.id == null || message.id > row.id);
    return next < 0 ? [...current, row] : [...current.slice(0, next), row, ...current.slice(next)];
  }, messages);
}

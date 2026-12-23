// What went through her mind as she said a line (backend inner_thoughts.py).
//
// She decides whether you may see it. A private one arrives as "locked" only:
// the backend keeps its text until she says yes.

export type InnerThought = {
  locked: boolean;
  /** Locked = null. */
  text: string | null;
  ja: string | null;
  /** Why she let you read it, or (opened) why she first kept it. Never sent
   *  for a locked one. */
  reason: string;
  reasonJa: string;
  /** She kept it private and then showed it when asked. */
  opened: boolean;
  /** She said no to the last asking. */
  refused: boolean;
  /** Locked: may she be asked now? (After a no, only once the talk moved on.) */
  canAsk: boolean;
  /** What she said when asked ("" when she only said yes or no). */
  answer: string;
  answerJa: string;
};

const words = (value: unknown) => (typeof value === "string" ? value.trim() : "");

/** The server's field, checked; undefined when there is nothing to show. */
export function normalizeInnerThought(raw: unknown): InnerThought | undefined {
  if (!raw || typeof raw !== "object") return undefined;
  const value = raw as Record<string, unknown>;
  const said = { answer: words(value.answer), answerJa: words(value.answer_ja) };
  if (value.locked === true) {
    return { locked: true, text: null, ja: null, reason: "", reasonJa: "", opened: false,
             refused: value.refused === true, canAsk: value.can_ask === true, ...said };
  }
  const text = words(value.text) || words(value.ja);
  if (value.locked !== false || !text) return undefined;
  return { locked: false, text, ja: words(value.ja) || null,
           reason: words(value.reason) || words(value.reason_ja), reasonJa: words(value.reason_ja), opened: value.opened === true,
           refused: false, canAsk: false, ...said };
}

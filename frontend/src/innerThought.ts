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

// A thought usually takes seconds, but after cloud trouble it is tried again
// for an hour (inner_thoughts.py RETRY_AFTER_S). The backend holds the first
// requests open; a browser allows about six connections, so only MAX_HELD of
// the whole page may be held at once, and late ones are only asked for briefly.
export const HELD_POLLS = 3;
export const MAX_HELD = 2;
const HOLD_MS = 20_000;            // inner_thoughts.py PAGE_WAIT_S
const SOON_MS = 5_000;             // one of the first asks, but no room to hold it
const QUICK_MS = 15_000;
const QUICK_FOR_MS = 7 * 60_000;   // then once a minute
const SLOW_MS = 60_000;
export const GIVE_UP_MS = 70 * 60_000;
const MAX_ERRORS = 20;             // in a row: a phone without Wi-Fi for a while
let held = 0;

/** Ask until the thought is there, there is none (undefined), or it took too
 *  long ("pending"). `ask(true)` may be held open, `ask(false)` answers at once. */
export async function pollInnerThought(
  ask: (hold: boolean) => Promise<InnerThought | "pending" | undefined>,
  sleep: (ms: number) => Promise<void> = (ms) => new Promise((done) => setTimeout(done, ms)),
): Promise<InnerThought | "pending" | undefined> {
  let waited = 0;
  let errors = 0;
  for (let i = 0; waited < GIVE_UP_MS; i++) {
    const hold = i < HELD_POLLS && held < MAX_HELD;
    const pause = hold ? 0 : i < HELD_POLLS ? SOON_MS : waited < QUICK_FOR_MS ? QUICK_MS : SLOW_MS;
    if (pause) await sleep(pause);
    waited += pause || HOLD_MS;
    if (hold) held++;
    try {
      const found = await ask(hold);
      if (found !== "pending") return found;
      errors = 0;
    } catch (error) {
      if (++errors >= MAX_ERRORS) throw error;
    } finally {
      if (hold) held--;
    }
  }
  return "pending";
}

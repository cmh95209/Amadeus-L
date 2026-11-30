import type { MemoryMessage } from "./api";
import type { InteractionName } from "./interactions";

type TouchSpot = InteractionName | "arm";
export type TouchDetail = { spot: TouchSpot; count: number; hold_ms?: number | null };

const TAP: Record<TouchSpot, string> = {
  head: "You patted her head",
  chest: "You touched her chest",
  neck: "You tickled her neck",
  belly: "You rubbed her belly",
  arm: "You poked her arm",
  left_arm: "You poked her left arm",
  right_arm: "You poked her right arm",
  left_shoulder: "You poked her left shoulder",
  right_shoulder: "You poked her right shoulder",
  left_hand: "You touched her left hand",
  right_hand: "You touched her right hand",
  left_waist: "You touched her waist",
  right_waist: "You touched her waist",
};

const HOLD: Partial<Record<TouchSpot, string>> = {
  left_hand: "You held her left hand for {1} s",
  right_hand: "You held her right hand for {1} s",
  left_waist: "You held her by the waist for {1} s",
  right_waist: "You held her by the waist for {1} s",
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

export function mergeTouchRows(messages: MemoryMessage[], rows: (MemoryMessage & { id: number })[],
                               deleted: ReadonlySet<number>): MemoryMessage[] {
  return rows.reduce((current, row) => {
    if (deleted.has(row.id) || current.some((message) => message.id === row.id)) return current;
    const next = current.findIndex((message) => message.id == null || message.id > row.id);
    return next < 0 ? [...current, row] : [...current.slice(0, next), row, ...current.slice(next)];
  }, messages);
}

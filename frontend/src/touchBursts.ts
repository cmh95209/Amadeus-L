import type { InteractionName } from "./interactions";
import type { MenuSpot } from "./touchMenu";

// Keep payload bounds in sync with backend/touch_reactions.py.
export const TOUCH_TUNABLES = {
  windowMs: 1_500,
  // Shorter presses are taps. Holds count up to the cap.
  holdMinMs: 400,
  holdCapMs: 3_000,
  motionCooldownMs: 4_000,
  maxTaps: 32,
  maxSinceMs: 24 * 60 * 60 * 1000,
  noticeMs: 5_000,
  // How often a page that came back (reload, tab switch) checks touches still running.
  jobPollMs: 2_000,
};

export type TouchMode = "natural" | "pre-recorded";
export type TouchSpot = InteractionName | MenuSpot;

export type TouchBurst = {
  spot: TouchSpot;
  count: number;
  elapsed_ms: number;
  since_ms: number | null;
  hold_ms?: number;
};

type Timer = ReturnType<typeof setTimeout>;
type Clock = {
  now: () => number;
  set: (run: () => void, delay: number) => Timer;
  clear: (timer: Timer) => void;
};

const clock: Clock = {
  now: () => performance.now(),
  set: (run, delay) => setTimeout(run, delay),
  clear: (timer) => clearTimeout(timer),
};

/** A hold is committed by release or pointer leave. Cancellation discards it. */
export class TouchHold {
  private active?: { spot: InteractionName; start: number; timer?: Timer; finish?: () => void };
  private suppress?: InteractionName;

  constructor(private readonly time: Clock = clock) {}

  // A live pose starts on contact and must end even on cancellation.
  // Classic clips keep their original delayed start.
  start(spot: InteractionName, motion: () => void, finish?: () => void) {
    this.cancel();
    this.active = {
      spot, start: this.time.now(),
      timer: finish ? undefined : this.time.set(motion, TOUCH_TUNABLES.holdMinMs),
      finish,
    };
    if (finish) motion();
  }

  cancel(spot?: InteractionName) {
    if (this.active && (spot === undefined || this.active.spot === spot)) {
      const { timer, finish } = this.active;
      this.active = undefined;
      if (timer !== undefined) this.time.clear(timer);
      finish?.();
    }
    if (spot === undefined || this.suppress === spot) this.suppress = undefined;
  }

  release(spot: InteractionName): number | undefined {
    const hold = this.active;
    if (!hold || hold.spot !== spot) return;
    const held = this.time.now() - hold.start;
    this.cancel(spot);
    if (held < TOUCH_TUNABLES.holdMinMs) return;
    this.suppress = spot;
    return Math.min(held, TOUCH_TUNABLES.holdCapMs);
  }

  consumeClick(spot: InteractionName): boolean {
    if (this.suppress !== spot) return false;
    this.suppress = undefined;
    return true;
  }
}

type Pending = {
  first: number;
  spots: Map<TouchSpot | typeof CHEST_GROUP, { first: number; burst: TouchBurst }>;
  timer: Timer;
  deliver: Deliver;
  interrupted: boolean;
};

type Deliver = (bursts: TouchBurst[], chestBurst: TouchBurst | undefined, interrupted: boolean) => void;
const CHEST_GROUP = Symbol("chest group");
const CHEST_SPOTS = new Set<TouchSpot>(["chest", "left_breast", "right_breast"]);

/** A fixed window groups taps on any spot, with separate counts and pacing. */
export class TouchBursts {
  private pending?: Pending;
  private readonly lastTap = new Map<TouchSpot | typeof CHEST_GROUP, number>();
  private readonly lastMotion = new Map<TouchSpot, number>();

  constructor(private readonly time: Clock = clock) {}

  private finish(pending: Pending) {
    if (this.pending !== pending) return;
    this.time.clear(pending.timer);
    this.pending = undefined;
    const chest = pending.spots.get(CHEST_GROUP)?.burst;
    pending.spots.delete(CHEST_GROUP);
    pending.deliver(Array.from(pending.spots.values(), (spot) => spot.burst), chest, pending.interrupted);
  }

  private remember(spot: TouchSpot | typeof CHEST_GROUP, now: number) {
    const previous = this.lastTap.get(spot);
    this.lastTap.set(spot, now);
    return previous === undefined ? null : Math.min(TOUCH_TUNABLES.maxSinceMs, Math.round(now - previous));
  }

  private add(spot: TouchSpot, deliver: Deliver, interrupted: boolean, holdMs?: number) {
    const now = this.time.now();
    const since = this.remember(spot, now);
    const chest = CHEST_SPOTS.has(spot);
    const chestSince = chest ? this.remember(CHEST_GROUP, now) : null;
    if (this.pending && now - this.pending.first >= TOUCH_TUNABLES.windowMs) {
      this.finish(this.pending);
    }
    let opened = false;
    if (!this.pending) {
      const pending: Pending = {
        first: now, spots: new Map(), deliver, interrupted: false,
        timer: this.time.set(() => this.finish(pending), TOUCH_TUNABLES.windowMs),
      };
      this.pending = pending;
      opened = true;
    }
    this.pending.interrupted ||= interrupted;
    this.addToSpot(this.pending, spot, now, since, holdMs);
    // The server may use the same timing as if all three spots had been chest.
    if (chest) this.addToSpot(this.pending, CHEST_GROUP, now, chestSince, holdMs);
    return opened;
  }

  private addToSpot(pending: Pending, spot: TouchSpot | typeof CHEST_GROUP, now: number,
                    since: number | null, holdMs?: number) {
    const activeSpot = pending.spots.get(spot);
    if (activeSpot) {
      if (holdMs !== undefined) {
        activeSpot.burst.hold_ms = Math.max(activeSpot.burst.hold_ms ?? 0, holdMs);
      } else if (activeSpot.burst.count < TOUCH_TUNABLES.maxTaps) {
        activeSpot.burst.count += 1;
        activeSpot.burst.elapsed_ms = Math.round(now - activeSpot.first);
      }
      return;
    }
    const burst: TouchBurst = {
      spot: spot === CHEST_GROUP ? "chest" : spot, count: 1, elapsed_ms: 0, since_ms: since,
    };
    if (holdMs !== undefined) burst.hold_ms = holdMs;
    pending.spots.set(spot, { first: now, burst });
  }

  tap(spot: TouchSpot, deliver: Deliver, interrupted = false) {
    return this.add(spot, deliver, interrupted);
  }

  /** A finished hold (ms, capped) joins the current window like a tap would. */
  hold(spot: TouchSpot, ms: number, deliver: Deliver, interrupted = false) {
    const holdMs = Math.max(1, Math.min(TOUCH_TUNABLES.holdCapMs, Math.round(ms)));
    return this.add(spot, deliver, interrupted, holdMs);
  }

  canStartMotion(spot: TouchSpot) {
    return this.time.now() - (this.lastMotion.get(spot) ?? -Infinity) >= TOUCH_TUNABLES.motionCooldownMs;
  }

  motionStarted(spot: TouchSpot) {
    this.lastMotion.set(spot, this.time.now());
  }

  cancelPending() {
    if (this.pending) this.time.clear(this.pending.timer);
    this.pending = undefined;
  }

  reset() {
    this.cancelPending();
    this.lastTap.clear();
    this.lastMotion.clear();
  }
}

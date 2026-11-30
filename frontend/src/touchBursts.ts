import type { InteractionName } from "./interactions";

// Keep payload bounds in sync with backend/touch_reactions.py.
export const TOUCH_TUNABLES = {
  windowMs: 1_500,
  // Press-and-hold on hands/waist: shorter presses are taps; holds count up to the cap.
  holdMinMs: 400,
  holdCapMs: 3_000,
  motionCooldownMs: 4_000,
  maxTaps: 32,
  maxBusyTaps: 64,
  maxSinceMs: 24 * 60 * 60 * 1000,
  noticeMs: 5_000,
};

export type TouchMode = "natural" | "pre-recorded";

export type TouchBurst = {
  spot: InteractionName;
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
  private active?: { spot: InteractionName; start: number; timer: Timer };
  private suppress?: InteractionName;

  constructor(private readonly time: Clock = clock) {}

  start(spot: InteractionName, motion: () => void) {
    this.cancel();
    this.active = {
      spot, start: this.time.now(),
      timer: this.time.set(motion, TOUCH_TUNABLES.holdMinMs),
    };
  }

  cancel(spot?: InteractionName) {
    if (this.active && (spot === undefined || this.active.spot === spot)) {
      this.time.clear(this.active.timer);
      this.active = undefined;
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
  spots: Map<InteractionName, { first: number; burst: TouchBurst }>;
  timer: Timer;
  deliver: (bursts: TouchBurst[]) => void;
};

/** A fixed window groups taps on any spot, with separate counts and pacing. */
export class TouchBursts {
  private pending?: Pending;
  private readonly lastTap = new Map<InteractionName, number>();
  private readonly lastMotion = new Map<InteractionName, number>();
  private busyTaps = 0;

  constructor(private readonly time: Clock = clock) {}

  private finish(pending: Pending) {
    if (this.pending !== pending) return;
    this.time.clear(pending.timer);
    this.pending = undefined;
    pending.deliver(Array.from(pending.spots.values(), (spot) => spot.burst));
  }

  tap(spot: InteractionName, deliver?: (bursts: TouchBurst[]) => void) {
    const now = this.time.now();
    const previous = this.lastTap.get(spot);
    this.lastTap.set(spot, now);
    if (!deliver) {
      this.busyTaps += 1;
      return;
    }
    if (this.pending && now - this.pending.first >= TOUCH_TUNABLES.windowMs) {
      this.finish(this.pending);
    }
    const activeSpot = this.pending?.spots.get(spot);
    if (activeSpot) {
      if (activeSpot.burst.count < TOUCH_TUNABLES.maxTaps) {
        activeSpot.burst.count += 1;
        activeSpot.burst.elapsed_ms = Math.round(now - activeSpot.first);
      }
      return;
    }
    const burst: TouchBurst = {
      spot, count: 1, elapsed_ms: 0,
      since_ms: previous === undefined ? null : Math.min(TOUCH_TUNABLES.maxSinceMs, Math.round(now - previous)),
    };
    if (!this.pending) {
      const pending: Pending = {
        first: now, spots: new Map(), deliver,
        timer: this.time.set(() => this.finish(pending), TOUCH_TUNABLES.windowMs),
      };
      this.pending = pending;
    }
    this.pending.spots.set(spot, { first: now, burst });
  }

  /** A finished hold (ms, capped) joins the current window like a tap would. */
  hold(spot: InteractionName, ms: number, deliver: (bursts: TouchBurst[]) => void) {
    const holdMs = Math.max(1, Math.min(TOUCH_TUNABLES.holdCapMs, Math.round(ms)));
    const now = this.time.now();
    const previous = this.lastTap.get(spot);
    this.lastTap.set(spot, now);
    if (this.pending && now - this.pending.first >= TOUCH_TUNABLES.windowMs) {
      this.finish(this.pending);
    }
    const activeSpot = this.pending?.spots.get(spot);
    if (activeSpot) {
      activeSpot.burst.hold_ms = Math.max(activeSpot.burst.hold_ms ?? 0, holdMs);
      return;
    }
    const burst: TouchBurst = {
      spot, count: 1, elapsed_ms: 0, hold_ms: holdMs,
      since_ms: previous === undefined ? null : Math.min(TOUCH_TUNABLES.maxSinceMs, Math.round(now - previous)),
    };
    if (!this.pending) {
      const pending: Pending = {
        first: now, spots: new Map(), deliver,
        timer: this.time.set(() => this.finish(pending), TOUCH_TUNABLES.windowMs),
      };
      this.pending = pending;
    }
    this.pending.spots.set(spot, { first: now, burst });
  }

  previousBusyTaps() {
    return Math.min(this.busyTaps, TOUCH_TUNABLES.maxBusyTaps);
  }

  acknowledgeBusyTaps(count: number) {
    this.busyTaps = Math.max(0, this.busyTaps - count);
  }

  restoreBusyTaps(count: number) {
    this.busyTaps += count;
  }

  canStartMotion(spot: InteractionName) {
    return this.time.now() - (this.lastMotion.get(spot) ?? -Infinity) >= TOUCH_TUNABLES.motionCooldownMs;
  }

  motionStarted(spot: InteractionName) {
    this.lastMotion.set(spot, this.time.now());
  }

  reset() {
    if (this.pending) this.time.clear(this.pending.timer);
    this.pending = undefined;
    this.lastTap.clear();
    this.lastMotion.clear();
    this.busyTaps = 0;
  }
}

import type { InteractionName } from "./interactions";

// Keep payload bounds in sync with backend/touch_reactions.py.
export const TOUCH_TUNABLES = {
  windowMs: 1_500,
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

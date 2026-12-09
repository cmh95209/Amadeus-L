import type { Liveliness } from "./contract";

// TUNABLES
const TUNABLES = {
  blinkMinMs: 2_200,
  blinkRangeMs: 4_000,
  blinkCloseMs: 65,
  blinkOpenMs: 110,
  doubleChance: 0.16,
  doubleGapMs: 115,
  glanceMinMs: 1_500,
  glanceRangeMs: 3_800,
  glanceEaseMs: 160,
  glanceX: 0.19,
  glanceY: 0.12,
  driftStartMs: 90_000,
  driftFullMs: 360_000,
  maxDrift: 0.24,
  breathSeconds: 4.4,
  breathAmplitude: 0.34,
  breathVariance: 0.06,
  amplitude: { off: 0, subtle: 0.55, lively: 1 },
};

export type AvatarClock = () => number;
export type MicroPose = {
  eyeOpen: number;
  closing: boolean;
  gazeX: number;
  gazeY: number;
  breath: number;
};

export const REST_POSE: MicroPose = { eyeOpen: 1, closing: false, gazeX: 0, gazeY: 0, breath: 0.5 };

export function createMicroLife(seed: number, now: AvatarClock) {
  let randomState = seed >>> 0;
  const random = () => {
    randomState = (Math.imul(randomState, 1664525) + 1013904223) >>> 0;
    return randomState / 0x100000000;
  };
  const born = now();
  let lastActivity = born;
  let blinkAt = born + nextBlink();
  let doubleBlink = false;
  let glanceAt = born + TUNABLES.glanceMinMs;
  let glanceStart = born;
  let fromX = 0, fromY = 0, nextX = 0, nextY = 0;

  function nextBlink() {
    return TUNABLES.blinkMinMs + random() * TUNABLES.blinkRangeMs;
  }

  return {
    markActive(at = now()) { lastActivity = at; },
    sample(liveliness: Liveliness, held?: { gaze?: boolean; eyelids?: boolean }, at = now(), out?: MicroPose): MicroPose {
      const amplitude = TUNABLES.amplitude[liveliness];
      if (!amplitude) return REST_POSE;
      const blinkLength = TUNABLES.blinkCloseMs + TUNABLES.blinkOpenMs;
      if (at >= blinkAt + blinkLength) {
        if (!doubleBlink && random() < TUNABLES.doubleChance) {
          blinkAt = Math.max(at, blinkAt + blinkLength + TUNABLES.doubleGapMs);
          doubleBlink = true;
        } else {
          blinkAt = at + nextBlink();
          doubleBlink = false;
        }
      }
      if (at >= glanceAt) {
        glanceStart = at;
        glanceAt = at + TUNABLES.glanceMinMs + random() * TUNABLES.glanceRangeMs;
        fromX = nextX;
        fromY = nextY;
        nextX = (random() * 2 - 1) * TUNABLES.glanceX;
        nextY = (random() * 2 - 1) * TUNABLES.glanceY;
      }
      const blink = at - blinkAt;
      const closing = blink >= 0 && blink < TUNABLES.blinkCloseMs;
      const blinkOpen = blink < 0 ? 1 : closing ? 1 - blink / TUNABLES.blinkCloseMs
        : Math.min(1, (blink - TUNABLES.blinkCloseMs) / TUNABLES.blinkOpenMs);
      const ease = Math.min(1, (at - glanceStart) / TUNABLES.glanceEaseMs);
      const drift = Math.max(0, Math.min(1, (at - lastActivity - TUNABLES.driftStartMs) /
        (TUNABLES.driftFullMs - TUNABLES.driftStartMs))) * TUNABLES.maxDrift * amplitude;
      const time = (at - born) / 1000;
      const breath = 0.5 + Math.sin(time * Math.PI * 2 / TUNABLES.breathSeconds + Math.sin(time / 9) * 0.4) *
        (TUNABLES.breathAmplitude + TUNABLES.breathVariance * Math.sin(time / 5)) * amplitude;
      const pose = out ?? { ...REST_POSE };
      pose.eyeOpen = held?.eyelids ? 1 : blinkOpen * (1 - drift);
      pose.closing = !held?.eyelids && closing;
      pose.gazeX = held?.gaze ? 0 : (fromX + (nextX - fromX) * ease) * amplitude;
      pose.gazeY = held?.gaze ? 0 : (fromY + (nextY - fromY) * ease) * amplitude - drift;
      pose.breath = breath;
      return pose;
    },
  };
}

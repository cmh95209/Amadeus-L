import type { AvatarChannel, AvatarPreferences, Cue, EmotionDimensions, Rating } from "./contract";
import type { MicroPose } from "./microLife";

// TUNABLES
export const DEFAULT_PREFERENCES: AvatarPreferences = { liveliness: "subtle", adult: false };

export type PulseResult = "started" | "busy" | "not-ready" | "missing" | "unsupported" | "blocked" | "stale" | "invalid";
export type ResetReason = "scene" | "adult-revoked";
export type ResolvedCue = Cue | { group: "emotionDimensions"; dimensions: EmotionDimensions };
export type ResolvedState = {
  epoch: number;
  preferences: AvatarPreferences;
  channels: Partial<{ [Group in AvatarChannel]: Extract<ResolvedCue, { group: Group }> }>;
  micro: MicroPose;
};

export type AvatarCapabilities = {
  parameterIds: readonly string[];
  maxRating: Rating;
  supports: (cue: ResolvedCue) => boolean;
};

export interface AvatarBackend<Surface = unknown> {
  init(surface: Surface): Promise<void>;
  destroy(): void;
  capabilities(): AvatarCapabilities;
  apply(resolved: ResolvedState, dt: number): void;
  playReaction(cues: readonly ResolvedCue[], rating: Rating): PulseResult;
  reset(epoch: number, reason: ResetReason): void;
  isContextLost(): boolean;
}

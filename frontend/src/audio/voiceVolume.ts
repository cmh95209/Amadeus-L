/**
 * Voice volume (0%..150%) and mute preference stored per browser/device.
 *
 * Volume is applied through a Web Audio GainNode placed AFTER the lip-sync
 * AnalyserNode (so turning her down never shrinks her mouth movement) and
 * BEFORE an anti-clipping DynamicsCompressorNode (so boosting above 100%
 * stays clean).
 */

// ---- TUNABLES ---------------------------------------------------------------
export const VOICE_VOLUME_TUNABLES = {
  min: 0,
  max: 150,
  defaultVolume: 100,
  step: 1,
  volumeKey: "amadeusVoiceVolume",
  mutedKey: "amadeusVoiceMuted",
  /** Short ramp (seconds) so live volume/mute changes never click or pop. */
  rampSeconds: 0.015,
  /** Soft limiter settings to prevent harsh clipping when volume > 100%. */
  limiterThresholdDb: -2,
  limiterKneeDb: 6,
  limiterRatio: 12,
  limiterAttackS: 0.003,
  limiterReleaseS: 0.1,
} as const;
// -----------------------------------------------------------------------------

export function clampVolume(value: number): number {
  if (!Number.isFinite(value)) return VOICE_VOLUME_TUNABLES.defaultVolume;
  return Math.min(
    VOICE_VOLUME_TUNABLES.max,
    Math.max(VOICE_VOLUME_TUNABLES.min, Math.round(value)),
  );
}

export function loadVoiceVolume(): number {
  try {
    const raw = localStorage.getItem(VOICE_VOLUME_TUNABLES.volumeKey);
    if (raw === null || raw.trim() === "") return VOICE_VOLUME_TUNABLES.defaultVolume;
    return clampVolume(Number(raw));
  } catch {
    return VOICE_VOLUME_TUNABLES.defaultVolume;
  }
}

export function saveVoiceVolume(volume: number): void {
  try {
    localStorage.setItem(VOICE_VOLUME_TUNABLES.volumeKey, String(clampVolume(volume)));
  } catch {
    // storage unavailable; setting still applies for this session
  }
}

export function loadVoiceMuted(): boolean {
  try {
    return localStorage.getItem(VOICE_VOLUME_TUNABLES.mutedKey) === "1";
  } catch {
    return false;
  }
}

export function saveVoiceMuted(muted: boolean): void {
  try {
    localStorage.setItem(VOICE_VOLUME_TUNABLES.mutedKey, muted ? "1" : "0");
  } catch {
    // storage unavailable; setting still applies for this session
  }
}

/** Linear gain multiplier (0.0 .. 1.5) for the Web Audio GainNode. */
export function effectiveGain(volumePercent: number, muted: boolean): number {
  if (muted) return 0;
  return clampVolume(volumePercent) / 100;
}

import { readMoreTouchOptions, saveMoreTouchOptions } from "../touchMenu";
import type { AvatarPreferences, Liveliness } from "./contract";

// TUNABLES
const STORAGE_KEY = "amadeus.avatarLiveliness";
const ADULT_CONFIRMATION_KEY = "amadeus.adultConfirmed";
export const LIVELINESS_CHOICES = [
  { value: "off", label: "Off" },
  { value: "subtle", label: "Subtle" },
  { value: "lively", label: "Lively" },
] as const;

export function readAvatarPreferences(): AvatarPreferences {
  let liveliness: Liveliness = "subtle";
  try {
    const saved = localStorage.getItem(STORAGE_KEY);
    if (saved === "off" || saved === "lively") liveliness = saved;
  } catch { /* This device can still change the setting for this session. */ }
  return { liveliness, adult: readMoreTouchOptions() };
}

export function saveLiveliness(value: Liveliness) {
  try { localStorage.setItem(STORAGE_KEY, value); }
  catch { /* This device can still change the setting for this session. */ }
}

export const saveAdultPreference = saveMoreTouchOptions;

export function readAdultConfirmation(): boolean {
  if (readMoreTouchOptions()) return true;
  try { return localStorage.getItem(ADULT_CONFIRMATION_KEY) === "1"; }
  catch { return false; }
}

export function saveAdultConfirmation() {
  try { localStorage.setItem(ADULT_CONFIRMATION_KEY, "1"); }
  catch { /* The confirmation still counts for this session. */ }
}

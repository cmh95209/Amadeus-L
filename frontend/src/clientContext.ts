export const DEVICES = ["desktop", "phone", "glasses"] as const;
export type ClientDevice = typeof DEVICES[number];
export type DevicePreference = ClientDevice | "auto" | "untagged";

const DEVICE_KEY = "amadeus.clientDevice";
const LOCAL_HOSTS = ["127.0.0.1", "localhost", "[::1]", ""];
const MOBILE_AGENT = /iphone|ipod|windows phone|mobile/i;
const DESKTOP_AGENT = /windows nt|macintosh|x11|cros/i;
let cachedPreference: DevicePreference | undefined;

export function parseDevice(value: unknown): ClientDevice | null {
  return DEVICES.find((device) => device === value) ?? null;
}

export function loadDevicePreference(): DevicePreference {
  if (cachedPreference !== undefined) return cachedPreference;
  try {
    const value = localStorage.getItem(DEVICE_KEY);
    return value === "untagged" ? value : parseDevice(value) ?? "auto";
  } catch {
    return "auto";
  }
}

export function saveDevicePreference(value: DevicePreference) {
  cachedPreference = value;
  try { localStorage.setItem(DEVICE_KEY, value); } catch { /* Storage can be disabled. */ }
}

export function guessDevice(host: string, agent: string, mobile?: boolean): ClientDevice | null {
  if (mobile || MOBILE_AGENT.test(agent)) return "phone";
  if (LOCAL_HOSTS.includes(host) || mobile === false || DESKTOP_AGENT.test(agent)) return "desktop";
  return null;
}

export function currentDevice(preference = loadDevicePreference()): ClientDevice | null {
  if (preference === "untagged") return null;
  if (preference !== "auto") return preference;
  if (typeof window === "undefined") return null;
  const browser = navigator as Navigator & { userAgentData?: { mobile?: boolean } };
  return guessDevice(window.location.hostname, browser.userAgent, browser.userAgentData?.mobile);
}

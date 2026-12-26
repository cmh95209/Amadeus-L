import { useEffect, useRef, useState } from "react";
import {
  checkForUpdates, getUpdateStatus, markUpdateSeen, setCheckAtStart, startUpdate,
  type UpdateStatus,
} from "./api";
import { clearGreetingSessionForUpdate } from "./greetingFlow";
import { RESTART_GREET_KEY } from "./useSystemStatus";

// ---- TUNABLES ----
const CACHE_POLL_MS = 30_000;
const RECONNECT_POLL_MS = 2_000;
const RECONNECT_TIMEOUT_MS = 5_000;
const PENDING_UPDATE_KEY = "amadeusUpdatePending";
const START_FAILED = "The update could not be started.";

function readPendingUpdate(): string | null {
  try {
    return sessionStorage.getItem(PENDING_UPDATE_KEY);
  } catch {
    return null;
  }
}

function writePendingUpdate(session: string | null) {
  try {
    if (session) sessionStorage.setItem(PENDING_UPDATE_KEY, session);
    else sessionStorage.removeItem(PENDING_UPDATE_KEY);
  } catch {
    // Reconnecting still works as long as this page stays open.
  }
}

export function useUpdates(viewingSystem: boolean) {
  const [status, setStatus] = useState<UpdateStatus | null>(null);
  const [busy, setBusy] = useState(false);
  const [pending, setPending] = useState(readPendingUpdate);
  const [error, setError] = useState("");
  const generation = useRef(0);
  const mutating = useRef(false);

  useEffect(() => {
    if (pending) return;
    async function readCache() {
      if (mutating.current) return;
      const request = ++generation.current;
      try {
        const next = await getUpdateStatus();
        if (request === generation.current) setStatus(next);
      } catch {
        // The launcher may still be starting, or the backend restarting.
      }
    }

    void readCache();
    const poll = window.setInterval(readCache, CACHE_POLL_MS);
    window.addEventListener("focus", readCache);
    return () => {
      ++generation.current;
      window.clearInterval(poll);
      window.removeEventListener("focus", readCache);
    };
  }, [viewingSystem, pending]);

  useEffect(() => {
    if (!pending) return;
    let cancelled = false;
    let retry: number | undefined;
    let request: AbortController | undefined;

    async function reconnect() {
      const controller = new AbortController();
      request = controller;
      const timeout = window.setTimeout(() => controller.abort(), RECONNECT_TIMEOUT_MS);
      try {
        const next = await getUpdateStatus(controller.signal);
        if (cancelled) return;
        if (next.update_session && next.update_session !== pending && !next.update_restarting) {
          writePendingUpdate(null);
          clearGreetingSessionForUpdate(
            typeof sessionStorage !== "undefined" ? sessionStorage : null,
            RESTART_GREET_KEY,
          );
          window.location.reload();
          return;
        }
        if (next.update_session === pending && next.update_download_failed) {
          writePendingUpdate(null);
          setPending(null);
          setStatus(next);
          setError(START_FAILED);
          return;
        }
      } catch {
        // The backend goes offline while the installer runs.
      } finally {
        window.clearTimeout(timeout);
      }
      if (!cancelled) retry = window.setTimeout(reconnect, RECONNECT_POLL_MS);
    }

    void reconnect();
    return () => {
      cancelled = true;
      request?.abort();
      window.clearTimeout(retry);
    };
  }, [pending]);

  useEffect(() => {
    if (pending || !viewingSystem || !status?.unseen || !status.release || mutating.current) return;
    // The server compares this exact tag to the current cache under its write lock.
    const request = generation.current;
    void markUpdateSeen(status.release.tag).then((next) => {
      if (request === generation.current) setStatus(next);
    }).catch(() => undefined);
  }, [viewingSystem, status, pending]);

  async function change(action: () => Promise<UpdateStatus | void>, failure: string) {
    if (pending || mutating.current) return;
    mutating.current = true;
    ++generation.current;
    setBusy(true);
    setError("");
    try {
      const next = await action();
      if (next) setStatus(next);
    } catch {
      setError(failure);
    } finally {
      mutating.current = false;
      setBusy(false);
    }
  }

  return {
    status, busy, updating: !!pending, error,
    check: () => change(checkForUpdates, "Could not check for updates."),
    setAtStart: (enabled: boolean) => change(
      () => setCheckAtStart(enabled), "Could not save the update preference."),
    start: () => change(async () => {
      const { update_session } = await startUpdate();
      if (!update_session) throw new Error(START_FAILED);
      writePendingUpdate(update_session);
      setPending(update_session);
    }, START_FAILED),
  };
}

export type UpdatesHook = ReturnType<typeof useUpdates>;

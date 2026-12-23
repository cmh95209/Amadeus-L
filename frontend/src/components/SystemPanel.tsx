import { Fragment, useState } from "react";
import { serviceAction, type ServiceName, type Services } from "../api";
import type { SystemStatusHook } from "../useSystemStatus";
import type { UpdatesHook } from "../useUpdates";
import { UpdatePanel } from "./UpdatePanel";
import {
  PART_TITLES,
  describePart,
  formatElapsed,
  partStates,
  type PartName,
  type ModelRole,
} from "../systemStatus";

/** Settings -> System (2026-11-01): the live state of her parts and the
 *  Restart button (so a restart needs no remote desktop). */
export function SystemPanel({ sys, updates }: { sys: SystemStatusHook; updates: UpdatesHook }) {
  return (
    <>
      <LiveStatusPanel sys={sys} version={updates.status?.app_version} />
      <UpdatePanel updates={updates} />
    </>
  );
}

function LiveStatusPanel({ sys, version }: { sys: SystemStatusHook; version?: string | null }) {
  const [confirming, setConfirming] = useState(false);
  const states = partStates(sys.status, sys.restarting, sys.unreachable);
  const services = sys.status?.services;
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  const locked = busy || sys.restarting || sys.requesting || sys.unreachable;
  const transitioning = [states.memory, states.voice].some(s => s === "starting" || s === "stopping");
  const canRestart = !transitioning && !busy && !!sys.status?.launcher && !sys.restarting && !sys.unreachable;

  async function run(work: () => Promise<unknown>) {
    if (locked) return;
    setBusy(true);
    setFailed(false);
    try {
      await work();
    } catch {
      setFailed(true);
    } finally {
      sys.refresh();
      setBusy(false);
    }
  }

  function controls(part: ServiceName, on: boolean, changing = false) {
    if (!services?.control || (part === "memory" && !services.memoryInstalled)) return null;
    return (
      <div className="service-controls">
        <button type="button" disabled={locked || changing || (!on && part === "builtin" && !services.inUse)}
          onClick={() => {
            if (on && part === "memory" && !window.confirm("Unloading memory also stops semantic search. Continue?")) return;
            if (on && part === "builtin" && !window.confirm("Unload frees memory. Load a model to resume chatting.")) return;
            void run(() => serviceAction(part, on ? "unload" : "load"));
          }}>{on ? "Unload" : "Load"}</button>
      </div>
    );
  }

  function roleRow(title: string, role: ModelRole) {
    const local = role.builtin && !role.shared;
    const state = local ? services?.builtin : undefined;
    const label = role.shared ? "Same as main" : state === "loaded" ? "Running" :
      state === "loading" ? "Loading..." : state === "failed" ? "Request failed" :
      state === "unloaded" ? "Off" : role.name ? "Selected" : "Not set";
    const tone = state === "loaded" ? "ok" : state === "loading" ? "busy" :
      state === "failed" ? "bad" : "quiet";
    return (
      <li className={"system-part model-role tone-" + tone}>
        <span className="system-dot" aria-hidden="true" />
        <span className="system-part-name">
          {title}
          <small>{role.provider}{role.name && <> · <bdi translate="no">{role.name}</bdi></>}</small>
        </span>
        <span className="system-part-state">{label}</span>
        {local && state && controls("builtin", state === "loaded", state === "loading")}
      </li>
    );
  }

  return (
    <div className="settings-section">
      <div className="system-heading">
        <h4 className="settings-section-title system-status-title">
          <span>Live status</span>
          {version && <> <small className="settings-help">{`Amadeus ${version}`}</small></>}
        </h4>
        {sys.restarting && (
          <span className="system-progress" role="status">
            <span className="system-spinner" aria-hidden="true" />
            {sys.otherRestart
              ? "Restarting (asked from another device)..."
              : `Restarting... ${formatElapsed(sys.elapsedMs)}`}
          </span>
        )}
      </div>

      <ul className="system-parts" aria-live="polite">
        {(Object.keys(PART_TITLES) as PartName[]).map((part) => {
          const view = describePart(states[part]);
          return (
            <Fragment key={part}>
              <li className={`system-part tone-${view.tone}`}>
                <span className="system-dot" aria-hidden="true" />
                <span className="system-part-name">
                  {PART_TITLES[part].title}
                  <small>{PART_TITLES[part].detail}</small>
                </span>
                <span className="system-part-state">{view.label}</span>
                {part !== "brain" && controls(part, states[part] === "ready",
                  states[part] === "starting" || states[part] === "stopping")}
              </li>
              {part === "brain" && sys.models && !sys.unreachable && (
                <>
                  {roleRow("Main model", sys.models.main)}
                  {sys.models.helper && roleRow("Helper model", sys.models.helper)}
                </>
              )}
            </Fragment>
          );
        })}
        {services && !sys.unreachable && (
          <>
            <DecisionRow services={services} memory={states.memory === "ready"}>
              {services.decision.state !== "not_installed" &&
                controls("decision", services.decision.state === "ready", services.decision.state === "loading")}
            </DecisionRow>
            {!sys.models?.main.builtin && !sys.models?.helper?.builtin &&
              (services.inUse || services.builtin !== "unloaded") && (
              <li className={"system-part tone-" + (services.builtin === "loaded" ? "ok" :
                services.builtin === "loading" ? "busy" : services.builtin === "failed" ? "bad" : "quiet")}>
                <span className="system-dot" aria-hidden="true" />
                <span className="system-part-name">Built-in<small>llama.cpp</small></span>
                <span className="system-part-state">{services.builtin === "loaded" ? "Running" :
                  services.builtin === "loading" ? "Loading..." : services.builtin === "failed" ? "Request failed" : "Off"}</span>
                {controls("builtin", services.builtin === "loaded", services.builtin === "loading")}
              </li>
            )}
          </>
        )}
        <li className="system-part tone-ok">
          <span className="system-dot" aria-hidden="true" />
          <span className="system-part-name">
            The web page<small>keeps running during a restart</small>
          </span>
          <span className="system-part-state">Running</span>
        </li>
      </ul>

      {failed && <p className="settings-error" role="alert">Request failed</p>}
      {sys.gaveUp && (
        <p className="settings-error">
          She has not come back after several minutes. Amadeus needs to be
          started again on the PC (the launcher window says why).
        </p>
      )}
      {sys.status?.restart?.state === "partial" && !sys.restarting && (
        <p className="settings-help">{sys.status.restart.message}</p>
      )}
      {sys.error && <p className="settings-error">{sys.error}</p>}

      <div className="system-restart">
        {!confirming ? (
          <button
            type="button"
            className="ghost-button"
            disabled={!canRestart || sys.requesting}
            onClick={() => setConfirming(true)}
          >
            Restart Amadeus
          </button>
        ) : (
          <div className="system-confirm" role="group" aria-label="Confirm restart">
            <p>
              Restart her now? Chat works again after about 15 seconds; her
              voice and memory follow within a few minutes. When she is back,
              this page reloads and she greets you.
            </p>
            <div className="system-confirm-buttons">
              <button
                type="button"
                className="primary-button"
                disabled={sys.requesting}
                onClick={() => {
                  setConfirming(false);
                  void sys.restart();
                }}
              >
                Restart now
              </button>
              <button type="button" className="ghost-button" onClick={() => setConfirming(false)}>
                Cancel
              </button>
            </div>
          </div>
        )}
        {!sys.status?.launcher && sys.status && (
          <p className="settings-help">
            Restart works only when Amadeus was started with its launcher (the
            Amadeus shortcut).
          </p>
        )}
      </div>
    </div>
  );
}

function DecisionRow({ services, memory, children }: {
  services: Services; memory: boolean; children: React.ReactNode;
}) {
  const model = services.decision;
  const running = model.state === "ready";
  const fallback = model.state === "failed" || (running && model.check === "fallback");
  const label = fallback ? "Using basic file recall" : running ? "Running" :
    model.state === "loading" ? "Loading..." : model.state === "not_installed" ? "Not installed" : "Off";
  const tone = fallback ? "warning" : running ? "ok" : model.state === "loading" ? "busy" : "quiet";
  return (
    <li className={"system-part tone-" + tone}>
      <span className="system-dot" aria-hidden="true" />
      <span className="system-part-name">
        Decision model
        <small>Liquid d1-2B {running && model.device && (model.device === "card" ? "· GPU" : "· CPU")}</small>
        {!memory && <small>Semantic search is off.</small>}
      </span>
      <span className="system-part-state">{label}</span>
      {children}
    </li>
  );
}

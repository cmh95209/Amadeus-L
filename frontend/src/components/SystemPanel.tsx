import { useState } from "react";
import type { SystemStatusHook } from "../useSystemStatus";
import type { UpdatesHook } from "../useUpdates";
import { UpdatePanel } from "./UpdatePanel";
import {
  PART_TITLES,
  describePart,
  formatElapsed,
  partStates,
  type PartName,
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
  const canRestart = !!sys.status?.launcher && !sys.restarting && !sys.unreachable;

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
            <li key={part} className={`system-part tone-${view.tone}`}>
              <span className="system-dot" aria-hidden="true" />
              <span className="system-part-name">
                {PART_TITLES[part].title}
                <small>{PART_TITLES[part].detail}</small>
              </span>
              <span className="system-part-state">{view.label}</span>
            </li>
          );
        })}
        <li className="system-part tone-ok">
          <span className="system-dot" aria-hidden="true" />
          <span className="system-part-name">
            The web page<small>keeps running during a restart</small>
          </span>
          <span className="system-part-state">Running</span>
        </li>
      </ul>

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

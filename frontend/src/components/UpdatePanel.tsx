import { locale, t } from "../i18n";
import type { UpdatesHook } from "../useUpdates";
import { ReleaseMarkdown } from "./ReleaseMarkdown";

export function UpdateDot({ unseen }: { unseen?: boolean }) {
  return unseen ? <span className="unsaved-dot update-dot" role="img" aria-label="Update available" /> : null;
}

export function UpdatePanel({ updates }: { updates: UpdatesHook }) {
  const { status, busy, updating, error } = updates;
  if (!status?.version) return null;
  const { release } = status;
  const lastChecked = status.checked_at && new Date(status.checked_at).toLocaleString(locale());

  function confirmUpdate() {
    if (window.confirm(t("The updater checks the space it needs first.") + "\n\n" +
      t("The update runs in the launcher window. This page reconnects when Amadeus is ready."))) {
      void updates.start();
    }
  }

  return (
    <div className="settings-section system-update">
      <h4 className="settings-section-title">Updates</h4>
      {release && (
        <>
          {release.banner ? (
            <img className="release-banner" src={release.banner} alt="Release banner" referrerPolicy="no-referrer" />
          ) : <p className="settings-help">Update available</p>}
          <h5 translate="no">{release.title || release.tag}</h5>
          {release.body && (
            <>
              <h5>What's new</h5>
              <ReleaseMarkdown markdown={release.body} />
            </>
          )}
          <a href={release.url} target="_blank" rel="noopener noreferrer">Change log</a>
        </>
      )}
      <p>{`Version ${status.version}`}</p>
      <p className="settings-help">{lastChecked ? `Last checked ${lastChecked}` : "Never checked"}</p>
      {!release && lastChecked && !status.check_error && <p>You have the latest version</p>}
      {(error || status.check_error) && (
        <p role="alert" className="settings-error">{error || "Could not check for updates."}</p>
      )}
      <div className="settings-toggle-row">
        <button type="button" className="ghost-button" disabled={busy || updating} onClick={updates.check}>
          Check for updates
        </button>
        <button type="button" role="switch" aria-checked={status.check_at_start}
          className={`settings-toggle${status.check_at_start ? " on" : ""}`}
          disabled={busy || updating} onClick={() => void updates.setAtStart(!status.check_at_start)}>
          <span className="settings-toggle-knob" aria-hidden="true" />
          Check at start
        </button>
      </div>
      {release && (
        <button type="button" className="primary-button"
          disabled={!status.can_update || busy || updating} onClick={confirmUpdate}>
          Update now
        </button>
      )}
    </div>
  );
}

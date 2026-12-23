import { useEffect, useState } from "react";
import { decisionDownload, getDecisionModel, type DecisionModelStatus, type DownloadInfo } from "./api";

// ---- TUNABLES ----------------------------------------------------------
const POLL_MS = 1500;

export function DecisionDownload({ onInstalled }: {
  onInstalled: (status: DecisionModelStatus) => void;
}) {
  const [info, setInfo] = useState<DownloadInfo | null>(null);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let closed = false;
    let timer: number | undefined;
    async function check(start: boolean) {
      try {
        const result = await decisionDownload(start);
        if (closed) return;
        setInfo(result);
        if (result.state === "done") {
          const status = await getDecisionModel();
          if (!closed && status.installed) onInstalled(status);
        } else if (result.state === "downloading") {
          timer = window.setTimeout(() => void check(false), POLL_MS);
        }
      } catch {
        if (!closed) {
          setInfo(previous => previous?.supported || attempt
            ? { supported: true, state: "failed", percent: 0 } : null);
        }
      }
    }
    void check(attempt > 0);
    return () => { closed = true; window.clearTimeout(timer); };
  }, [attempt, onInstalled]);

  if (!info?.supported) return null;
  return (
    <div className="settings-field">
      <span>File recall check</span>
      <span className="settings-help">Decides which earlier photo or file your message is really about, so unrelated ones aren't brought up.</span>
      <a className="settings-help" href="https://huggingface.co/LiquidAI/d1-2B-GGUF/blob/4a181094d1b6addfaa3a0956f78e7ab2aa406a0c/LICENSE"
        target="_blank" rel="noopener noreferrer">LiquidAI d1-2B · LFM 1.0 ↗</a>
      {info.state === "downloading" ? (
        <span role="status"><progress max={100} value={info.percent} /> {info.percent}%</span>
      ) : (
        <button type="button" className="ghost-button" onClick={() => {
          setInfo({ ...info, state: "downloading", percent: 0 });
          setAttempt(n => n + 1);
        }}>
          <span>{info.state === "failed" ? "Retry" : "Download"}</span> · ~1.9 GB
        </button>
      )}
      {info.state === "failed" && <span className="settings-help" role="alert">Download failed. Check your connection and free disk space.</span>}
    </div>
  );
}

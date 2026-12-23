import { useId, useState } from "react";
import type { InnerThought } from "../innerThought";

// Her passing thought under her message (Settings -> Show her thoughts):
// folded, so the chat stays calm (MH 2026-12-23). A shared one opens to the
// thought and why she lets you read it. One she kept to herself has a lock and
// opens to a way to ask, with no word of a reason until she has said yes.
// Whatever she answers stays here and is not part of the chat.
export function InnerThoughtNote({ thought, asking, showJapanese = false, defaultOpen = false, onAsk }: {
  thought: InnerThought;
  asking: boolean;
  /** The "show Japanese" setting: her own words under the translation. */
  showJapanese?: boolean;
  /** Start opened (tests / previews). */
  defaultOpen?: boolean;
  onAsk?: () => void;
}) {
  const [open, setOpen] = useState(defaultOpen);
  const panelId = useId();
  // Her words are already in the user's language: the page never translates them.
  const said = (className: string, text: string, ja: string | null) => (
    <p className={className} translate="no">
      {text}
      {showJapanese && ja && ja !== text && <span className="inner-thought-japanese" lang="ja">{ja}</span>}
    </p>
  );
  const answer = thought.answer && said("inner-thought-answer", thought.answer, thought.answerJa);
  return (
    <div className={`inner-thought${open ? " open" : ""}${thought.locked ? " locked" : ""}`}>
      <button type="button" className="inner-thought-chip" aria-expanded={open}
        aria-controls={open ? panelId : undefined}
        title={thought.locked ? "She kept this one to herself" : undefined}
        onClick={() => setOpen((v) => !v)}>
        {thought.locked && (
          <svg className="inner-thought-lock" viewBox="0 0 16 16" width="12" height="12" aria-hidden="true">
            <path d="M4.5 7V5a3.5 3.5 0 0 1 7 0v2" fill="none" stroke="currentColor" strokeWidth="1.5" />
            <rect x="3" y="7" width="10" height="7" rx="1.5" fill="currentColor" />
          </svg>
        )}
        <span>Her thought</span>
        <span className="inner-thought-chevron" aria-hidden="true">{open ? "▴" : "▾"}</span>
      </button>
      {open && (
        <div className="inner-thought-panel" id={panelId} role="note" aria-live="polite" aria-label="Her thoughts">
          {!thought.locked ? (
            <>
              {said("inner-thought-text", thought.text ?? "", thought.ja)}
              {thought.reason && (
                <div className="inner-thought-reason">
                  <span className="inner-thought-label">
                    {thought.opened ? "Why she kept it to herself" : "Why she let you read it"}
                  </span>
                  {said("inner-thought-why", thought.reason, thought.reasonJa)}
                </div>
              )}
              {thought.opened && answer}
            </>
          ) : (
            <>
              <div className="inner-thought-row">
                <span>She kept this one to herself</span>
                {asking ? <span role="status">She is thinking about it...</span>
                  : thought.canAsk && onAsk && (
                    <button type="button" className="inner-thought-ask" onClick={onAsk}>
                      {thought.refused ? "Ask again" : "Ask to see it"}
                    </button>
                  )}
              </div>
              {!asking && thought.refused && (answer || <p className="inner-thought-answer">She would rather not show it</p>)}
            </>
          )}
        </div>
      )}
    </div>
  );
}

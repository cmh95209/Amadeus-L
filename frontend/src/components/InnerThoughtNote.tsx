import type { InnerThought } from "../innerThought";

// Her passing thought under her reply (Settings -> Show her thoughts). One
// she shares is simply there; one she kept to herself shows a lock and a way
// to ask. Whatever she answers stays here and is not part of the chat.
export function InnerThoughtNote({ thought, asking, showJapanese = false, onAsk }: {
  thought: InnerThought;
  asking: boolean;
  /** The "show Japanese" setting: her own words under the translation. */
  showJapanese?: boolean;
  onAsk?: () => void;
}) {
  // Her words are already in the user's language: the page never translates them.
  const answer = thought.answer && (
    <p className="inner-thought-answer" translate="no">
      {thought.answer}
      {showJapanese && thought.answerJa && thought.answerJa !== thought.answer && (
        <span className="inner-thought-japanese" lang="ja">{thought.answerJa}</span>
      )}
    </p>
  );
  if (!thought.locked) {
    return (
      <div className="inner-thought" role="note" aria-live="polite" aria-label="Her thoughts">
        <p className="inner-thought-text" translate="no">
          {thought.text}
          {showJapanese && thought.ja && thought.ja !== thought.text && (
            <span className="inner-thought-japanese" lang="ja">{thought.ja}</span>
          )}
        </p>
        {thought.opened && answer}
      </div>
    );
  }
  return (
    <div className="inner-thought locked" role="note" aria-live="polite" aria-label="Her thoughts">
      <div className="inner-thought-row">
        <svg className="inner-thought-lock" viewBox="0 0 16 16" width="12" height="12" aria-hidden="true">
          <path d="M4.5 7V5a3.5 3.5 0 0 1 7 0v2" fill="none" stroke="currentColor" strokeWidth="1.5" />
          <rect x="3" y="7" width="10" height="7" rx="1.5" fill="currentColor" />
        </svg>
        <span>She kept this one to herself</span>
        {asking ? <span role="status">She is thinking about it...</span>
          : thought.canAsk && onAsk && (
            <button type="button" className="inner-thought-ask" onClick={onAsk}>
              {thought.refused ? "Ask again" : "Ask to see it"}
            </button>
          )}
      </div>
      {!asking && thought.refused && (answer || <p className="inner-thought-answer">She would rather not show it</p>)}
    </div>
  );
}

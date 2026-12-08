import { useEffect, useRef } from "react";

import type { SearchHit, SearchMode, SearchScope } from "../chatSearch";
import { meaningNoticeText } from "../chatSearch";
import { splitHighlightRuns } from "../searchHighlight";

function SnippetText({ text, query }: { text: string; query: string }) {
  const runs = splitHighlightRuns(text, query);
  return (
    <span translate="no">
      {runs.map((run, idx) =>
        run.hit ? <mark key={idx} className="search-hit">{run.text}</mark> : <span key={idx}>{run.text}</span>,
      )}
    </span>
  );
}

export function ChatSearchBar({
  query,
  onQueryChange,
  scope,
  onScopeChange,
  mode,
  onModeChange,
  results,
  total,
  truncated,
  activeIndex,
  searching,
  error,
  meaningStatus,
  onPrev,
  onNext,
  onSelectHit,
  onClose,
}: {
  query: string;
  onQueryChange: (value: string) => void;
  scope: SearchScope;
  onScopeChange: (scope: SearchScope) => void;
  mode: SearchMode;
  onModeChange: (mode: SearchMode) => void;
  results: SearchHit[];
  total: number;
  truncated: boolean;
  activeIndex: number;
  searching: boolean;
  error: string;
  meaningStatus: string | null;
  onPrev: () => void;
  onNext: () => void;
  onSelectHit: (hit: SearchHit, index: number) => void;
  onClose: () => void;
}) {
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    inputRef.current?.focus();
    inputRef.current?.select();
  }, []);

  const hasQuery = query.trim().length > 0;
  const notice = mode === "meaning" ? meaningNoticeText(meaningStatus) : "";
  const showDropdown = hasQuery && !searching && (scope === "all" || mode === "meaning") && results.length > 0;
  const chronological = scope === "chat" && mode === "keyword";
  const prevTitle = mode === "meaning" ? "Previous result (Shift+Enter)"
    : chronological ? "Older match (Enter)" : "Newer match (Shift+Enter)";
  const nextTitle = mode === "meaning" ? "Next result (Enter)"
    : chronological ? "Newer match (Shift+Enter)" : "Older match (Enter)";

  let counterText = "";
  if (hasQuery) {
    if (searching) counterText = "Searching…";
    else if (results.length === 0) counterText = "No matches";
    else {
      const shownIdx = activeIndex >= 0 ? activeIndex + 1 : 0;
      counterText = truncated ? `${shownIdx} / ${results.length}+` : `${shownIdx} / ${results.length}`;
    }
  }

  return (
    <div className="chat-search-wrap" role="search" aria-label="Search conversations">
      <div className="chat-search-bar">
        <div className="chat-search-input-row">
          <span className="chat-search-icon" aria-hidden="true">🔍</span>
          <input
            ref={inputRef}
            type="search"
            className="chat-search-input"
            value={query}
            placeholder={scope === "all" ? "Search all chats…" : "Search in this chat…"}
            aria-label="Search messages"
            onChange={(event) => onQueryChange(event.target.value)}
            onKeyDown={(event) => {
              if (event.nativeEvent.isComposing) return;
              if (event.key === "Escape") {
                event.preventDefault();
                onClose();
              } else if (event.key === "Enter") {
                event.preventDefault();
                if (results.length === 0 || searching) return;
                // In single-chat keyword mode (ordered oldest -> newest, starting at newest),
                // Enter steps backward to older matches like Telegram/WhatsApp.
                if (chronological) {
                  if (event.shiftKey) onNext();
                  else onPrev();
                } else {
                  if (event.shiftKey) onPrev();
                  else onNext();
                }
              }
            }}
          />
          {query && (
            <button
              type="button"
              className="chat-search-clear"
              aria-label="Clear search"
              onClick={() => {
                onQueryChange("");
                inputRef.current?.focus();
              }}
            >
              ×
            </button>
          )}
          {counterText && (
            <span className="chat-search-count" role="status" aria-live="polite"
              title={truncated ? `Showing ${results.length} of ${total} matches` : undefined}>
              {counterText}
            </span>
          )}
          <div className="chat-search-arrows">
            <button
              type="button"
              className="ghost-button chat-search-arrow"
              disabled={results.length === 0 || searching}
              aria-label={prevTitle}
              title={prevTitle}
              onClick={onPrev}
            >
              ▲
            </button>
            <button
              type="button"
              className="ghost-button chat-search-arrow"
              disabled={results.length === 0 || searching}
              aria-label={nextTitle}
              title={nextTitle}
              onClick={onNext}
            >
              ▼
            </button>
          </div>
          <button
            type="button"
            className="close-button chat-search-close"
            aria-label="Close search"
            onClick={onClose}
          >
            ✕
          </button>
        </div>

        <div className="chat-search-controls">
          <div className="chat-search-pills" role="group" aria-label="Search scope">
            <button
              type="button"
              className={`search-pill${scope === "chat" ? " active" : ""}`}
              aria-pressed={scope === "chat"}
              onClick={() => onScopeChange("chat")}
            >
              This chat
            </button>
            <button
              type="button"
              className={`search-pill${scope === "all" ? " active" : ""}`}
              aria-pressed={scope === "all"}
              onClick={() => onScopeChange("all")}
            >
              All chats
            </button>
          </div>

          <div className="chat-search-pills" role="group" aria-label="Search mode">
            <button
              type="button"
              className={`search-pill${mode === "keyword" ? " active" : ""}`}
              aria-pressed={mode === "keyword"}
              onClick={() => onModeChange("keyword")}
            >
              Keyword
            </button>
            <button
              type="button"
              className={`search-pill${mode === "meaning" ? " active" : ""}`}
              aria-pressed={mode === "meaning"}
              title="Find related messages by meaning using the local memory service"
              onClick={() => onModeChange("meaning")}
            >
              By meaning
            </button>
          </div>
        </div>
      </div>

      {error && <p className="chat-search-notice error" role="alert">{error}</p>}
      {!error && notice && <p className="chat-search-notice" role="status">{notice}</p>}

      {showDropdown && (
        <div className="chat-search-results" role="listbox" aria-label="Search results">
          {results.map((hit, index) => (
            <button
              key={`${hit.conversation_id}-${hit.id}`}
              type="button"
              role="option"
              aria-selected={index === activeIndex}
              className={`chat-search-hit-row${index === activeIndex ? " active" : ""}`}
              onClick={() => onSelectHit(hit, index)}
            >
              <div className="chat-search-hit-meta">
                <span className="chat-search-hit-role">
                  {hit.role === "user" ? "YOU" : "AMADEUS"}
                </span>
                {scope === "all" && hit.conversation_title && (
                  <span className="chat-search-hit-chat" translate="no">
                    {hit.conversation_title}
                  </span>
                )}
                {hit.match_kind === "meaning" && (
                  <span className="chat-search-hit-tag">Related</span>
                )}
                {hit.matched_fields.includes("japanese") && !hit.matched_fields.includes("content") && (
                  <span className="chat-search-hit-tag">JP</span>
                )}
                {hit.matched_attachment && (
                  <span className="chat-search-hit-tag" translate="no">{hit.matched_attachment}</span>
                )}
                {hit.created_at && <time>{hit.created_at}</time>}
              </div>
              <p className="chat-search-hit-snippet">
                {hit.match_kind === "meaning"
                  ? <span translate="no">{hit.snippet}</span>
                  : <SnippetText text={hit.snippet} query={query} />}
              </p>
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

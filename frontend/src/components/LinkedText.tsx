import { isKnownLink, splitMessageText } from "../linkText";
import { EmojiText } from "../picker/EmojiText";
import { splitHighlightRuns } from "../searchHighlight";

function HighlightedEmojiText({ text, highlight, activeHighlight }: {
  text: string;
  highlight?: string;
  activeHighlight?: boolean;
}) {
  if (!highlight?.trim()) return <EmojiText text={text} />;
  const runs = splitHighlightRuns(text, highlight);
  return (
    <>
      {runs.map((run, idx) =>
        run.hit ? (
          <mark key={idx} className={activeHighlight ? "search-hit active" : "search-hit"}>
            <EmojiText text={run.text} />
          </mark>
        ) : (
          <EmojiText key={idx} text={run.text} />
        ),
      )}
    </>
  );
}

// A chat message's text with its web links clickable (opened in a new tab).
// `known` (her messages only): the addresses this reply's searches really
// returned - any other link of hers gets a small "unchecked" mark, since it
// came from her memory and may be wrong or out of date.

export function LinkedText({ text, known, highlight, activeHighlight }: {
  text: string;
  known?: Set<string>;
  highlight?: string;
  activeHighlight?: boolean;
}) {
  const parts = splitMessageText(text);
  // translate="no": chat text is never swapped by the page translator (i18n.ts).
  if (!parts.some((p) => p.href || p.italic)) {
    return (
      <span translate="no">
        <HighlightedEmojiText text={text} highlight={highlight} activeHighlight={activeHighlight} />
      </span>
    );
  }
  return (
    <>
      {parts.map((part, i) =>
        part.href ? (
          <span key={i} className="chat-link-wrap">
            <a className="chat-link" href={part.href} target="_blank" rel="noopener noreferrer"
              title={part.href} translate="no">
              <HighlightedEmojiText text={part.text} highlight={highlight} activeHighlight={activeHighlight} />
            </a>
            {known && !isKnownLink(part.href, known) && (
              <span className="chat-link-unchecked"
                title="She didn't find this link in a search for this reply - it comes from her memory and may be wrong or out of date">
                unchecked
              </span>
            )}
          </span>
        ) : part.italic ? (
          <em key={i} translate="no">
            <HighlightedEmojiText text={part.text} highlight={highlight} activeHighlight={activeHighlight} />
          </em>
        ) : (
          <span key={i} translate="no">
            <HighlightedEmojiText text={part.text} highlight={highlight} activeHighlight={activeHighlight} />
          </span>
        ),
      )}
    </>
  );
}

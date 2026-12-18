import { useId, useState } from "react";
import { NO_THINKING_LABEL, thoughtItOverLabel, thoughtLines, translationThoughtLabel, type Thoughts } from "../thoughts";

// Her thinking under her reply (backend thoughts.py), shown only while
// Settings -> Show her thinking is on. With text: a folded chip like the
// sources bar - "Her thoughts" for the model's full thinking, "Reasoning
// summary" for a summary the provider wrote (MH 2026-12-17: a summary is not
// her own voice, so it is labelled plainly); without text (the server only
// reported that she thought): a quiet "She thought it over · N s" line; when
// she ran with Reasoning on and no thinking was reported: a quiet
// "replied instantly (no thinking reported)" line (MH 2026-12-18).
export function ThoughtsBar({ thoughts, part = "thoughts", defaultOpen = false }: {
  thoughts: Thoughts;
  /** "translation" = how the translation of her line was thought out. */
  part?: "thoughts" | "translation";
  /** Start with the panel open (tests / previews). */
  defaultOpen?: boolean;
}) {
  const [open, setOpen] = useState(defaultOpen);
  const panelId = useId();
  if (!thoughts.text) {
    if (!thoughts.tokens) {
      return thoughts.none && part === "thoughts" ? <p className="thoughts-quiet">{NO_THINKING_LABEL}</p> : null;
    }
    return <p className="thoughts-quiet">{part === "translation"
      ? translationThoughtLabel(thoughts.seconds) : thoughtItOverLabel(thoughts.seconds)}</p>;
  }
  const summary = thoughts.kind === "summary";
  const translation = part === "translation";
  const chipLabel = translation ? "Translation reasoning" : summary ? "Reasoning summary" : "Her thoughts";
  const hideLabel = translation ? "Hide the translation reasoning"
    : summary ? "Hide the reasoning summary" : "Hide her thoughts";
  const showLabel = translation ? "Show the translation reasoning"
    : summary ? "Show the reasoning summary" : "Show what she was thinking";
  return (
    <div className={`thoughts${open ? " open" : ""}${summary ? " summary" : ""}${translation ? " translation" : ""}`}>
      <button
        type="button"
        className="thoughts-chip"
        aria-expanded={open}
        aria-controls={open ? panelId : undefined}
        title={open ? hideLabel : showLabel}
        onClick={() => setOpen((v) => !v)}
      >
        <span className="thoughts-chip-label">{chipLabel}</span>
        <span className="thoughts-chevron" aria-hidden="true">{open ? "▴" : "▾"}</span>
      </button>
      {open && (
        // Her own words as the model wrote them: never translated by the page.
        <div className="thoughts-panel" id={panelId} translate="no">
          {thoughtLines(thoughts.text).map((line, i) => line.heading
            ? <p key={i} className="thoughts-heading">{line.text}</p>
            : <p key={i} className="thoughts-line">{line.text || " "}</p>)}
        </div>
      )}
    </div>
  );
}

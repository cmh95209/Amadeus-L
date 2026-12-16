import { useId, useState } from "react";
import { thoughtItOverLabel, thoughtLines, type Thoughts } from "../thoughts";

// "Her thoughts" under her reply (backend thoughts.py), shown only while
// Settings -> Show her thinking is on. With text: a folded chip like the
// sources bar; without text (the server only reported that she thought): a
// quiet "She thought it over · N s" line.
export function ThoughtsBar({ thoughts, defaultOpen = false }: {
  thoughts: Thoughts;
  /** Start with the panel open (tests / previews). */
  defaultOpen?: boolean;
}) {
  const [open, setOpen] = useState(defaultOpen);
  const panelId = useId();
  if (!thoughts.text) {
    if (!thoughts.tokens) return null;
    return <p className="thoughts-quiet">{thoughtItOverLabel(thoughts.seconds)}</p>;
  }
  return (
    <div className={`thoughts${open ? " open" : ""}`}>
      <button
        type="button"
        className="thoughts-chip"
        aria-expanded={open}
        aria-controls={panelId}
        title={open ? "Hide her thoughts" : "Show what she was thinking"}
        onClick={() => setOpen((v) => !v)}
      >
        <span className="thoughts-chip-label">Her thoughts</span>
        {thoughts.kind === "summary" && <span className="thoughts-kind">summary</span>}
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

import type { ReactNode } from "react";
import { LinkedText } from "./LinkedText";

const INLINE = /(`[^`\n]+`|\*\*[^*\n]+\*\*|\*[^*\n]+\*)/g;
const FENCE = /^```(\w*)\s*$/;
const HEADING = /^(#{1,6})\s+(.+)$/;
const LIST = /^\s*(?:([-+*])|(\d+)\.)\s+(.+)$/;
const QUOTE = /^>\s?(.*)$/;
const DESTINATION = String.raw`(?:\((?:\\.|[^()\\\r\n]|\((?:\\.|[^()\\\r\n])*\))*\)|\[[^\]\r\n]*\])`;
const IMAGE = String.raw`!\[(?:\\.|[^\]\\\r\n])*\]${DESTINATION}?`;
const IMAGE_MARKUP = new RegExp(String.raw`\[${IMAGE}\]${DESTINATION}?|${IMAGE}`, "g");
const HTML_MARKUP = /<!--[\s\S]*?(?:-->|$)|<\/?[a-z][\w:-]*(?=[\s>]|\/>)(?:"[^"]*"|'[^']*'|[^'">])*>/gi;

function Inline({ text }: { text: string }): ReactNode {
  return text.split(INLINE).map((part, index) => {
    if (!part) return null;
    if (index % 2 === 0) return <LinkedText key={index} text={part.replaceAll("`", "")} />;
    if (part.startsWith("`")) {
      return <code key={index}>{part.slice(1, -1)}</code>;
    }
    if (part.startsWith("**")) {
      return <strong key={index}><Inline text={part.slice(2, -2)} /></strong>;
    }
    return <em key={index}><Inline text={part.slice(1, -1)} /></em>;
  });
}

type Block = {
  kind: "code" | "heading" | "ordered" | "unordered" | "quote" | "paragraph";
  lines: string[];
  start?: number;
};

function blocks(markdown: string): Block[] {
  const result: Block[] = [];
  let current: Block | undefined;
  let fenced = false;
  for (const line of markdown.split(/\r?\n/)) {
    if (FENCE.test(line)) {
      fenced = !fenced;
      current = fenced ? { kind: "code", lines: [] } : undefined;
      if (current) result.push(current);
    } else if (fenced) {
      current?.lines.push(line);
    } else if (!line.trim()) {
      current = undefined;
    } else {
      const heading = HEADING.exec(line);
      const list = LIST.exec(line);
      const quote = QUOTE.exec(line);
      const kind = heading ? "heading" : list ? (list[2] ? "ordered" : "unordered")
        : quote ? "quote" : "paragraph";
      if (!current || current.kind !== kind || kind === "heading") {
        current = { kind, lines: [], start: list?.[2] ? Number(list[2]) : undefined };
        result.push(current);
      }
      current.lines.push(heading?.[2] ?? list?.[3] ?? quote?.[1] ?? line);
    }
  }
  return result;
}

/** The release intro as React elements, with the same safe links as chat. */
export function ReleaseMarkdown({ markdown }: { markdown: string }) {
  const textOnly = markdown.replace(HTML_MARKUP, "").replace(IMAGE_MARKUP, "");
  return (
    <div className="release-markdown" translate="no">
      {blocks(textOnly).map(({ kind, lines, start }, index) => {
        const text = lines.join("\n");
        if (kind === "code") return <pre key={index}><code>{text}</code></pre>;
        if (kind === "heading") return <h6 key={index}><Inline text={text} /></h6>;
        if (kind === "quote") return <blockquote key={index}><Inline text={text} /></blockquote>;
        if (kind === "ordered" || kind === "unordered") {
          const items = lines.map((line, i) => <li key={i}><Inline text={line} /></li>);
          return kind === "ordered" ? <ol key={index} start={start}>{items}</ol> : <ul key={index}>{items}</ul>;
        }
        return <p key={index}><Inline text={text} /></p>;
      })}
    </div>
  );
}

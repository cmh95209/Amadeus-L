import { useEffect } from "react";
import type { RefObject } from "react";

import { absoluteUrl } from "../attachments";
import type { PictureInfo } from "../attachments";
import { formatBytes } from "../gallery";
import { trapModalTab } from "../modalFocus";

export type ViewerNavProps = {
  onPrev?: () => void;
  onNext?: () => void;
  positionLabel?: string;
  onShowInChat?: () => void;
  jumpNotice?: string;
  showOriginalDeleted?: boolean;
  onDeleteDetached?: () => void;
  deleting?: boolean;
};

/** Keyboard handler for full-screen viewers: Esc closes ONLY the viewer (capture phase),
 *  Left/Right flip through Gallery neighbors when available. */
export function useViewerKeys(modalRef: RefObject<HTMLDivElement | null>, onClose: () => void,
  onPrev?: () => void, onNext?: () => void) {
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (modalRef.current) trapModalTab(event, modalRef.current);
      if (event.key === "Escape") {
        event.preventDefault();
        event.stopPropagation();
        onClose();
        return;
      }
      const tag = (event.target as HTMLElement | null)?.tagName;
      if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || tag === "VIDEO") return;
      if (event.key === "ArrowLeft" && onPrev) {
        event.preventDefault();
        onPrev();
      } else if (event.key === "ArrowRight" && onNext) {
        event.preventDefault();
        onNext();
      }
    };
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  }, [modalRef, onClose, onPrev, onNext]);
}

export function ViewerNavArrows({ onPrev, onNext }: { onPrev?: () => void; onNext?: () => void }) {
  return (
    <>
      {onPrev && (
        <button
          type="button"
          className="viewer-nav-button viewer-nav-prev"
          aria-label="Previous file"
          title="Previous (Left arrow)"
          onClick={onPrev}
        >
          ‹
        </button>
      )}
      {onNext && (
        <button
          type="button"
          className="viewer-nav-button viewer-nav-next"
          aria-label="Next file"
          title="Next (Right arrow)"
          onClick={onNext}
        >
          ›
        </button>
      )}
    </>
  );
}

export function ViewerActionBar({
  item,
  positionLabel,
  onShowInChat,
  jumpNotice,
  showOriginalDeleted,
  onDeleteDetached,
  deleting,
}: { item: PictureInfo } & Pick<
  ViewerNavProps,
  "positionLabel" | "onShowInChat" | "jumpNotice" | "showOriginalDeleted" | "onDeleteDetached" | "deleting"
>) {
  const downloadHref = absoluteUrl(item.original_url || item.url);
  const sizeText = formatBytes(item.bytes);
  const metaBits = [
    item.conversation_title,
    item.created_at,
    sizeText,
    positionLabel,
  ].filter(Boolean);

  return (
    <div className="viewer-action-bar">
      <div className="viewer-meta-chips">
        {item.amadeus_label && (
          <span className="amadeus-file-badge" title="How Amadeus labels this file in chat">
            {item.amadeus_label}
          </span>
        )}
        {metaBits.length > 0 && (
          <span className="viewer-meta-text" translate="no">
            {metaBits.join(" · ")}
          </span>
        )}
      </div>

      <div className="viewer-action-buttons">
        {onShowInChat && (
          <button
            type="button"
            className="ghost-button viewer-action-btn"
            onClick={onShowInChat}
          >
            ↗ Show in chat
          </button>
        )}
        {!onShowInChat && showOriginalDeleted && (
          <span className="viewer-deleted-note" aria-disabled="true">
            Original message deleted
          </span>
        )}
        {downloadHref && (
          <a
            className="ghost-button viewer-action-btn"
            href={downloadHref}
            download={item.name || undefined}
            target="_blank"
            rel="noreferrer"
          >
            ↓ Download
          </a>
        )}
        {item.detached && onDeleteDetached && (
          <button
            type="button"
            className="ghost-button danger viewer-action-btn"
            disabled={deleting}
            onClick={onDeleteDetached}
          >
            {deleting ? "Deleting..." : "🗑️ Delete file"}
          </button>
        )}
      </div>
      {jumpNotice && <p className="settings-error viewer-jump-notice" role="status">{jumpNotice}</p>}
    </div>
  );
}

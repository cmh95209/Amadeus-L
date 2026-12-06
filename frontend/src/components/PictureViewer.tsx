import { useEffect, useRef } from "react";

import { absoluteUrl } from "../attachments";
import type { PictureInfo } from "../attachments";
import { ViewerActionBar, ViewerNavArrows, useViewerKeys } from "./ViewerActions";
import type { ViewerNavProps } from "./ViewerActions";

/** One picture full size (the kept original). Esc or a click outside closes it. */
export function PictureViewer({
  picture,
  onClose,
  onPrev,
  onNext,
  positionLabel,
  onShowInChat,
  showOriginalDeleted,
  onDeleteDetached,
  deleting,
}: { picture: PictureInfo; onClose: () => void } & ViewerNavProps) {
  const closeButton = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    closeButton.current?.focus();
  }, [picture.id]);
  useViewerKeys(onClose, onPrev, onNext);

  const src = absoluteUrl(picture.original_url || picture.url || picture.thumb_url);
  const label = picture.amadeus_label || (picture.number != null ? `Picture ${picture.number}` : "");
  const title = [label, picture.caption || picture.name].filter(Boolean).join(" - ");
  return (
    <div className="picture-viewer" role="dialog" aria-modal="true" aria-label={title || "Picture"}
      onMouseDown={(event) => { if (event.target === event.currentTarget) onClose(); }}>
      <ViewerNavArrows onPrev={onPrev} onNext={onNext} />
      <figure>
        <img src={src} alt={picture.caption || picture.name} />
        {(title || onShowInChat || showOriginalDeleted || picture.amadeus_label) && (
          <figcaption>
            {title && <span className="viewer-caption-text" translate="no">{title}</span>}
            <ViewerActionBar
              item={picture}
              positionLabel={positionLabel}
              onShowInChat={onShowInChat}
              showOriginalDeleted={showOriginalDeleted}
              onDeleteDetached={onDeleteDetached}
              deleting={deleting}
            />
          </figcaption>
        )}
      </figure>
      <button ref={closeButton} type="button" className="close-button picture-viewer-close"
        aria-label="Close" onClick={onClose}>✕</button>
    </div>
  );
}

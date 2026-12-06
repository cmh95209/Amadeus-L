import { useEffect, useRef, useState } from "react";
import { trapModalTab } from "../modalFocus";

export type DeleteAttachmentKind = "picture" | "video" | "document" | "mixed";

const ATTACHMENT_NOTE = {
  picture: "This message has 1 attached picture.",
  video: "This message has 1 attached video.",
  document: "This message has 1 attached document.",
};

const REPLY_OPTION: Record<DeleteAttachmentKind, string> = {
  picture: "Also delete her reply about this picture",
  video: "Also delete her reply about this video",
  document: "Also delete her reply about this document",
  mixed: "Also delete her reply about these files",
};

export type DeleteAttachmentChoice = {
  deleteAttachments: boolean;
  deleteHerReply: boolean;
};

/** Small in-app dialog when deleting a message that has attachments (Option 1A). */
export function DeleteMessageDialog({
  attachmentCount,
  kind,
  hasHerReply,
  busy,
  onConfirm,
  onCancel,
}: {
  attachmentCount: number;
  kind: DeleteAttachmentKind;
  hasHerReply: boolean;
  busy?: boolean;
  onConfirm: (choice: DeleteAttachmentChoice) => void;
  onCancel: () => void;
}) {
  const [deleteAttachments, setDeleteAttachments] = useState(true);
  const [deleteHerReply, setDeleteHerReply] = useState(false);
  const cancelRef = useRef<HTMLButtonElement>(null);
  const modalRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    cancelRef.current?.focus();
  }, []);

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (modalRef.current) trapModalTab(event, modalRef.current);
      if (event.key === "Escape" && !busy) {
        event.preventDefault();
        event.stopPropagation();
        onCancel();
      }
    };
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  }, [busy, onCancel]);

  const plural = attachmentCount > 1;
  return (
    <div
      className="modal-backdrop delete-dialog-backdrop"
      onMouseDown={() => { if (!busy) onCancel(); }}
    >
      <div
        ref={modalRef}
        className="modal delete-dialog"
        role="dialog"
        aria-modal="true"
        aria-labelledby="delete-message-title"
        tabIndex={-1}
        onMouseDown={(event) => event.stopPropagation()}
      >
        <div className="modal-heading">
          <h3 id="delete-message-title">Remove this message?</h3>
          <button
            type="button"
            className="close-button"
            aria-label="Close"
            disabled={busy}
            onClick={onCancel}
          >
            ×
          </button>
        </div>

        <p className="delete-dialog-note">
          {plural || kind === "mixed"
            ? `This message has ${attachmentCount} attached files.`
            : ATTACHMENT_NOTE[kind]}
        </p>

        <label className="delete-dialog-check">
          <input
            type="checkbox"
            checked={deleteAttachments}
            disabled={busy}
            onChange={(event) => setDeleteAttachments(event.target.checked)}
          />
          <span>
            {plural ? "Also delete its attached files from Gallery" : "Also delete the attached file from Gallery"}
            <small className="delete-dialog-hint">
              {plural
                ? "Uncheck to keep them in Gallery (marked as original message deleted)."
                : "Uncheck to keep it in Gallery (marked as original message deleted)."}
            </small>
          </span>
        </label>

        {hasHerReply && (
          <label className="delete-dialog-check">
            <input
              type="checkbox"
              checked={deleteHerReply}
              disabled={busy}
              onChange={(event) => setDeleteHerReply(event.target.checked)}
            />
            <span>{REPLY_OPTION[kind]}</span>
          </label>
        )}

        <div className="modal-actions delete-dialog-actions">
          <button
            ref={cancelRef}
            type="button"
            className="ghost-button"
            disabled={busy}
            onClick={onCancel}
          >
            Cancel
          </button>
          <button
            type="button"
            className="ghost-button danger"
            disabled={busy}
            onClick={() => onConfirm({ deleteAttachments, deleteHerReply })}
          >
            {busy ? "Removing..." : "Remove"}
          </button>
        </div>
      </div>
    </div>
  );
}

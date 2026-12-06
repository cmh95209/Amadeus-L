import { useEffect, useRef, useState } from "react";

export type DeleteAttachmentChoice = {
  deleteAttachments: boolean;
  deleteHerReply: boolean;
};

/** Small in-app dialog when deleting a message that has attachments (Option 1A). */
export function DeleteMessageDialog({
  attachmentCount,
  kindLabel,
  hasHerReply,
  busy,
  onConfirm,
  onCancel,
}: {
  attachmentCount: number;
  kindLabel: string;
  hasHerReply: boolean;
  busy?: boolean;
  onConfirm: (choice: DeleteAttachmentChoice) => void;
  onCancel: () => void;
}) {
  const [deleteAttachments, setDeleteAttachments] = useState(true);
  const [deleteHerReply, setDeleteHerReply] = useState(false);
  const cancelRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    cancelRef.current?.focus();
    const onKey = (event: KeyboardEvent) => {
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
        className="modal delete-dialog"
        role="dialog"
        aria-modal="true"
        aria-labelledby="delete-message-title"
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
          This message has {attachmentCount} attached {plural ? "files" : kindLabel}.
        </p>

        <label className="delete-dialog-check">
          <input
            type="checkbox"
            checked={deleteAttachments}
            disabled={busy}
            onChange={(event) => setDeleteAttachments(event.target.checked)}
          />
          <span>
            Also delete {plural ? "its attached files" : "the attached file"} from Gallery
            <small className="delete-dialog-hint">
              Uncheck to keep {plural ? "them" : "it"} in Gallery (marked as original message deleted).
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
            <span>Also delete her reply about this {kindLabel}</span>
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

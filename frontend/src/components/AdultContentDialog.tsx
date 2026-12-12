import { useEffect, useRef } from "react";
import { trapModalTab } from "../modalFocus";

export function AdultContentDialog({ onConfirm, onCancel }: { onConfirm: () => void; onCancel: () => void }) {
  const cancelRef = useRef<HTMLButtonElement>(null);
  const modalRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const previous = document.activeElement;
    cancelRef.current?.focus();
    return () => { if (previous instanceof HTMLElement) previous.focus(); };
  }, []);

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (modalRef.current) trapModalTab(event, modalRef.current);
      if (event.key !== "Escape") return;
      event.preventDefault();
      event.stopPropagation();
      onCancel();
    };
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  }, [onCancel]);

  return (
    <div className="modal-backdrop delete-dialog-backdrop" onMouseDown={onCancel}>
      <div
        ref={modalRef}
        className="modal delete-dialog"
        role="dialog"
        aria-modal="true"
        aria-labelledby="adult-content-title"
        aria-describedby="adult-content-note"
        onMouseDown={(event) => event.stopPropagation()}
      >
        <div className="modal-heading">
          <h3 id="adult-content-title">Enable mature content?</h3>
        </div>
        <p className="delete-dialog-note" id="adult-content-note">Enables more intimate touch interactions and expressions.</p>
        <div className="modal-actions delete-dialog-actions">
          <button ref={cancelRef} type="button" className="ghost-button" onClick={onCancel}>Cancel</button>
          <button type="button" className="ghost-button" onClick={onConfirm}>I am 18 or older</button>
        </div>
      </div>
    </div>
  );
}

type Props = {
  isTouch: boolean;
  disabled: boolean;
  retryDisabled: boolean;
  editing: boolean;
  onRetry: () => void;
  onEdit?: () => void;
  onDelete: () => void;
};

export function ReplyRecoveryActions({ isTouch, disabled, retryDisabled, editing, onRetry, onEdit, onDelete }: Props) {
  return (
    <div className="message-actions reply-recovery-actions">
      <button type="button" disabled={disabled || retryDisabled || editing} onClick={onRetry}>
        <span aria-hidden="true">↻</span>{" "}Retry
      </button>
      {!isTouch && onEdit && (
        <button type="button" disabled={disabled || editing} onClick={onEdit}>
          <span aria-hidden="true">✏️</span>{" "}Edit before retrying
        </button>
      )}
      <button type="button" disabled={disabled} onClick={onDelete}>
        <span aria-hidden="true">🗑️</span>{" "}Delete
      </button>
    </div>
  );
}

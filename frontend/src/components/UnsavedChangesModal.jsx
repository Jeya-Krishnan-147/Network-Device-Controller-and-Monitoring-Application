import { useId } from 'react';
import ModalDialog from './ModalDialog.jsx';

export default function UnsavedChangesModal({
  isOpen,
  sourceLabel = 'this form',
  actionDescription = 'leave this form',
  onKeepEditing,
  onDiscard,
}) {
  const titleId = useId();
  const descId = useId();

  return (
    <ModalDialog
      isOpen={isOpen}
      onClose={onKeepEditing}
      titleId={titleId}
      descriptionId={descId}
      size="sm"
    >
      <div className="modal-header">
        <div className="modal-header-main">
          <div className="modal-icon-badge modal-icon-badge--warning" aria-hidden="true">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
              <path d="M12 9v4" strokeLinecap="round" />
              <circle cx="12" cy="16.5" r="1" fill="currentColor" stroke="none" />
              <path
                d="M10.3 3.9 2.6 17.3A2 2 0 0 0 4.3 20.3h15.4a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0Z"
                strokeLinejoin="round"
              />
            </svg>
          </div>
          <div>
            <h2 id={titleId} className="modal-title">
              Unsaved Changes
            </h2>
            <p id={descId} className="modal-subtitle">
              You have unsaved edits in {sourceLabel}.
            </p>
          </div>
        </div>

        <button
          type="button"
          className="modal-close-btn"
          onClick={onKeepEditing}
          aria-label="Keep editing"
        >
          ✕
        </button>
      </div>

      <div className="modal-body">
        <p className="delete-warning-text">
          If you {actionDescription} now, your unsaved changes and draft will be discarded. Do you
          want to discard them or continue editing?
        </p>
      </div>

      <div className="modal-footer">
        <button
          type="button"
          className="secondary-action-btn"
          onClick={onKeepEditing}
        >
          Keep Editing
        </button>
        <button
          type="button"
          className="danger-action-btn"
          onClick={onDiscard}
        >
          Discard Changes
        </button>
      </div>
    </ModalDialog>
  );
}

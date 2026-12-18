import { useEffect, useId, useRef, useState } from 'react';
import { deleteDevice } from '../services/controllerApi.js';
import { formatDeviceApiError, safeText } from '../utils/dashboardUtils.js';
import ModalDialog from './ModalDialog.jsx';

export default function DeleteDeviceModal({ device, onClose, onDeleted }) {
  const [isDeleting, setIsDeleting] = useState(false);
  const [error, setError] = useState(null);
  const abortControllerRef = useRef(null);

  const titleId = useId();
  const descId = useId();

  useEffect(() => {
    return () => {
      if (abortControllerRef.current) {
        abortControllerRef.current.abort();
        abortControllerRef.current = null;
      }
    };
  }, []);

  const handleConfirmDelete = async () => {
    if (!device?.id || isDeleting) {
      return;
    }

    setIsDeleting(true);
    setError(null);

    const controller = new AbortController();
    abortControllerRef.current = controller;

    try {
      const result = await deleteDevice(device.id, { signal: controller.signal });
      abortControllerRef.current = null;
      await onDeleted(result, device);
    } catch (err) {
      if (err?.name === 'AbortError') {
        return;
      }
      setError(formatDeviceApiError(err, 'Unable to remove device registration.'));
      setIsDeleting(false);
    }
  };

  const displayTitle = device?.device_name
    ? `${device.device_name} (${device.device_id})`
    : safeText(device?.device_id);

  return (
    <ModalDialog
      isOpen
      onClose={onClose}
      disableClose={isDeleting}
      titleId={titleId}
      descriptionId={descId}
      size="sm"
    >
      <div className="modal-header">
        <div className="modal-header-main">
          <div className="modal-icon-badge modal-icon-badge--danger" aria-hidden="true">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9">
              <path
                d="M4 7h16M9 7V4h6v3m-8 0 1 13h8l1-13"
                strokeLinecap="round"
                strokeLinejoin="round"
              />
            </svg>
          </div>
          <div>
            <h2 id={titleId} className="modal-title">
              Remove Device Registration
            </h2>
            <p id={descId} className="modal-subtitle">
              Unregister this access point from the NetPilot controller.
            </p>
          </div>
        </div>

        <button
          type="button"
          className="modal-close-btn"
          onClick={onClose}
          disabled={isDeleting}
          aria-label="Close delete confirmation modal"
        >
          ✕
        </button>
      </div>

      <div className="modal-body">
        <div className="delete-target-card">
          <div className="delete-target-row">
            <span className="delete-target-label">Device</span>
            <strong className="delete-target-value">{displayTitle}</strong>
          </div>
          <div className="delete-target-row">
            <span className="delete-target-label">Device ID</span>
            <span className="delete-target-value">{safeText(device?.device_id)}</span>
          </div>
          <div className="delete-target-row">
            <span className="delete-target-label">Management IP</span>
            <code className="ip-chip">{safeText(device?.management_ip)}</code>
          </div>
        </div>

        <p className="delete-warning-text">
          Deleting removes this device&apos;s controller registration, stored desired configuration,
          and status history from NetPilot. The simulated access point container itself will not be
          deleted or stopped.
        </p>

        {error ? (
          <div className="modal-alert modal-alert--error" role="alert">
            <strong>Deletion failed:</strong> {error}
          </div>
        ) : null}
      </div>

      <div className="modal-footer">
        <button
          type="button"
          className="secondary-action-btn"
          onClick={onClose}
          disabled={isDeleting}
        >
          Cancel
        </button>
        <button
          type="button"
          className="danger-action-btn"
          onClick={handleConfirmDelete}
          disabled={isDeleting}
        >
          {isDeleting ? 'Removing...' : 'Remove Registration'}
        </button>
      </div>
    </ModalDialog>
  );
}

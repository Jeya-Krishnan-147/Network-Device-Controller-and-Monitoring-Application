import { useEffect, useId, useRef, useState } from 'react';
import { registerDevice } from '../services/controllerApi.js';
import { formatDeviceApiError, isValidIpv4 } from '../utils/dashboardUtils.js';
import ModalDialog from './ModalDialog.jsx';

const ONBOARDING_STEPS = [
  'Enter the device management IP address.',
  'Controller connects to the device through gRPC.',
  'Controller fetches device information and initial state.',
  'Device is registered after successful communication.',
];

export default function RegisterDeviceModal({ onClose, onRegistered }) {
  const [managementIp, setManagementIp] = useState('');
  const [validationError, setValidationError] = useState(null);
  const [submitError, setSubmitError] = useState(null);
  const [isSubmitting, setIsSubmitting] = useState(false);

  const inputRef = useRef(null);
  const abortControllerRef = useRef(null);
  const titleId = useId();
  const descId = useId();
  const inputId = useId();

  useEffect(() => {
    const timerId = window.setTimeout(() => {
      inputRef.current?.focus();
    }, 10);

    return () => {
      window.clearTimeout(timerId);
      if (abortControllerRef.current) {
        abortControllerRef.current.abort();
        abortControllerRef.current = null;
      }
    };
  }, []);

  const handleSubmit = async (event) => {
    event.preventDefault();
    if (isSubmitting) {
      return;
    }

    const trimmedIp = managementIp.trim();
    if (!trimmedIp) {
      setValidationError('Management IP address is required.');
      setSubmitError(null);
      return;
    }

    if (!isValidIpv4(trimmedIp)) {
      setValidationError('Enter a valid IPv4 address (for example, 172.20.0.11).');
      setSubmitError(null);
      return;
    }

    setValidationError(null);
    setSubmitError(null);
    setIsSubmitting(true);

    const controller = new AbortController();
    abortControllerRef.current = controller;

    try {
      const created = await registerDevice(trimmedIp, { signal: controller.signal });
      abortControllerRef.current = null;
      await onRegistered(created);
    } catch (err) {
      if (err?.name === 'AbortError') {
        return;
      }
      setSubmitError(
        formatDeviceApiError(err, 'Failed to register device through the controller.')
      );
      setIsSubmitting(false);
    }
  };

  return (
    <ModalDialog
      isOpen
      onClose={onClose}
      disableClose={isSubmitting}
      titleId={titleId}
      descriptionId={descId}
      size="sm"
    >
      <div className="modal-header">
        <div className="modal-header-main">
          <div className="modal-icon-badge modal-icon-badge--blue" aria-hidden="true">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9">
              <rect x="3" y="13" width="18" height="7" rx="2" />
              <path d="M7 13V9m5 4V6m5 7V9" strokeLinecap="round" />
              <circle cx="7.5" cy="16.5" r="1" fill="currentColor" stroke="none" />
              <circle cx="11.5" cy="16.5" r="1" fill="currentColor" stroke="none" />
            </svg>
          </div>
          <div>
            <h2 id={titleId} className="modal-title">
              Register Device
            </h2>
            <p id={descId} className="modal-subtitle">
              Onboard a new access point using its management IP.
            </p>
          </div>
        </div>

        <button
          type="button"
          className="modal-close-btn"
          onClick={onClose}
          disabled={isSubmitting}
          aria-label="Close Register Device modal"
        >
          ✕
        </button>
      </div>

      <form className="modal-form" onSubmit={handleSubmit} noValidate>
        <div className="modal-body">
          <div className="form-field">
            <label htmlFor={inputId} className="form-label">
              Management IP <span className="form-required">*</span>
            </label>
            <div className={`input-with-icon ${validationError ? 'input-with-icon--error' : ''}`}>
              <span className="input-leading-icon" aria-hidden="true">
                <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8">
                  <circle cx="12" cy="12" r="9" />
                  <path d="M3.6 9h16.8M3.6 15h16.8M12 3a14 14 0 0 1 0 18M12 3a14 14 0 0 0 0 18" />
                </svg>
              </span>
              <input
                ref={inputRef}
                id={inputId}
                type="text"
                inputMode="decimal"
                autoComplete="off"
                placeholder="Enter device IPv4 (e.g. 172.20.0.11)"
                value={managementIp}
                disabled={isSubmitting}
                aria-invalid={Boolean(validationError)}
                onChange={(event) => {
                  setManagementIp(event.target.value);
                  if (validationError) {
                    setValidationError(null);
                  }
                  if (submitError) {
                    setSubmitError(null);
                  }
                }}
              />
            </div>
            {validationError ? (
              <p className="form-error-text" role="alert">
                {validationError}
              </p>
            ) : null}
          </div>

          {submitError ? (
            <div className="modal-alert modal-alert--error" role="alert">
              <strong>Registration failed:</strong> {submitError}
            </div>
          ) : null}

          <div className="onboarding-info-box">
            <div className="onboarding-info-header">
              <span className="onboarding-info-icon" aria-hidden="true">
                i
              </span>
              <span>How it works?</span>
            </div>
            <ol className="onboarding-steps-list">
              {ONBOARDING_STEPS.map((step, index) => (
                <li key={step}>
                  <span className="onboarding-step-num">{index + 1}</span>
                  <span>{step}</span>
                </li>
              ))}
            </ol>
          </div>
        </div>

        <div className="modal-footer">
          <button
            type="button"
            className="secondary-action-btn"
            onClick={onClose}
            disabled={isSubmitting}
          >
            Cancel
          </button>
          <button
            type="submit"
            className="primary-action-btn"
            disabled={isSubmitting}
          >
            {isSubmitting ? 'Registering...' : 'Register'}
          </button>
        </div>
      </form>
    </ModalDialog>
  );
}

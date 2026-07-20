import { useState, type ReactNode } from 'react';
import type { WsStatus as WsStatusKind } from '../hooks/useWebSocket';
import { ConnectionBanner } from './ConnectionBanner';

interface TopBarProps {
  logoLabel: string;
  logoSuffix?: string;
  status?: WsStatusKind;
  onLeave?: () => void;
  onEnd?: () => void;
  /** When set, renders a "Return to exercise configuration" button — shown while
   *  a manager is test-driving an exercise so they can jump straight back to the
   *  config form instead of navigating Content → Exercise configuration by hand. */
  onReturnToConfig?: () => void;
  children?: ReactNode;
}

export function TopBar({ logoLabel, logoSuffix, status, onLeave, onEnd, onReturnToConfig, children }: TopBarProps) {
  const [showLeaveModal, setShowLeaveModal] = useState(false);

  function handleLeaveClick() {
    if (onEnd) {
      setShowLeaveModal(true);
    } else if (onLeave) {
      onLeave();
    }
  }

  return (
    <>
      {status && <ConnectionBanner status={status} />}
      <div className="topbar">
        <div className="topbar-logo">
          {logoLabel}
          {logoSuffix && <span> {logoSuffix}</span>}
        </div>
        {children}
        {onReturnToConfig && (
          <button
            className="btn-secondary return-to-config-btn"
            onClick={onReturnToConfig}
          >
            Return to exercise configuration
          </button>
        )}
        {onLeave && (
          <button
            className="btn-secondary leave-btn"
            data-tour-id="topbar-leave"
            onClick={handleLeaveClick}
          >
            Leave Session
          </button>
        )}
      </div>
      {showLeaveModal && (
        <div className="modal-overlay">
          <div className="modal" role="dialog" aria-modal="true">
            <p>Are you finished with this exercise?</p>
            <div className="modal-actions">
              <button
                className="btn-secondary"
                onClick={() => setShowLeaveModal(false)}
              >
                Continue Exercise
              </button>
              <button
                className="btn-in-progress"
                onClick={() => { setShowLeaveModal(false); onLeave?.(); }}
              >
                Still in progress
              </button>
              <button
                className="btn-finished"
                onClick={() => { setShowLeaveModal(false); onEnd?.(); }}
              >
                I'm finished
              </button>
            </div>
          </div>
        </div>
      )}
    </>
  );
}

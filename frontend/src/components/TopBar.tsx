import { useState, type ReactNode } from 'react';
import type { WsStatus as WsStatusKind } from '../hooks/useWebSocket';
import { ConnectionBanner } from './ConnectionBanner';

interface TopBarProps {
  logoLabel: string;
  logoSuffix?: string;
  status?: WsStatusKind;
  onLeave?: () => void;
  onEnd?: () => void;
  children?: ReactNode;
}

export function TopBar({ logoLabel, logoSuffix, status, onLeave, onEnd, children }: TopBarProps) {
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

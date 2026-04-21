import type { ReactNode } from 'react';
import type { WsStatus as WsStatusKind } from '../hooks/useWebSocket';
import { WsStatus } from './WsStatus';

interface TopBarProps {
  logoLabel: string;
  logoSuffix?: string;
  status: WsStatusKind;
  onLeave?: () => void;
  children?: ReactNode;
}

export function TopBar({ logoLabel, logoSuffix, status, onLeave, children }: TopBarProps) {
  return (
    <div className="topbar">
      <div className="topbar-logo">
        {logoLabel}
        {logoSuffix && <span> {logoSuffix}</span>}
      </div>
      {children}
      {onLeave && (
        <button className="btn-secondary leave-btn" onClick={onLeave}>
          Leave Exercise
        </button>
      )}
      <WsStatus status={status} />
    </div>
  );
}

import type { ReactNode } from 'react';
import type { WsStatus as WsStatusKind } from '../hooks/useWebSocket';
import { WsStatus } from './WsStatus';

interface TopBarProps {
  logoLabel: string;
  logoSuffix?: string;
  status: WsStatusKind;
  children?: ReactNode;
}

export function TopBar({ logoLabel, logoSuffix, status, children }: TopBarProps) {
  return (
    <div className="topbar">
      <div className="topbar-logo">
        {logoLabel}
        {logoSuffix && <span> {logoSuffix}</span>}
      </div>
      {children}
      <WsStatus status={status} />
    </div>
  );
}

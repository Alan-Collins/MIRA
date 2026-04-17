import type { WsStatus as WsStatusKind } from '../hooks/useWebSocket';

export function WsStatus({ status }: { status: WsStatusKind }) {
  const label = status === 'connected' ? 'connected' : status === 'connecting' ? 'connecting' : 'disconnected';
  return (
    <div className="ws-status">
      <div className={`ws-dot ${status}`} />
      <span>{label}</span>
    </div>
  );
}

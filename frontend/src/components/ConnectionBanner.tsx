import type { WsStatus } from '../hooks/useWebSocket';

/**
 * A full-width banner shown whenever the connection to the MIRA backend is not
 * established. It replaces the old "connected" status dot, which implied the AI
 * service itself was being monitored — `status` only reflects the WebSocket link
 * to our own backend, so a green dot during an upstream API outage was misleading.
 */
export function ConnectionBanner({ status }: { status: WsStatus }) {
  if (status === 'connected') return null;
  return (
    <div className="connection-banner" role="status">
      {status === 'connecting'
        ? 'Connecting to the server…'
        : 'Connection to the server lost. Reconnecting…'}
    </div>
  );
}

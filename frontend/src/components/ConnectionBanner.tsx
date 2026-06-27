import { useEffect, useState } from 'react';
import type { WsStatus } from '../hooks/useWebSocket';

/** How long the link must stay down before we surface the banner (ms). */
const SHOW_DELAY_MS = 600;

/**
 * A full-width banner shown whenever the connection to the MIRA backend is not
 * established. It replaces the old "connected" status dot, which implied the AI
 * service itself was being monitored — `status` only reflects the WebSocket link
 * to our own backend, so a green dot during an upstream API outage was misleading.
 *
 * The banner is shown only after the link has been down for `SHOW_DELAY_MS`, so a
 * normal connect/reconnect (which completes in well under that) never flashes it.
 * Both `connecting` and `disconnected` count as "down": during an outage the WS
 * status oscillates between them on the reconnect loop, and treating them alike
 * keeps a single message visible without flicker. The copy names MIRA so it is
 * not mistaken for an AI/API error (those surface separately in the chat panel).
 */
export function ConnectionBanner({ status }: { status: WsStatus }) {
  const [visible, setVisible] = useState(false);

  useEffect(() => {
    // A live link hides the banner immediately and cancels any pending show.
    if (status === 'connected') {
      setVisible(false);
      return;
    }
    // Otherwise arm the grace timer. Re-arming on each status change (e.g.
    // disconnected→connecting) without clearing `visible` keeps the banner
    // sticky across the reconnect oscillation until we actually reconnect.
    const timer = window.setTimeout(() => setVisible(true), SHOW_DELAY_MS);
    return () => window.clearTimeout(timer);
  }, [status]);

  if (!visible) return null;
  return (
    <div className="connection-banner" role="status">
      Reconnecting to MIRA…
    </div>
  );
}

import { useCallback, useEffect, useRef, useState } from 'react';
import type { ClientMessage, ServerMessage } from '../lib/protocol';
import { getToken, clearToken } from '../lib/auth';
import { navigate } from '../lib/navigate';

export type WsStatus = 'connecting' | 'connected' | 'disconnected';

const RECONNECT_MS = 3000;

/** Thrown when the ticket endpoint reports the JWT is no longer valid. */
const AUTH_EXPIRED = 'auth-expired';

/**
 * Open a WebSocket using a fresh single-use ticket (Issue 14). The JWT is sent
 * only in the Authorization header of the ticket request — never in the URL —
 * so it stays out of access logs and browser history. A 401 means the token is
 * gone/expired: clear local auth, route to login, and signal the caller to stop
 * retrying.
 */
export async function openWebSocket(url: string): Promise<WebSocket> {
  const token = getToken();
  const resp = await fetch('/auth/ws-ticket', {
    method: 'POST',
    headers: token ? { Authorization: `Bearer ${token}` } : {},
  });
  if (resp.status === 401) {
    clearToken();
    navigate('login');
    throw new Error(AUTH_EXPIRED);
  }
  if (!resp.ok) {
    throw new Error(`ws-ticket fetch failed: ${resp.status}`);
  }
  const { ticket } = (await resp.json()) as { ticket: string };
  return new WebSocket(`${url}?ticket=${encodeURIComponent(ticket)}`);
}

export function useWebSocket(url: string, onMessage: (msg: ServerMessage) => void) {
  const [status, setStatus] = useState<WsStatus>('connecting');
  const wsRef = useRef<WebSocket | null>(null);
  const reconnectRef = useRef<number | null>(null);
  const onMessageRef = useRef(onMessage);
  const openHandlersRef = useRef<Set<() => void>>(new Set());

  useEffect(() => {
    onMessageRef.current = onMessage;
  });

  useEffect(() => {
    let disposed = false;

    function scheduleReconnect() {
      if (disposed) return;
      reconnectRef.current = window.setTimeout(connect, RECONNECT_MS);
    }

    async function connect() {
      setStatus('connecting');
      let ws: WebSocket;
      try {
        ws = await openWebSocket(url);
      } catch (err) {
        // An expired/absent token already redirected to login — stop the loop.
        if (err instanceof Error && err.message === AUTH_EXPIRED) return;
        // Any other failure (network, 5xx): retry on the same cadence as a drop.
        scheduleReconnect();
        return;
      }
      if (disposed) {
        // Unmounted while the ticket was in flight — don't leak the socket.
        ws.close();
        return;
      }
      wsRef.current = ws;

      ws.onopen = () => {
        setStatus('connected');
        openHandlersRef.current.forEach((h) => {
          try { h(); } catch { /* swallow handler errors so one bad handler doesn't kill the rest */ }
        });
      };

      ws.onclose = () => {
        setStatus('disconnected');
        scheduleReconnect();
      };

      ws.onerror = () => {
        ws.close();
      };

      ws.onmessage = (ev) => {
        try {
          const parsed = JSON.parse(ev.data) as ServerMessage;
          onMessageRef.current(parsed);
        } catch {
          /* ignore malformed frames */
        }
      };
    }

    connect();

    return () => {
      disposed = true;
      if (reconnectRef.current !== null) {
        clearTimeout(reconnectRef.current);
        reconnectRef.current = null;
      }
      wsRef.current?.close();
      wsRef.current = null;
    };
  }, [url]);

  const send = useCallback((msg: ClientMessage) => {
    const ws = wsRef.current;
    if (ws && ws.readyState === WebSocket.OPEN) {
      ws.send(JSON.stringify(msg));
    }
  }, []);

  const onOpen = useCallback((handler: () => void): () => void => {
    openHandlersRef.current.add(handler);
    if (wsRef.current?.readyState === WebSocket.OPEN) {
      try { handler(); } catch { /* ignore — same rationale as above */ }
    }
    return () => { openHandlersRef.current.delete(handler); };
  }, []);

  return { status, send, onOpen };
}

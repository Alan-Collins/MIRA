import { useCallback, useEffect, useRef, useState } from 'react';
import type { ClientMessage, ServerMessage } from '../lib/protocol';
import { getToken } from '../lib/auth';

export type WsStatus = 'connecting' | 'connected' | 'disconnected';

const RECONNECT_MS = 3000;

export function useWebSocket(url: string, onMessage: (msg: ServerMessage) => void) {
  const [status, setStatus] = useState<WsStatus>('connecting');
  const wsRef = useRef<WebSocket | null>(null);
  const reconnectRef = useRef<number | null>(null);
  const onMessageRef = useRef(onMessage);
  const openHandlersRef = useRef<Set<() => void>>(new Set());

  onMessageRef.current = onMessage;

  useEffect(() => {
    let disposed = false;

    function connect() {
      setStatus('connecting');
      const token = getToken();
      const wsUrl = token ? `${url}?token=${encodeURIComponent(token)}` : url;
      const ws = new WebSocket(wsUrl);
      wsRef.current = ws;

      ws.onopen = () => {
        setStatus('connected');
        openHandlersRef.current.forEach((h) => {
          try { h(); } catch { /* swallow handler errors so one bad handler doesn't kill the rest */ }
        });
      };

      ws.onclose = () => {
        setStatus('disconnected');
        if (disposed) return;
        reconnectRef.current = window.setTimeout(connect, RECONNECT_MS);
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

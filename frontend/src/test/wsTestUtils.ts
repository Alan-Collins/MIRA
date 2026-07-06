import { vi } from 'vitest';
import type { ServerMessage } from '../lib/protocol';

export let lastWs: MockWebSocket | null = null;

export class MockWebSocket {
  static CONNECTING = 0;
  static OPEN = 1;
  static CLOSING = 2;
  static CLOSED = 3;

  url: string;
  readyState: number = MockWebSocket.CONNECTING;
  onopen: (() => void) | null = null;
  onclose: (() => void) | null = null;
  onerror: ((e: Event) => void) | null = null;
  onmessage: ((e: { data: string }) => void) | null = null;

  send = vi.fn(() => {});
  close = vi.fn(() => {
    this.readyState = MockWebSocket.CLOSED;
    this.onclose?.();
  });

  constructor(url: string) {
    this.url = url;
    // Track the most recently constructed instance so tests can drive it. The
    // source under test calls `new WebSocket(url)` directly, so this singleton
    // hook must live in the constructor.
    // eslint-disable-next-line @typescript-eslint/no-this-alias
    lastWs = this;
  }

  simulateOpen() {
    this.readyState = MockWebSocket.OPEN;
    this.onopen?.();
  }

  simulateMessage(msg: ServerMessage) {
    this.onmessage?.({ data: JSON.stringify(msg) });
  }

  simulateMalformedMessage() {
    this.onmessage?.({ data: 'not-json{{{' });
  }

  simulateClose() {
    this.readyState = MockWebSocket.CLOSED;
    this.onclose?.();
  }

  simulateError() {
    this.onerror?.(new Event('error'));
  }
}

export function installMockWebSocket(): () => void {
  vi.stubGlobal('WebSocket', MockWebSocket);
  return () => vi.unstubAllGlobals();
}

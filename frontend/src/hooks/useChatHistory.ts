import { useCallback, useState } from 'react';
import type { HistoryMessage } from '../lib/protocol';

export type ChatEntry =
  | { kind: 'chat'; id: string; role: 'user' | 'peer'; senderName: string; text: string; ts: string }
  | { kind: 'system'; id: string; text: string };

let counter = 0;
function nextId(): string {
  counter += 1;
  return `e${counter}`;
}

export interface UseChatHistoryOptions {
  peerLabel: string;
}

export function useChatHistory(opts: UseChatHistoryOptions) {
  const [entries, setEntries] = useState<ChatEntry[]>([]);

  const appendUser = useCallback((text: string) => {
    setEntries((prev) => [
      ...prev,
      { kind: 'chat', id: nextId(), role: 'user', senderName: 'You', text, ts: new Date().toISOString() },
    ]);
  }, []);

  const appendPeer = useCallback((senderName: string, text: string, ts?: string | null) => {
    setEntries((prev) => [
      ...prev,
      { kind: 'chat', id: nextId(), role: 'peer', senderName, text, ts: ts || new Date().toISOString() },
    ]);
  }, []);

  const appendSystem = useCallback((text: string) => {
    setEntries((prev) => [...prev, { kind: 'system', id: nextId(), text }]);
  }, []);

  const appendUniqueSystem = useCallback((stableId: string, text: string) => {
    setEntries((prev) => [
      ...prev.filter((e) => e.id !== stableId),
      { kind: 'system', id: stableId, text },
    ]);
  }, []);

  const seedFromHistory = useCallback((messages: HistoryMessage[]) => {
    const mapped: ChatEntry[] = messages.map((m, i) =>
      m.role === 'user'
        ? { kind: 'chat', id: `h${i}_${m.ts}`, role: 'user', senderName: 'You', text: m.content, ts: m.ts }
        : { kind: 'chat', id: `h${i}_${m.ts}`, role: 'peer', senderName: opts.peerLabel, text: m.content, ts: m.ts },
    );
    setEntries(mapped);
  }, [opts.peerLabel]);

  const clear = useCallback(() => setEntries([]), []);

  return { entries, appendUser, appendPeer, appendSystem, appendUniqueSystem, seedFromHistory, clear };
}

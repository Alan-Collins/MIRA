import { useCallback, useState } from 'react';
import type { HistoryMessage } from '../lib/protocol';

export type ChatEntry =
  | {
      kind: 'chat';
      id: string;
      role: 'user' | 'peer';
      senderName: string;
      text: string;
      ts: string;
      /** True while a chat_chunk stream is accumulating into this entry. */
      streaming?: boolean;
    }
  | {
      kind: 'system';
      id: string;
      text: string;
      /** An optional inline action, e.g. launching a just-created exercise. */
      action?: { label: string; exerciseId: number };
      /** True when the AI is still working after this notice (e.g. a tool-use pill) — keeps the
       *  typing indicator visible until the reply streams in. Distinguishes a mid-turn tool notice
       *  from a terminal system message (an error, "History cleared", etc.). */
      pending?: boolean;
    }
  | {
      kind: 'marker';
      id: string;
      /** The popup mentor conversation this notice links to (read-only view). */
      popupConvId: string;
      ts: string;
    };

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
    // A tool-using persona can emit a chat_message with no preamble text
    // alongside its tool call; an empty bubble shouldn't be rendered.
    if (!text.trim()) return;
    setEntries((prev) => [
      ...prev,
      { kind: 'chat', id: nextId(), role: 'peer', senderName, text, ts: ts || new Date().toISOString() },
    ]);
  }, []);

  // ---- chat_chunk / chat_done streaming (see lib/protocol.ts) ----

  const appendPeerDelta = useCallback((senderName: string, delta: string) => {
    setEntries((prev) => {
      const last = prev[prev.length - 1];
      if (last && last.kind === 'chat' && last.role === 'peer' && last.streaming) {
        return [...prev.slice(0, -1), { ...last, text: last.text + delta }];
      }
      return [
        ...prev,
        {
          kind: 'chat',
          id: nextId(),
          role: 'peer',
          senderName,
          text: delta,
          ts: new Date().toISOString(),
          streaming: true,
        },
      ];
    });
  }, []);

  const endPeerStream = useCallback((ts?: string | null) => {
    setEntries((prev) => {
      const last = prev[prev.length - 1];
      if (!(last && last.kind === 'chat' && last.streaming)) return prev;
      return [...prev.slice(0, -1), { ...last, streaming: false, ts: ts || last.ts }];
    });
  }, []);

  const resetPeerStream = useCallback(() => {
    setEntries((prev) => {
      const last = prev[prev.length - 1];
      if (!(last && last.kind === 'chat' && last.streaming)) return prev;
      return prev.slice(0, -1);
    });
  }, []);

  const appendSystem = useCallback(
    (text: string, action?: { label: string; exerciseId: number }, pending = false) => {
      setEntries((prev) => [...prev, { kind: 'system', id: nextId(), text, action, pending }]);
    },
    [],
  );

  // A "you consulted your mentor here" notice. Keyed by popup conv_id so a live
  // push after resume (both the stored marker and the broadcast) can't duplicate.
  const appendMarker = useCallback((popupConvId: string, ts: string) => {
    setEntries((prev) => {
      if (prev.some((e) => e.kind === 'marker' && e.popupConvId === popupConvId)) return prev;
      return [...prev, { kind: 'marker', id: `marker_${popupConvId}`, popupConvId, ts }];
    });
  }, []);

  const appendUniqueSystem = useCallback((stableId: string, text: string) => {
    setEntries((prev) => [
      ...prev.filter((e) => e.id !== stableId),
      { kind: 'system', id: stableId, text },
    ]);
  }, []);

  const seedFromHistory = useCallback((messages: HistoryMessage[]) => {
    const mapped: ChatEntry[] = messages.map((m, i) => {
      if (m.role === 'popup_marker') {
        return { kind: 'marker', id: `marker_${m.content}`, popupConvId: m.content, ts: m.ts };
      }
      return m.role === 'user'
        ? { kind: 'chat', id: `h${i}_${m.ts}`, role: 'user', senderName: 'You', text: m.content, ts: m.ts }
        : { kind: 'chat', id: `h${i}_${m.ts}`, role: 'peer', senderName: opts.peerLabel, text: m.content, ts: m.ts };
    });
    setEntries(mapped);
  }, [opts.peerLabel]);

  const clear = useCallback(() => setEntries([]), []);

  return {
    entries,
    appendUser,
    appendPeer,
    appendPeerDelta,
    endPeerStream,
    resetPeerStream,
    appendSystem,
    appendUniqueSystem,
    appendMarker,
    seedFromHistory,
    clear,
  };
}

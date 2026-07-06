import { useEffect, useState } from 'react';
import { useBackdropClose } from '../../hooks/useBackdropClose';
import { authedFetch } from '../../lib/auth';
import { MessageList } from '../chat/MessageList';
import type { ChatEntry } from '../../hooks/useChatHistory';

interface PopupTranscriptModalProps {
  /** The popup mentor conversation to render read-only. */
  convId: string;
  onClose: () => void;
}

type TranscriptMessage = { role: 'user' | 'assistant'; content: string; ts: string };

/**
 * Read-only view of a popup mentor chat, opened by clicking the "you consulted
 * your mentor here" notice in a parent exercise transcript. It reuses the chat
 * bubble styles (MessageList) with no input.
 */
export function PopupTranscriptModal({ convId, onClose }: PopupTranscriptModalProps) {
  const [entries, setEntries] = useState<ChatEntry[] | null>(null);
  const [error, setError] = useState(false);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose(); };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [onClose]);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const resp = await authedFetch(`/me/conversations/${encodeURIComponent(convId)}/messages`);
        if (!resp.ok) throw new Error(String(resp.status));
        const data: TranscriptMessage[] = await resp.json();
        if (cancelled) return;
        setEntries(
          data.map((m, i) => ({
            kind: 'chat',
            id: `p${i}_${m.ts}`,
            role: m.role === 'user' ? 'user' : 'peer',
            senderName: m.role === 'user' ? 'You' : 'Mentor',
            text: m.content,
            ts: m.ts,
          })),
        );
      } catch {
        if (!cancelled) setError(true);
      }
    })();
    return () => { cancelled = true; };
  }, [convId]);

  const backdrop = useBackdropClose(onClose);

  return (
    <div className="modal-overlay mentor-modal-overlay" {...backdrop}>
      <div
        className="modal mentor-modal"
        role="dialog"
        aria-modal="true"
        aria-label="Mentor chat (read-only)"
      >
        <div className="modal-header mentor-modal__header">
          <h3>Mentor chat</h3>
          <button className="btn-icon" aria-label="Close mentor chat" onClick={onClose}>×</button>
        </div>
        <div className="mentor-modal__body">
          {error ? (
            <div className="alert alert--error">This conversation could not be loaded.</div>
          ) : entries === null ? (
            <div className="route-loading">Loading…</div>
          ) : (
            <div className="chat-panel solo">
              <MessageList entries={entries} />
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

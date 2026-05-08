import { useEffect, useState } from 'react';
import { getToken } from '../../lib/auth';
import type { EvidenceTab } from '../../lib/evidenceLinks';
import { renderMarkdown } from '../../lib/markdown';

const API_BASE = import.meta.env.VITE_API_URL ?? '';

interface EvidenceTranscriptMessage {
  role: string;
  content: string;
  ts: string;
}

interface EvidencePayload {
  conv_id: string;
  user_id: string;
  exercise_id: number | null;
  session_kind: string;
  transcript_messages: EvidenceTranscriptMessage[];
  summary_text: string | null;
  profile_text: string | null;
}

interface EvidenceModalProps {
  convId: string;
  userId: string;
  initialTab: EvidenceTab;
  onClose: () => void;
}

const TAB_LABELS: Record<EvidenceTab, string> = {
  transcript: 'Transcript',
  summary: 'Session Summary',
  profile: 'Learning Profile',
};

function formatTimestamp(iso: string): string {
  const parsed = new Date(iso);
  return Number.isNaN(parsed.getTime()) ? iso : parsed.toLocaleString();
}

export function EvidenceModal({ convId, userId, initialTab, onClose }: EvidenceModalProps) {
  const [activeTab, setActiveTab] = useState<EvidenceTab>(initialTab);
  const [payload, setPayload] = useState<EvidencePayload | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setActiveTab(initialTab);
  }, [convId, userId, initialTab]);

  useEffect(() => {
    let cancelled = false;
    const token = getToken();

    setPayload(null);
    setError(null);

    fetch(`${API_BASE}/manager/analytics/evidence/${encodeURIComponent(convId)}`, {
      headers: token ? { Authorization: `Bearer ${token}` } : {},
    })
      .then(async (resp) => {
        if (!resp.ok) {
          throw new Error(`Failed to load evidence: ${resp.status}`);
        }
        const data = await resp.json() as EvidencePayload;
        if (!cancelled) {
          setPayload(data);
        }
      })
      .catch(() => {
        if (!cancelled) {
          setError('Failed to load evidence.');
        }
      });

    return () => {
      cancelled = true;
    };
  }, [convId]);

  return (
    <div className="modal-overlay" onClick={onClose}>
      <div
        className="modal"
        role="dialog"
        aria-modal="true"
        aria-label="Evidence"
        onClick={(event) => event.stopPropagation()}
      >
        <div className="modal-header">
          <h3>Evidence</h3>
          <button className="btn-icon" aria-label="Close evidence" onClick={onClose}>×</button>
        </div>

        <p>
          Conversation <strong>{convId}</strong> for user <strong>{userId}</strong>.
        </p>

        <div className="detail-tabs" role="tablist" aria-label="Evidence tabs">
          {(Object.keys(TAB_LABELS) as EvidenceTab[]).map((tab) => (
            <button
              key={tab}
              role="tab"
              aria-selected={activeTab === tab}
              className={`detail-tab${activeTab === tab ? ' detail-tab--active' : ''}`}
              onClick={() => setActiveTab(tab)}
            >
              {TAB_LABELS[tab]}
            </button>
          ))}
        </div>

        {error ? (
          <p className="alert alert--error">{error}</p>
        ) : payload === null ? (
          <p>Loading evidence…</p>
        ) : activeTab === 'transcript' ? (
          payload.transcript_messages.length === 0 ? (
            <p>No transcript available.</p>
          ) : (
            <div aria-label="Transcript">
              {payload.transcript_messages.map((message, index) => (
                <section key={`${message.ts}-${index}`}>
                  <p>
                    <strong>{message.role === 'assistant' ? 'Assistant' : 'User'}</strong>{' '}
                    <span>{formatTimestamp(message.ts)}</span>
                  </p>
                  <div
                    dangerouslySetInnerHTML={{ __html: renderMarkdown(message.content) }}
                  />
                </section>
              ))}
            </div>
          )
        ) : activeTab === 'summary' ? (
          payload.summary_text ? (
            <pre className="profile-text">{payload.summary_text}</pre>
          ) : (
            <p>No session summary available.</p>
          )
        ) : payload.profile_text ? (
          <pre className="profile-text">{payload.profile_text}</pre>
        ) : (
          <p>No learning profile available.</p>
        )}
      </div>
    </div>
  );
}

import { useCallback, useEffect, useRef, useState } from 'react';
import type { ServerMessage } from '../lib/protocol';
import { useWebSocket } from '../hooks/useWebSocket';
import { useChatHistory } from '../hooks/useChatHistory';
import { getToken } from '../lib/auth';
import { navigate } from '../lib/navigate';
import { TopBar } from '../components/TopBar';
import { ChatPanel } from '../components/chat/ChatPanel';
import { ConversationSidebar } from '../components/mentor/ConversationSidebar';
import type { ConversationMeta } from '../components/mentor/ConversationSidebar';
import type { EvidenceLinkTarget } from '../lib/evidenceLinks';
import { EvidenceModal } from '../components/manager/EvidenceModal';

const WS_URL = import.meta.env.VITE_WS_URL ?? `${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/ws`;
const API_BASE = import.meta.env.VITE_API_URL ?? '';

async function createManagerAssistantConversation(): Promise<string> {
  const token = getToken();
  const resp = await fetch(`${API_BASE}/conversations`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
    },
    body: JSON.stringify({ kind: 'manager_assistant' }),
  });
  if (!resp.ok) {
    throw new Error(`Failed to create conversation: ${resp.status}`);
  }
  const data = await resp.json() as { conv_id: string };
  return data.conv_id;
}

export function InstructorAssistantView() {
  const [conversations, setConversations] = useState<ConversationMeta[]>([]);
  const [activeConvId, setActiveConvId] = useState<string | null>(null);
  const [deleteTarget, setDeleteTarget] = useState<string | null>(null);
  const [evidenceTarget, setEvidenceTarget] = useState<EvidenceLinkTarget | null>(null);
  // Last text sent, so a retryable failure (daily cap / connection issue) can
  // resend it verbatim without re-appending the already-shown bubble.
  const lastSentRef = useRef<string | null>(null);
  const [canRetry, setCanRetry] = useState(false);

  const history = useChatHistory({ peerLabel: 'Instructor Assistant' });

  useEffect(() => {
    document.title = 'Instructor Assistant';
  }, []);

  useEffect(() => {
    const token = getToken();
    if (!token) return;
    fetch(`${API_BASE}/conversations?kind=manager_assistant`, {
      headers: { Authorization: `Bearer ${token}` },
    })
      .then((r) => r.json())
      .then((data: ConversationMeta[]) => {
        setConversations(data);
      })
      .catch(() => {
        // On fetch error, stay on splash
      });
  }, []);

  const handleServerMessage = useCallback((msg: ServerMessage) => {
    switch (msg.type) {
      case 'history_snapshot':
        if (msg.conv_id === activeConvId) history.seedFromHistory(msg.messages);
        break;
      case 'chat_message':
        if (msg.conv_id === activeConvId) {
          history.appendPeer(msg.sender || 'Instructor Assistant', msg.content, msg.timestamp);
          setCanRetry(false);  // a reply arrived — the message went through
        }
        break;
      case 'chat_chunk':
        if (msg.conv_id === activeConvId) {
          if (msg.reset) history.resetPeerStream();
          else history.appendPeerDelta(msg.sender || 'Instructor Assistant', msg.delta);
          setCanRetry(false);
        }
        break;
      case 'chat_done':
        if (msg.conv_id === activeConvId) history.endPeerStream(msg.ts);
        break;
      case 'system':
        history.appendSystem(msg.content);
        // A retryable notice (e.g. a transient API connection issue) leaves the
        // just-sent message un-answered — offer Retry to resend it verbatim.
        if (msg.retryable) setCanRetry(true);
        break;
      case 'rate_limited':
        history.appendSystem(
          msg.reason === 'daily_cap'
            ? "You've reached your daily usage limit. Access resets at midnight UTC."
            : 'Please wait a moment before sending another message.'
        );
        // The daily cap may reset later; offer a Retry that resends the same
        // message (too_fast self-resolves, so no Retry there).
        if (msg.reason === 'daily_cap') setCanRetry(true);
        break;
      default:
        break;
    }
  }, [activeConvId, history]);

  const { status, send, onOpen } = useWebSocket(WS_URL, handleServerMessage);

  const joinHandlerRef = useRef<() => void>(() => {});
  joinHandlerRef.current = () => {
    if (activeConvId) {
      send({ type: 'join', conv_id: activeConvId, is_popup: false, parent_conv_id: null });
    }
  };
  useEffect(() => onOpen(() => joinHandlerRef.current()), [onOpen]);

  const prevActiveRef = useRef<string | null>(null);
  useEffect(() => {
    if (activeConvId && activeConvId !== prevActiveRef.current && status === 'connected') {
      prevActiveRef.current = activeConvId;
      history.clear();
      send({ type: 'join', conv_id: activeConvId, is_popup: false, parent_conv_id: null });
    }
  }, [activeConvId, status, send, history]);

  const prevStatus = useRef(status);
  useEffect(() => {
    if (status === 'disconnected' && prevStatus.current !== 'disconnected') {
      history.appendUniqueSystem('disconnect-banner', 'Connection lost – retrying in 3 s…');
    }
    prevStatus.current = status;
  }, [status, history]);

  // Switching conversations clears the transcript, so a pending Retry from the
  // previous conversation no longer applies.
  const dropPendingRetry = () => {
    setCanRetry(false);
    lastSentRef.current = null;
  };

  function handleSelect(convId: string) {
    if (convId === activeConvId) return;
    dropPendingRetry();
    history.clear();
    setActiveConvId(convId);
  }

  async function handleNew() {
    const newId = await createManagerAssistantConversation();
    dropPendingRetry();
    history.clear();
    setActiveConvId(newId);
    setConversations((prev) => [
      { conv_id: newId, title: null, created_at: new Date().toISOString(), last_message_at: null },
      ...prev,
    ]);
  }

  async function handleRename(convId: string, title: string) {
    const token = getToken();
    if (!token) return;
    try {
      const resp = await fetch(`${API_BASE}/conversations/${convId}`, {
        method: 'PATCH',
        headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
        body: JSON.stringify({ title }),
      });
      if (resp.ok) {
        setConversations((prev) =>
          prev.map((c) => (c.conv_id === convId ? { ...c, title } : c))
        );
      }
    } catch {
      // ignore rename errors
    }
  }

  async function handleDeleteConfirm() {
    if (!deleteTarget) return;
    const token = getToken();
    if (!token) return;
    try {
      const resp = await fetch(`${API_BASE}/conversations/${deleteTarget}`, {
        method: 'DELETE',
        headers: { Authorization: `Bearer ${token}` },
      });
      if (resp.ok) {
        const remaining = conversations.filter((c) => c.conv_id !== deleteTarget);
        setConversations(remaining);
        if (activeConvId === deleteTarget) {
          dropPendingRetry();
          setActiveConvId(remaining.length > 0 ? remaining[0].conv_id : null);
          history.clear();
        }
      }
    } catch {
      // ignore delete errors
    }
    setDeleteTarget(null);
  }

  const handleSend = (text: string) => {
    if (!activeConvId) return;
    setCanRetry(false);
    lastSentRef.current = text;
    history.appendUser(text);
    send({ type: 'chat_message', conv_id: activeConvId, content: text });
  };

  // Resend the last message verbatim after a retryable failure — the bubble is
  // already shown, so do not append it again.
  const handleRetry = () => {
    if (!activeConvId || lastSentRef.current === null) return;
    setCanRetry(false);
    send({ type: 'chat_message', conv_id: activeConvId, content: lastSentRef.current, is_retry: true });
  };

  function handleHome() {
    navigate('manager-home');
  }

  function handleEvidenceLinkClick(target: EvidenceLinkTarget) {
    setEvidenceTarget(target);
  }

  return (
    <div className="mentor-standalone-view">
      <TopBar logoLabel="Instructor Assistant" status={status}>
        <button className="btn-secondary" onClick={handleHome}>Home</button>
      </TopBar>
      {deleteTarget && (
        <div className="modal-overlay">
          <div className="modal" role="dialog" aria-modal="true">
            <p>Delete this conversation? This cannot be undone.</p>
            <div className="modal-actions">
              <button className="btn-danger" onClick={handleDeleteConfirm}>Delete</button>
              <button className="btn-secondary" onClick={() => setDeleteTarget(null)}>Cancel</button>
            </div>
          </div>
        </div>
      )}
      {evidenceTarget && (
        <EvidenceModal
          convId={evidenceTarget.convId}
          userId={evidenceTarget.userId}
          initialTab={evidenceTarget.tab}
          quote={evidenceTarget.quote}
          onClose={() => setEvidenceTarget(null)}
        />
      )}
      <div className="mentor-standalone-body">
        <ConversationSidebar
          conversations={conversations}
          activeConvId={activeConvId}
          onSelect={handleSelect}
          onNew={handleNew}
          onRename={handleRename}
          onDelete={setDeleteTarget}
        />
        {activeConvId === null ? (
          <div className="mentor-standalone-splash">
            <h2>Instructor Assistant</h2>
            <p>Ask manager-only questions about cohort progress, course materials, objective extraction, and exercise drafts.</p>
            <button className="btn-primary" onClick={handleNew}>
              Start new conversation
            </button>
            {conversations.length > 0 && (
              <p className="mentor-standalone-splash__hint">
                Or select a conversation from the sidebar.
              </p>
            )}
          </div>
        ) : (
          <div className="mentor-standalone-chat">
            <ChatPanel
              convId={activeConvId}
              entries={history.entries}
              onSend={handleSend}
              onRetry={canRetry ? handleRetry : null}
              solo
              onEvidenceLinkClick={handleEvidenceLinkClick}
            />
          </div>
        )}
      </div>
    </div>
  );
}

import { useCallback, useEffect, useRef, useState } from 'react';
import type { ServerMessage } from '../lib/protocol';
import { useWebSocket } from '../hooks/useWebSocket';
import { useChatHistory } from '../hooks/useChatHistory';
import { getMentorStandaloneConvId, freshMentorStandaloneConvId } from '../lib/convId';
import { getToken, getUsername } from '../lib/auth';
import { navigate } from '../lib/navigate';
import { TopBar } from '../components/TopBar';
import { ChatPanel } from '../components/chat/ChatPanel';
import { ConversationSidebar } from '../components/mentor/ConversationSidebar';
import type { ConversationMeta } from '../components/mentor/ConversationSidebar';

const WS_URL = import.meta.env.VITE_WS_URL ?? `ws://${window.location.hostname}:8765/ws`;
const API_BASE = import.meta.env.VITE_API_URL ?? '';

export function MentorStandaloneView() {
  const [conversations, setConversations] = useState<ConversationMeta[]>([]);
  const [activeConvId, setActiveConvId] = useState<string | null>(null);
  const [nextIndex, setNextIndex] = useState(0);
  const [deleteTarget, setDeleteTarget] = useState<string | null>(null);

  const history = useChatHistory({ peerLabel: 'Mentor' });

  useEffect(() => {
    document.title = 'Mentor Chat';
  }, []);

  // Fetch conversation list on mount
  useEffect(() => {
    const token = getToken();
    if (!token) return;
    fetch(`${API_BASE}/conversations?kind=mentor_standalone`, {
      headers: { Authorization: `Bearer ${token}` },
    })
      .then((r) => r.json())
      .then(async (data: ConversationMeta[]) => {
        setConversations(data);
        if (data.length > 0) {
          setActiveConvId(data[0].conv_id);
        } else {
          const newId = await getMentorStandaloneConvId(0);
          setActiveConvId(newId);
          setNextIndex(1);
        }
      })
      .catch(async () => {
        const newId = await getMentorStandaloneConvId(0);
        setActiveConvId(newId);
        setNextIndex(1);
      });
  }, []);

  const handleServerMessage = useCallback((msg: ServerMessage) => {
    switch (msg.type) {
      case 'history_snapshot':
        if (msg.conv_id === activeConvId) history.seedFromHistory(msg.messages);
        break;
      case 'chat_message':
        if (msg.conv_id === activeConvId) history.appendPeer(msg.sender || 'Mentor', msg.content, msg.timestamp);
        break;
      case 'system':
        history.appendSystem(msg.content);
        break;
      case 'rate_limited':
        history.appendSystem(
          msg.reason === 'daily_cap'
            ? "You've reached your daily usage limit. Access resets at midnight UTC."
            : 'Please wait a moment before sending another message.'
        );
        break;
      case 'exercise_created': {
        history.appendSystem(`✦ Exercise created: "${msg.title}". Find it in your Exercise Library on the home screen.`);
        break;
      }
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

  // Re-join when active conversation changes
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

  function handleSelect(convId: string) {
    if (convId === activeConvId) return;
    history.clear();
    setActiveConvId(convId);
  }

  async function handleNew() {
    const newId = await freshMentorStandaloneConvId(nextIndex);
    setNextIndex((n) => n + 1);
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
    history.appendUser(text);
    send({ type: 'chat_message', conv_id: activeConvId, content: text });
  };

  return (
    <div className="mentor-standalone-view">
      <TopBar logoLabel="MIRA Mentor" status={status}>
        <button className="btn-secondary" onClick={() => navigate('user-home')}>Home</button>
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
      <div className="mentor-standalone-body">
        <ConversationSidebar
          conversations={conversations}
          activeConvId={activeConvId}
          onSelect={handleSelect}
          onNew={handleNew}
          onRename={handleRename}
          onDelete={setDeleteTarget}
        />
        <div className="mentor-standalone-chat">
          <ChatPanel
            convId={activeConvId ?? ''}
            entries={history.entries}
            onSend={handleSend}
            solo
          />
        </div>
      </div>
    </div>
  );
}

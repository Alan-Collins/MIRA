import { useCallback, useEffect, useRef, useState } from 'react';
import type { ServerMessage } from '../lib/protocol';
import { useWebSocket } from '../hooks/useWebSocket';
import { useChatHistory } from '../hooks/useChatHistory';
import { freshMentorStandaloneConvId } from '../lib/convId';
import { getToken } from '../lib/auth';
import { navigate } from '../lib/navigate';
import { TopBar } from '../components/TopBar';
import { ChatPanel } from '../components/chat/ChatPanel';
import { Tooltip } from '../components/Tooltip';
import { HelpButton } from '../components/HelpButton';
import { ConversationSidebar } from '../components/mentor/ConversationSidebar';
import type { ConversationMeta } from '../components/mentor/ConversationSidebar';
import { ReviewQueueModal } from '../components/mentor/ReviewQueueModal';
import { fetchPendingShares, startReview, type PendingShare } from '../lib/reviewQueue';
import { launchExerciseFromLink } from '../lib/exerciseLinks';
import { SPEND_LIMIT_MESSAGE, TOO_FAST_MESSAGE } from '../lib/limitMessages';
import { PanelToggle } from '../components/PanelToggle';
import { useIsPhone } from '../hooks/useIsPhone';

const PIPELINE_TOOLTIP =
  'Mentor is still reviewing your last exercise. Check back in a few minutes.';

const WS_URL = import.meta.env.VITE_WS_URL ?? `${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/ws`;
const API_BASE = import.meta.env.VITE_API_URL ?? '';

type Props = {
  initialConvId?: string | null;
};

export function MentorStandaloneView({ initialConvId }: Props = {}) {
  const [conversations, setConversations] = useState<ConversationMeta[]>([]);
  const [activeConvId, setActiveConvId] = useState<string | null>(initialConvId ?? null);
  const [nextIndex, setNextIndex] = useState(0);
  const [deleteTarget, setDeleteTarget] = useState<string | null>(null);
  const [reportTarget, setReportTarget] = useState<string | null>(null);
  const [reportTitle, setReportTitle] = useState('');
  const [reportDescription, setReportDescription] = useState('');
  const [reportError, setReportError] = useState<string | null>(null);
  const [pipelineRunning, setPipelineRunning] = useState(false);
  // Sessions queued for a deferred (batch) summary — a warning, not a gate.
  const [awaitingSummary, setAwaitingSummary] = useState(0);
  const [pendingShares, setPendingShares] = useState<PendingShare[]>([]);
  const [reviewQueueOpen, setReviewQueueOpen] = useState(false);
  // Last text sent, so a retryable failure (spend limit / connection issue) can
  // resend it verbatim without re-appending the already-shown bubble.
  const lastSentRef = useRef<string | null>(null);
  const [canRetry, setCanRetry] = useState(false);

  const history = useChatHistory({ peerLabel: 'Mentor' });

  // On phones the history sidebar and active chat are switched by a top toggle.
  const isPhone = useIsPhone();
  const [activePanel, setActivePanel] = useState<'history' | 'chat'>('chat');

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
      .then((data: ConversationMeta[]) => {
        setConversations(data);
        // No auto-selection: user sees splash screen and picks or starts a conversation
      })
      .catch(() => {
        // On fetch error, stay on splash
      });
  }, []);

  // Fetch pipeline status on mount — gate new conversations until summarization finishes
  useEffect(() => {
    const token = getToken();
    if (!token) return;
    (async () => {
      try {
        const r = await fetch(`${API_BASE}/auth/me/pipeline-status`, {
          headers: { Authorization: `Bearer ${token}` },
        });
        const data: { is_running: boolean; awaiting_summary?: number } = await r.json();
        setPipelineRunning(data.is_running);
        setAwaitingSummary(data.awaiting_summary ?? 0);
      } catch {
        // On error, default to not blocking
      }
    })();
  }, []);

  useEffect(() => {
    (async () => {
      const { items } = await fetchPendingShares();
      setPendingShares(items);
    })();
  }, []);

  const handleServerMessage = useCallback((msg: ServerMessage) => {
    switch (msg.type) {
      case 'history_snapshot':
        if (msg.conv_id === activeConvId) history.seedFromHistory(msg.messages);
        break;
      case 'chat_message':
        if (msg.conv_id === activeConvId) {
          history.appendPeer(msg.sender || 'Mentor', msg.content, msg.timestamp);
          setCanRetry(false);  // a reply arrived — the message went through
        }
        break;
      case 'chat_chunk':
        if (msg.conv_id === activeConvId) {
          if (msg.reset) history.resetPeerStream();
          else history.appendPeerDelta(msg.sender || 'Mentor', msg.delta);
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
          msg.reason === 'spend_limit' ? SPEND_LIMIT_MESSAGE : TOO_FAST_MESSAGE
        );
        // The limit resets with the period; offer a Retry that resends the same
        // message (too_fast self-resolves, so no Retry there).
        if (msg.reason === 'spend_limit') setCanRetry(true);
        break;
      case 'exercise_created': {
        history.appendSystem(
          `✦ Exercise created: "${msg.title}".`,
          { label: 'Start it now', exerciseId: msg.exercise_id },
        );
        break;
      }
      case 'conversation_title':
        // Auto-title arrived from a background pipeline — patch the sidebar entry
        // in place (no refetch). Applies regardless of the active conversation.
        setConversations((prev) =>
          prev.map((c) => (c.conv_id === msg.conv_id ? { ...c, title: msg.title } : c))
        );
        break;
      default:
        break;
    }
  }, [activeConvId, history]);

  const { status, send, onOpen } = useWebSocket(WS_URL, handleServerMessage);

  const joinHandlerRef = useRef<() => void>(() => {});
  useEffect(() => {
    joinHandlerRef.current = () => {
      if (activeConvId) {
        send({ type: 'join', conv_id: activeConvId, is_popup: false, parent_conv_id: null });
      }
    };
  });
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

  // Switching conversations clears the transcript, so a pending Retry from the
  // previous conversation no longer applies.
  const dropPendingRetry = () => {
    setCanRetry(false);
    lastSentRef.current = null;
  };

  function handleSelect(convId: string) {
    setActivePanel('chat');  // on phone, picking from History jumps to the chat
    if (convId === activeConvId) return;
    dropPendingRetry();
    history.clear();
    setActiveConvId(convId);
  }

  async function handleNew() {
    const newId = await freshMentorStandaloneConvId(nextIndex);
    setNextIndex((n) => n + 1);
    setActivePanel('chat');
    dropPendingRetry();
    history.clear();
    setActiveConvId(newId);
    setConversations((prev) => [
      { conv_id: newId, title: null, created_at: new Date().toISOString(), last_message_at: null },
      ...prev,
    ]);
  }

  async function handleStartReview(shareId: number) {
    try {
      const convId = await startReview(shareId);
      setReviewQueueOpen(false);
      setActivePanel('chat');
      dropPendingRetry();
      history.clear();
      setActiveConvId(convId);
      // Starting a review consumes exactly that share — drop it from the queue.
      setPendingShares((prev) => prev.filter((share) => share.id !== shareId));
      setConversations((prev) => [
        { conv_id: convId, title: null, created_at: new Date().toISOString(), last_message_at: null },
        ...prev.filter((conv) => conv.conv_id !== convId),
      ]);
    } catch {
      // Keep the queue open on failure so the student can retry.
    }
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

  // Starred conversations sort to the top; within each group keep the existing
  // recency order the server returned.
  function sortStarredFirst(list: ConversationMeta[]): ConversationMeta[] {
    return [...list].sort((a, b) => Number(Boolean(b.starred)) - Number(Boolean(a.starred)));
  }

  async function handleToggleStar(convId: string, starred: boolean) {
    setConversations((prev) =>
      sortStarredFirst(prev.map((c) => (c.conv_id === convId ? { ...c, starred } : c))),
    );
    const token = getToken();
    if (!token) return;
    try {
      const resp = await fetch(`${API_BASE}/conversations/${convId}/starred`, {
        method: 'PUT',
        headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
        body: JSON.stringify({ starred }),
      });
      if (!resp.ok) throw new Error(String(resp.status));
    } catch {
      // Revert on failure.
      setConversations((prev) =>
        sortStarredFirst(prev.map((c) => (c.conv_id === convId ? { ...c, starred: !starred } : c))),
      );
    }
  }

  function handleOpenReport(convId: string) {
    setReportTarget(convId);
    setReportTitle('');
    setReportDescription('');
    setReportError(null);
  }

  async function handleSendReport() {
    if (!reportTarget) return;
    const token = getToken();
    if (!token) return;
    const body: Record<string, string> = { title: reportTitle.trim() };
    if (reportDescription.trim()) body.description = reportDescription.trim();
    try {
      const resp = await fetch(`${API_BASE}/conversations/${reportTarget}/issue-reports`, {
        method: 'POST',
        headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      });
      if (!resp.ok) throw new Error(String(resp.status));
      setReportTarget(null);
    } catch {
      setReportError('Report could not be sent.');
    }
  }

  // Launch an exercise the mentor linked (chat link or the exercise_created
  // banner). On a 404 (deleted / not owned) surface a plain notice rather than
  // navigating nowhere.
  // Stable identity so the memoized message bubbles are not re-rendered by every
  // keystroke and streamed chunk in this view.
  const appendSystem = history.appendSystem;
  const handleExerciseLaunch = useCallback((exerciseId: number) => {
    void (async () => {
      const launched = await launchExerciseFromLink(exerciseId);
      if (!launched) {
        appendSystem("That exercise isn't available anymore.");
      }
    })();
  }, [appendSystem]);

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

  async function handleHome() {
    const token = getToken();
    if (token && conversations.length > 0) {
      for (const conv of conversations) {
        if (conv.conv_id === activeConvId && history.entries.length === 0) {
          try {
            await fetch(`${API_BASE}/conversations/${conv.conv_id}`, {
              method: 'DELETE',
              headers: { Authorization: `Bearer ${token}` },
            });
          } catch {
            // ignore
          }
        }
      }
    }
    navigate('user-home');
  }

  return (
    <div className="mentor-standalone-view">
      <TopBar logoLabel="MIRA Mentor" status={status}>
        <button className="btn-secondary" onClick={handleHome}>Home</button>
        <div style={{ flex: 1 }} />
        <HelpButton topicId="mentor-chat" />
      </TopBar>
      {isPhone && (
        <div className="phone-panel-bar">
          <PanelToggle
            options={[{ key: 'history', label: 'History' }, { key: 'chat', label: 'Chat' }]}
            value={activePanel}
            onChange={setActivePanel}
          />
        </div>
      )}
      {reviewQueueOpen && (
        <ReviewQueueModal
          items={pendingShares}
          startDisabled={pipelineRunning}
          startDisabledReason={pipelineRunning ? PIPELINE_TOOLTIP : undefined}
          onStartReview={(shareId) => { void handleStartReview(shareId); }}
          onClose={() => setReviewQueueOpen(false)}
        />
      )}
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
      {reportTarget && (
        <div className="modal-overlay" onClick={() => setReportTarget(null)}>
          <div className="modal" role="dialog" aria-modal="true" aria-label="Report an issue" onClick={(e) => e.stopPropagation()}>
            <div className="modal-header">
              <h3>Report an issue</h3>
            </div>
            <label className="form-field">
              <span>Title</span>
              <input
                value={reportTitle}
                onChange={(e) => { setReportTitle(e.target.value); setReportError(null); }}
                required
              />
            </label>
            <label className="form-field">
              <span>Description</span>
              <textarea
                value={reportDescription}
                onChange={(e) => setReportDescription(e.target.value)}
                rows={5}
              />
            </label>
            {reportError && <p className="alert alert--error">{reportError}</p>}
            <div className="modal-actions">
              <button className="btn-secondary" onClick={() => setReportTarget(null)}>Cancel</button>
              <button
                className="btn-primary"
                onClick={() => { void handleSendReport(); }}
                disabled={reportTitle.trim().length === 0}
              >
                Send
              </button>
            </div>
          </div>
        </div>
      )}
      <div className={`mentor-standalone-body${isPhone ? (activePanel === 'history' ? ' phone-show-history' : ' phone-show-chat') : ''}`}>
        <ConversationSidebar
          conversations={conversations}
          activeConvId={activeConvId}
          onSelect={handleSelect}
          onNew={handleNew}
          onRename={handleRename}
          onDelete={setDeleteTarget}
          onToggleStar={handleToggleStar}
          onReport={handleOpenReport}
          newButtonDisabled={pipelineRunning}
          newButtonTooltip={pipelineRunning ? PIPELINE_TOOLTIP : undefined}
          awaitingSummaryCount={awaitingSummary}
          reviewQueueCount={pendingShares.length}
          onOpenReviewQueue={() => setReviewQueueOpen(true)}
        />
        {activeConvId === null ? (
          <div className="mentor-standalone-splash">
            <h2>Mentor Chat</h2>
            <p>Chat with your AI mentor to review your progress, ask questions, or get a custom practice exercise.</p>
            {pendingShares.length > 0 && (
              <button className="btn-secondary" onClick={() => setReviewQueueOpen(true)}>
                Review queue ({pendingShares.length})
              </button>
            )}
            {pipelineRunning ? (
              <Tooltip text={PIPELINE_TOOLTIP}>
                <button className="btn-primary" disabled>
                  Start new conversation
                </button>
              </Tooltip>
            ) : (
              <button className="btn-primary" onClick={handleNew}>
                Start new conversation
              </button>
            )}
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
              onExerciseLaunch={handleExerciseLaunch}
              solo
            />
          </div>
        )}
      </div>
    </div>
  );
}

import { useEffect, useRef, useState } from 'react';
import { getToken, authedFetch } from '../../lib/auth';
import { navigate } from '../../lib/navigate';

const API_BASE = import.meta.env.VITE_API_URL ?? '';

type IssueNotification = {
  id: number;
  title: string;
  username: string;
  exercise_title?: string | null;
  read_at: string | null;
  created_at: string;
};

function authHeaders(contentType = false): HeadersInit {
  const token = getToken();
  return {
    ...(contentType ? { 'Content-Type': 'application/json' } : {}),
    ...(token ? { Authorization: `Bearer ${token}` } : {}),
  };
}

export function IssueNotificationBell() {
  const [count, setCount] = useState(0);
  const [open, setOpen] = useState(false);
  const [items, setItems] = useState<IssueNotification[]>([]);
  const rootRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    authedFetch(`${API_BASE}/manager/issue-reports/unread-count`, { headers: authHeaders() })
      .then((resp) => (resp.ok ? resp.json() as Promise<{ unread_count: number }> : null))
      .then((data) => setCount(data?.unread_count ?? 0))
      .catch(() => setCount(0));
  }, []);

  useEffect(() => {
    if (!open) return;
    const handle = (e: MouseEvent) => {
      if (rootRef.current && !rootRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    };
    document.addEventListener('mousedown', handle);
    return () => document.removeEventListener('mousedown', handle);
  }, [open]);

  async function loadUnread() {
    try {
      const resp = await authedFetch(`${API_BASE}/manager/issue-reports`, { headers: authHeaders() });
      if (!resp.ok) return;
      const reports = await resp.json() as IssueNotification[];
      setItems(reports.filter((item) => !item.read_at));
    } catch {
      setItems([]);
    }
  }

  async function dismiss(item: IssueNotification) {
    setItems((prev) => prev.filter((candidate) => candidate.id !== item.id));
    setCount((prev) => Math.max(0, prev - 1));
    try {
      await authedFetch(`${API_BASE}/manager/issue-reports/${item.id}`, {
        method: 'PATCH',
        headers: authHeaders(true),
        body: JSON.stringify({ read: true }),
      });
    } catch {
      // The issue inbox will reconcile unread state on the next load.
    }
  }

  async function toggleOpen() {
    const next = !open;
    setOpen(next);
    if (next) await loadUnread();
  }

  const hasUnread = count > 0;
  return (
    <div className="issue-notification" ref={rootRef}>
      <button
        type="button"
        className="btn-secondary sidebar-footer__btn"
        // State in words so assistive tech announces it without relying on the
        // badge or colour (WCAG 1.4.1). The numeric badge below is aria-hidden to
        // avoid a double read-out.
        aria-label={hasUnread ? `Notifications, ${count} unread` : 'Notifications, none unread'}
        aria-expanded={open}
        onClick={() => { void toggleOpen(); }}
      >
        <span
          className={`issue-notification__bell${hasUnread ? ' issue-notification__bell--active' : ''}`}
        >
          <svg
            className="sidebar-footer__icon"
            aria-hidden="true"
            width="18"
            height="18"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            strokeWidth="2"
            strokeLinecap="round"
            strokeLinejoin="round"
          >
            <path d="M18 8a6 6 0 0 0-12 0c0 7-3 9-3 9h18s-3-2-3-9" />
            <path d="M13.73 21a2 2 0 0 1-3.46 0" />
          </svg>
          {hasUnread && (
            <span className="issue-notification__badge" aria-hidden="true">
              {count > 9 ? '9+' : count}
            </span>
          )}
        </span>
        <span className="sidebar-footer__label">Notifications</span>
      </button>
      {open && (
        <div className="issue-notification__dropdown" role="menu">
          {items.length === 0 ? (
            <p className="text-muted">No unread notifications.</p>
          ) : (
            items.map((item) => (
              <div key={item.id} className="issue-notification__item">
                <button
                  type="button"
                  className="issue-notification__link"
                  onClick={() => {
                    setOpen(false);
                    navigate('issue-reports');
                  }}
                >
                  <span>{item.title}</span>
                  <small>
                    {item.username}
                    {item.exercise_title ? ` · ${item.exercise_title}` : ''}
                  </small>
                </button>
                <button
                  type="button"
                  className="btn-secondary btn-sm"
                  onClick={() => { void dismiss(item); }}
                  aria-label={`Dismiss ${item.title}`}
                >
                  Dismiss
                </button>
              </div>
            ))
          )}
        </div>
      )}
    </div>
  );
}

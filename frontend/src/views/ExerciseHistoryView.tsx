import { useCallback, useEffect, useMemo, useState } from 'react';
import { authedFetch, getUserRole, getUsername } from '../lib/auth';
import { EvidenceModal } from '../components/manager/EvidenceModal';
import { CardMenu, type CardMenuItem } from '../components/CardMenu';
import { groupByCalendarDay } from '../lib/historyGrouping';

type HistoryEntry = {
  conv_id: string;
  kind: string;
  title: string | null;
  exercise_id: number | null;
  exercise_title: string | null;
  created_at: string;
  last_message_at: string | null;
  archived: boolean;
  starred?: boolean; // absent in the manager view
  // Present only on manager search results, which span students and can include
  // sessions the ordinary filters hide.
  module_id?: number | null;
  module_title?: string | null;
  user_id?: number | null;
  username?: string | null;
  preferred_name?: string | null;
  processed?: boolean;
  is_test_run?: boolean;
};

type SearchPage = { items: HistoryEntry[]; total: number };

type ModuleOption = { id: number; title: string };

/** Manager history filters. Every field is optional to the server and ANDed. */
export type HistoryFilters = {
  convId: string;
  q: string;
  userId: number | null;
  kind: string;
  moduleId: number | 'all';
  from: string;
  to: string;
  includeUnprocessed: boolean;
};

export const NO_HISTORY_FILTERS: HistoryFilters = {
  convId: '',
  q: '',
  userId: null,
  kind: '',
  moduleId: 'all',
  from: '',
  to: '',
  includeUnprocessed: false,
};

export const HISTORY_PAGE_SIZE = 50;

/**
 * Serialize filters to the search URL.
 *
 * A session ID suppresses every other filter rather than joining them: the
 * server treats an ID as an exact lookup and ignores the rest, so sending them
 * would only suggest they still narrow the result.
 */
export function buildHistoryQuery(filters: HistoryFilters, offset: number): string {
  const params = new URLSearchParams();
  const convId = filters.convId.trim();
  if (convId) {
    params.set('conv_id', convId);
  } else {
    if (filters.q.trim()) params.set('q', filters.q.trim());
    if (filters.userId !== null) params.set('user_id', String(filters.userId));
    if (filters.kind) params.set('kind', filters.kind);
    if (filters.moduleId !== 'all') params.set('module_id', String(filters.moduleId));
    if (filters.from) params.set('from', filters.from);
    if (filters.to) params.set('to', filters.to);
    if (filters.includeUnprocessed) params.set('include_unprocessed', 'true');
  }
  params.set('limit', String(HISTORY_PAGE_SIZE));
  params.set('offset', String(offset));
  return `/manager/exercise-history?${params.toString()}`;
}

type StudentOption = {
  id: number;
  username: string;
  preferred_name: string | null;
};

const KIND_LABEL: Record<string, string> = {
  student: 'TA Office Hours',
  pair_coder: 'Pair Coding',
  broken_code: 'Broken Code',
  predict_run: 'Predict & Run',
  ai_assisted_dev: 'AI-Assisted Development',
  mentor_standalone: 'Mentor Chat',
  mentor: 'Mentor Popup',
  testout: 'Test Out',
};

function kindLabel(kind: string): string {
  return KIND_LABEL[kind] ?? kind;
}

function entryTitle(entry: HistoryEntry): string {
  return entry.title || entry.exercise_title || kindLabel(entry.kind);
}

function studentLabel(entry: HistoryEntry): string {
  return entry.preferred_name || entry.username || 'Unknown student';
}

function timeLabel(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '';
  return d.toLocaleTimeString(undefined, { hour: 'numeric', minute: '2-digit' });
}

export function ExerciseHistoryView({ routeState }: { routeState?: { convId?: string } }) {
  const isManager = getUserRole() === 'manager';
  return isManager ? (
    <ManagerExerciseHistory deepLinkConvId={routeState?.convId} />
  ) : (
    <StudentExerciseHistory />
  );
}

// ---------------------------------------------------------------------------
// Shared list rendering
// ---------------------------------------------------------------------------

function HistoryList({
  entries,
  openDays,
  onToggleDay,
  onOpen,
  onToggleStar,
  onReport,
  showStars,
  showStudent = false,
}: {
  entries: HistoryEntry[];
  openDays: Record<string, boolean>;
  onToggleDay: (key: string) => void;
  onOpen: (entry: HistoryEntry) => void;
  onToggleStar?: (entry: HistoryEntry) => void;
  onReport?: (entry: HistoryEntry) => void;
  showStars: boolean;
  showStudent?: boolean;
}) {
  const [copiedConvId, setCopiedConvId] = useState<string | null>(null);
  useEffect(() => {
    if (copiedConvId === null) return;
    const timer = window.setTimeout(() => setCopiedConvId(null), 1500);
    return () => window.clearTimeout(timer);
  }, [copiedConvId]);

  async function copySessionId(convId: string) {
    try {
      await navigator.clipboard?.writeText(convId);
    } catch {
      return;
    }
    setCopiedConvId(convId);
  }

  function menuItemsFor(entry: HistoryEntry): CardMenuItem[] {
    const items: CardMenuItem[] = [];
    if (onReport) {
      items.push({ label: 'Report a problem', onClick: () => onReport(entry) });
    }
    items.push({ label: 'Copy session ID', onClick: () => { void copySessionId(entry.conv_id); } });
    return items;
  }

  const groups = useMemo(() => groupByCalendarDay(entries), [entries]);
  if (groups.length === 0) {
    return <p className="exercise-history__empty">No completed exercises yet.</p>;
  }
  return (
    <>
      {groups.map((group, i) => {
        const isOpen = openDays[group.key] ?? i === 0;
        return (
          <section className="exercise-history__day" key={group.key}>
            <button
              className="exercise-history__day-header"
              aria-expanded={isOpen}
              onClick={() => onToggleDay(group.key)}
            >
              <span className="exercise-history__caret">{isOpen ? '▾' : '▸'}</span>
              {group.label}
              <span className="exercise-history__day-count">{group.entries.length}</span>
            </button>
            {isOpen && (
              <ul className="exercise-history__rows">
                {group.entries.map((entry) => (
                  <li className="exercise-history__row" key={entry.conv_id}>
                    <button
                      type="button"
                      className="exercise-history__open"
                      onClick={() => onOpen(entry)}
                    >
                      <span className="exercise-history__row-title">{entryTitle(entry)}</span>
                      {showStudent && (
                        <span className="exercise-history__row-student">
                          {studentLabel(entry)}
                        </span>
                      )}
                      <span className="badge badge--not-started">{kindLabel(entry.kind)}</span>
                      {entry.archived && (
                        <span className="badge badge--archived">Discarded</span>
                      )}
                      {entry.processed === false && (
                        <span className="badge badge--archived">Not summarised</span>
                      )}
                      {entry.is_test_run && <span className="badge badge--archived">Test run</span>}
                      <span className="exercise-history__row-time">
                        {copiedConvId === entry.conv_id ? 'ID copied' : timeLabel(entry.created_at)}
                      </span>
                    </button>
                    {showStars && onToggleStar && (
                      <button
                        type="button"
                        className={`exercise-history__star${entry.starred ? ' exercise-history__star--on' : ''}`}
                        aria-pressed={Boolean(entry.starred)}
                        aria-label={entry.starred ? 'Remove star' : 'Add star'}
                        onClick={() => onToggleStar(entry)}
                      >
                        {entry.starred ? '★' : '☆'}
                      </button>
                    )}
                    <CardMenu items={menuItemsFor(entry)} ariaLabel="Session actions" />
                  </li>
                ))}
              </ul>
            )}
          </section>
        );
      })}
    </>
  );
}

// ---------------------------------------------------------------------------
// Student view: own history, starring, "show only starred"
// ---------------------------------------------------------------------------

function StudentExerciseHistory() {
  const [entries, setEntries] = useState<HistoryEntry[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [onlyStarred, setOnlyStarred] = useState(false);
  const [openDays, setOpenDays] = useState<Record<string, boolean>>({});
  const [viewerConv, setViewerConv] = useState<string | null>(null);
  const [reportTarget, setReportTarget] = useState<HistoryEntry | null>(null);
  const [reportTitle, setReportTitle] = useState('');
  const [reportDescription, setReportDescription] = useState('');
  const [reportError, setReportError] = useState<string | null>(null);
  const username = getUsername() ?? '';

  useEffect(() => {
    document.title = 'Exercise History';
    authedFetch('/me/exercise-history')
      .then((r) => r.json())
      .then((data: HistoryEntry[]) => setEntries(Array.isArray(data) ? data : []))
      .catch(() => setError('Could not load your exercise history.'))
      .finally(() => setLoading(false));
  }, []);

  const toggleDay = useCallback((key: string) => {
    setOpenDays((d) => ({ ...d, [key]: !(d[key] ?? false) }));
  }, []);

  async function toggleStar(entry: HistoryEntry) {
    const next = !entry.starred;
    setEntries((list) =>
      list.map((e) => (e.conv_id === entry.conv_id ? { ...e, starred: next } : e)),
    );
    try {
      const resp = await authedFetch(`/conversations/${encodeURIComponent(entry.conv_id)}/starred`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ starred: next }),
      });
      if (!resp.ok) throw new Error(String(resp.status));
    } catch {
      // Revert on failure.
      setEntries((list) =>
        list.map((e) => (e.conv_id === entry.conv_id ? { ...e, starred: !next } : e)),
      );
    }
  }

  function openReport(entry: HistoryEntry) {
    setReportTarget(entry);
    setReportTitle('');
    setReportDescription('');
    setReportError(null);
  }

  async function sendReport() {
    if (!reportTarget) return;
    const body: Record<string, string> = { title: reportTitle.trim() };
    if (reportDescription.trim()) body.description = reportDescription.trim();
    try {
      const resp = await authedFetch(
        `/conversations/${encodeURIComponent(reportTarget.conv_id)}/issue-reports`,
        {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(body),
        },
      );
      if (!resp.ok) throw new Error(String(resp.status));
      setReportTarget(null);
    } catch {
      setReportError('Report could not be sent.');
    }
  }

  const visible = onlyStarred ? entries.filter((e) => e.starred) : entries;

  return (
    <div className="exercise-history-view">
      <div className="exercise-history-body">
        <div className="view-title-row">
          <h1>Exercise History</h1>
          <button
            className={`btn-secondary btn-sm${onlyStarred ? ' btn-secondary--active' : ''}`}
            aria-pressed={onlyStarred}
            onClick={() => setOnlyStarred((v) => !v)}
          >
            {onlyStarred ? '★ Showing starred' : '☆ Show only starred'}
          </button>
        </div>
        <p className="exercise-history-intro">
          Every exercise session you've completed. Star the ones you want to find again.
        </p>
        {loading && <p>Loading…</p>}
        {error && <div className="alert alert-error">{error}</div>}
        {!loading && !error && (
          <HistoryList
            entries={visible}
            openDays={openDays}
            onToggleDay={toggleDay}
            onOpen={(entry) => setViewerConv(entry.conv_id)}
            onToggleStar={toggleStar}
            onReport={openReport}
            showStars
          />
        )}
      </div>
      {viewerConv && (
        <EvidenceModal
          convId={viewerConv}
          userId={username}
          initialTab="transcript"
          source="self"
          onClose={() => setViewerConv(null)}
        />
      )}
      {reportTarget && (
        <div className="modal-overlay" onClick={() => setReportTarget(null)}>
          <div className="modal" role="dialog" aria-modal="true" aria-label="Report a problem" onClick={(e) => e.stopPropagation()}>
            <div className="modal-header">
              <h3>Report a problem</h3>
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
                onClick={() => { void sendReport(); }}
                disabled={reportTitle.trim().length === 0}
              >
                Send
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Manager view: multi-field search across every student, no starring
// ---------------------------------------------------------------------------

async function fetchModules(): Promise<ModuleOption[]> {
  // Modules belong to a course run, so the picker follows the run the reporting
  // view picks: the most recently started published one.
  try {
    const runsResp = await authedFetch('/courses');
    const runs = await runsResp.json();
    if (!Array.isArray(runs) || runs.length === 0) return [];
    const published = runs.filter((r: { published?: boolean }) => r.published);
    const pool = published.length > 0 ? published : runs;
    const run = [...pool].sort(
      (a: { starts_at?: string | null }, b: { starts_at?: string | null }) =>
        (b.starts_at ?? '').localeCompare(a.starts_at ?? ''),
    )[0];
    const modsResp = await authedFetch(`/courses/${run.slug}/modules`);
    const mods = await modsResp.json();
    return Array.isArray(mods) ? (mods as ModuleOption[]) : [];
  } catch {
    return [];
  }
}

function ManagerExerciseHistory({ deepLinkConvId }: { deepLinkConvId?: string }) {
  const [students, setStudents] = useState<StudentOption[]>([]);
  const [modules, setModules] = useState<ModuleOption[]>([]);
  const [query, setQuery] = useState('');
  const [selected, setSelected] = useState<StudentOption | null>(null);
  const [filters, setFilters] = useState<HistoryFilters>(
    deepLinkConvId ? { ...NO_HISTORY_FILTERS, convId: deepLinkConvId } : NO_HISTORY_FILTERS,
  );
  const [entries, setEntries] = useState<HistoryEntry[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [loadingMore, setLoadingMore] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [openDays, setOpenDays] = useState<Record<string, boolean>>({});
  const [viewer, setViewer] = useState<HistoryEntry | null>(null);

  // A session ID is a lookup: the rest of the bar is inert while one is present.
  const byId = filters.convId.trim().length > 0;

  useEffect(() => {
    document.title = 'Exercise History';
    authedFetch('/manager/users')
      .then((r) => r.json())
      .then((data: Array<StudentOption & { role: string }>) =>
        setStudents((Array.isArray(data) ? data : []).filter((u) => u.role === 'user')),
      )
      .catch(() => setError('Could not load the student list.'));
    void fetchModules().then(setModules);
  }, []);

  // Debounced so typing a title or an ID doesn't fire a request per keystroke.
  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    const timer = window.setTimeout(() => {
      authedFetch(buildHistoryQuery(filters, 0))
        .then((r) => r.json())
        .then((page: SearchPage) => {
          if (cancelled) return;
          setEntries(Array.isArray(page?.items) ? page.items : []);
          setTotal(page?.total ?? 0);
          setOpenDays({});
          setError(null);
        })
        .catch(() => {
          if (!cancelled) setError('Could not load session history.');
        })
        .finally(() => {
          if (!cancelled) setLoading(false);
        });
    }, 300);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [filters]);

  const toggleDay = useCallback((key: string) => {
    setOpenDays((d) => ({ ...d, [key]: !(d[key] ?? false) }));
  }, []);

  function patch(next: Partial<HistoryFilters>) {
    setFilters((f) => ({ ...f, ...next }));
  }

  function studentName(s: StudentOption): string {
    return s.preferred_name || s.username;
  }

  function selectStudent(student: StudentOption) {
    setSelected(student);
    setQuery('');
    patch({ userId: student.id });
  }

  function clearStudent() {
    setSelected(null);
    patch({ userId: null });
  }

  async function loadMore() {
    setLoadingMore(true);
    try {
      const resp = await authedFetch(buildHistoryQuery(filters, entries.length));
      const page = (await resp.json()) as SearchPage;
      setEntries((prev) => [...prev, ...(Array.isArray(page?.items) ? page.items : [])]);
      setTotal(page?.total ?? total);
    } catch {
      setError('Could not load more sessions.');
    } finally {
      setLoadingMore(false);
    }
  }

  const matches = query.trim()
    ? students.filter((s) => studentName(s).toLowerCase().includes(query.trim().toLowerCase()))
    : [];

  return (
    <div className="exercise-history-view">
      <div className="exercise-history-body">
        <div className="view-title-row">
          <h1>Exercise History</h1>
        </div>
        <div className="exercise-history__filters">
          <label className="exercise-history__filter">
            <span>Session ID</span>
            <input
              type="text"
              value={filters.convId}
              placeholder="Paste a session ID…"
              onChange={(e) => patch({ convId: e.target.value })}
            />
          </label>
          <label className="exercise-history__filter">
            <span>Search exercise or session title</span>
            <input
              type="text"
              value={filters.q}
              disabled={byId}
              onChange={(e) => patch({ q: e.target.value })}
            />
          </label>
          <div className="exercise-history__filter">
            <span id="history-student-label">Student</span>
            {selected ? (
              <button
                type="button"
                className="btn-secondary btn-sm"
                onClick={clearStudent}
                disabled={byId}
              >
                {studentName(selected)} ✕
              </button>
            ) : (
              <div className="exercise-history__picker">
                <input
                  type="text"
                  className="exercise-history__picker-input"
                  placeholder="Search student…"
                  value={query}
                  disabled={byId}
                  onChange={(e) => setQuery(e.target.value)}
                  aria-label="Search student"
                />
                {matches.length > 0 && (
                  <ul className="exercise-history__picker-list" role="listbox">
                    {matches.map((s) => (
                      <li key={s.id}>
                        <button
                          type="button"
                          role="option"
                          aria-selected={selected !== null && (selected as StudentOption).id === s.id}
                          onClick={() => selectStudent(s)}
                        >
                          {studentName(s)}
                        </button>
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            )}
          </div>
          <label className="exercise-history__filter">
            <span>Kind</span>
            <select
              value={filters.kind}
              disabled={byId}
              onChange={(e) => patch({ kind: e.target.value })}
            >
              <option value="">All kinds</option>
              {Object.entries(KIND_LABEL).map(([kind, label]) => (
                <option key={kind} value={kind}>
                  {label}
                </option>
              ))}
            </select>
          </label>
          <label className="exercise-history__filter">
            <span>Module</span>
            <select
              value={filters.moduleId === 'all' ? 'all' : String(filters.moduleId)}
              disabled={byId || modules.length === 0}
              onChange={(e) =>
                patch({ moduleId: e.target.value === 'all' ? 'all' : Number(e.target.value) })
              }
            >
              <option value="all">All modules</option>
              {modules.map((m) => (
                <option key={m.id} value={m.id}>
                  {m.title}
                </option>
              ))}
            </select>
          </label>
          <label className="exercise-history__filter">
            <span>From</span>
            <input
              type="date"
              value={filters.from}
              disabled={byId}
              onChange={(e) => patch({ from: e.target.value })}
            />
          </label>
          <label className="exercise-history__filter">
            <span>To</span>
            <input
              type="date"
              value={filters.to}
              disabled={byId}
              onChange={(e) => patch({ to: e.target.value })}
            />
          </label>
          <label className="exercise-history__filter exercise-history__filter--check">
            <input
              type="checkbox"
              checked={filters.includeUnprocessed}
              disabled={byId}
              onChange={(e) => patch({ includeUnprocessed: e.target.checked })}
            />
            <span>Include unprocessed and test sessions</span>
          </label>
        </div>
        <p className="exercise-history-intro">
          {byId
            ? 'Looking up one session by ID. The other filters don’t apply — a session is found whatever state it is in.'
            : filters.moduleId !== 'all'
              ? 'Filtered by module. Mentor chats and any session without an exercise have no module, so they are not shown.'
              : 'Every processed session across all students, newest first.'}
        </p>
        {error && <div className="alert alert-error">{error}</div>}
        {loading ? (
          <p>Loading…</p>
        ) : (
          <>
            <p className="text-muted">
              {entries.length} of {total} sessions
            </p>
            <HistoryList
              entries={entries}
              openDays={openDays}
              onToggleDay={toggleDay}
              onOpen={setViewer}
              showStars={false}
              showStudent
            />
            {entries.length < total && (
              <button className="btn-secondary" disabled={loadingMore} onClick={() => void loadMore()}>
                {loadingMore ? 'Loading…' : 'Load more'}
              </button>
            )}
          </>
        )}
      </div>
      {viewer && (
        <EvidenceModal
          convId={viewer.conv_id}
          userId={viewer.username ?? ''}
          initialTab="transcript"
          source="manager"
          onClose={() => setViewer(null)}
        />
      )}
    </div>
  );
}

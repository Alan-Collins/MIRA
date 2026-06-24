import { useCallback, useEffect, useMemo, useState } from 'react';
import { authedFetch, getUserRole, getUsername } from '../lib/auth';
import { navigate } from '../lib/navigate';
import { TopBar } from '../components/TopBar';
import { EvidenceModal } from '../components/manager/EvidenceModal';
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
};

type StudentOption = {
  id: number;
  username: string;
  preferred_name: string | null;
};

const KIND_LABEL: Record<string, string> = {
  student: 'TA Office Hours',
  pair_coder: 'Pair Coding',
  broken_code: 'Broken Code',
  mentor_standalone: 'Mentor Chat',
  testout: 'Test Out',
};

function kindLabel(kind: string): string {
  return KIND_LABEL[kind] ?? kind;
}

function entryTitle(entry: HistoryEntry): string {
  return entry.title || entry.exercise_title || kindLabel(entry.kind);
}

function timeLabel(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '';
  return d.toLocaleTimeString(undefined, { hour: 'numeric', minute: '2-digit' });
}

export function ExerciseHistoryView() {
  const isManager = getUserRole() === 'manager';
  return isManager ? <ManagerExerciseHistory /> : <StudentExerciseHistory />;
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
  showStars,
}: {
  entries: HistoryEntry[];
  openDays: Record<string, boolean>;
  onToggleDay: (key: string) => void;
  onOpen: (convId: string) => void;
  onToggleStar?: (entry: HistoryEntry) => void;
  showStars: boolean;
}) {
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
                      onClick={() => onOpen(entry.conv_id)}
                    >
                      <span className="exercise-history__row-title">{entryTitle(entry)}</span>
                      <span className="badge badge--not-started">{kindLabel(entry.kind)}</span>
                      {entry.archived && (
                        <span className="badge badge--archived">Discarded</span>
                      )}
                      <span className="exercise-history__row-time">{timeLabel(entry.created_at)}</span>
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

  const visible = onlyStarred ? entries.filter((e) => e.starred) : entries;

  return (
    <div className="exercise-history-view">
      <TopBar logoLabel="MIRA">
        <button className="btn-secondary" onClick={() => navigate('user-home')}>Home</button>
        <div style={{ flex: 1 }} />
        <button
          className={`btn-secondary btn-sm${onlyStarred ? ' btn-secondary--active' : ''}`}
          aria-pressed={onlyStarred}
          onClick={() => setOnlyStarred((v) => !v)}
        >
          {onlyStarred ? '★ Showing starred' : '☆ Show only starred'}
        </button>
      </TopBar>
      <div className="exercise-history-body">
        <h1>Exercise History</h1>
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
            onOpen={setViewerConv}
            onToggleStar={toggleStar}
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
    </div>
  );
}

// ---------------------------------------------------------------------------
// Manager view: searchable student picker, no starring
// ---------------------------------------------------------------------------

function ManagerExerciseHistory() {
  const [students, setStudents] = useState<StudentOption[]>([]);
  const [query, setQuery] = useState('');
  const [selected, setSelected] = useState<StudentOption | null>(null);
  const [entries, setEntries] = useState<HistoryEntry[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [openDays, setOpenDays] = useState<Record<string, boolean>>({});
  const [viewerConv, setViewerConv] = useState<string | null>(null);

  useEffect(() => {
    document.title = 'Exercise History';
    authedFetch('/manager/users')
      .then((r) => r.json())
      .then((data: Array<StudentOption & { role: string }>) =>
        setStudents((Array.isArray(data) ? data : []).filter((u) => u.role === 'user')),
      )
      .catch(() => setError('Could not load the student list.'));
  }, []);

  const toggleDay = useCallback((key: string) => {
    setOpenDays((d) => ({ ...d, [key]: !(d[key] ?? false) }));
  }, []);

  function studentName(s: StudentOption): string {
    return s.preferred_name || s.username;
  }

  function selectStudent(student: StudentOption) {
    setSelected(student);
    setQuery('');
    setOpenDays({});
    setLoading(true);
    setError(null);
    authedFetch(`/manager/students/${student.id}/exercise-history`)
      .then((r) => r.json())
      .then((data: HistoryEntry[]) => setEntries(Array.isArray(data) ? data : []))
      .catch(() => setError('Could not load this student’s history.'))
      .finally(() => setLoading(false));
  }

  const matches = query.trim()
    ? students.filter((s) => studentName(s).toLowerCase().includes(query.trim().toLowerCase()))
    : [];

  return (
    <div className="exercise-history-view">
      <TopBar logoLabel="MIRA">
        <button className="btn-secondary" onClick={() => navigate('manager-home')}>Home</button>
        <div style={{ flex: 1 }} />
        <div className="exercise-history__picker">
          <input
            type="text"
            className="exercise-history__picker-input"
            placeholder="Search student…"
            value={query}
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
                    aria-selected={selected?.id === s.id}
                    onClick={() => selectStudent(s)}
                  >
                    {studentName(s)}
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>
      </TopBar>
      <div className="exercise-history-body">
        <h1>Exercise History</h1>
        {error && <div className="alert alert-error">{error}</div>}
        {!selected ? (
          <p className="exercise-history-intro">Search for a student to view their exercise history.</p>
        ) : (
          <>
            <p className="exercise-history-intro">
              Showing <strong>{studentName(selected)}</strong>’s completed exercises.
            </p>
            {loading ? (
              <p>Loading…</p>
            ) : (
              <HistoryList
                entries={entries}
                openDays={openDays}
                onToggleDay={toggleDay}
                onOpen={setViewerConv}
                showStars={false}
              />
            )}
          </>
        )}
      </div>
      {viewerConv && selected && (
        <EvidenceModal
          convId={viewerConv}
          userId={selected.username}
          initialTab="transcript"
          source="manager"
          onClose={() => setViewerConv(null)}
        />
      )}
    </div>
  );
}

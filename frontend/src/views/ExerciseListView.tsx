import { useCallback, useEffect, useState } from 'react';
import { CardMenu, type CardMenuItem } from '../components/CardMenu';
import { getToken, getUsername } from '../lib/auth';
import { freshConvIdForPair, peekConvId, peekConvIdForPair } from '../lib/convId';
import { navigate } from '../lib/navigate';
import { launchExercise } from '../lib/launchExercise';
import { HelpButton } from '../components/HelpButton';
import { DebriefModal } from '../components/DebriefModal';
import { EvidenceModal } from '../components/manager/EvidenceModal';
import { ProgressDots, type Completion, type ProgressState } from '../components/ProgressDots';
import { ChangelogBadge, type ChangelogBadgeData } from '../components/ChangelogBadge';
import { ChangelogModal, type ChangelogEntry } from '../components/ChangelogModal';
import { clearReviewFlag, loadDebrief, type Debrief } from '../lib/debrief';
import {
  CUSTOM_SECTION_KEY,
  type ExerciseGroup,
  type ExerciseSectionGroup,
  groupExercisesBySection,
} from '../lib/exerciseGrouping';
import { loadCollapseState, saveCollapseState } from '../lib/collapseState';
import '../styles/exercise-list.css';

type Exercise = {
  id: number;
  kind: string;
  title: string;
  description: string | null;
  topics: string | null;
  ta_topics?: TaTopic[];
  persona_names: string | null;
  created_at: string;
  updated_at: string;
  mode: string | null;
  module_id?: number | null;
  allow_student_reset?: boolean;
  created_by_user_id?: string | null;
  target_user_id?: string | null;
  [key: string]: unknown;
};

type TopicState = {
  topic_uid: string;
  status: ProgressState;
  changelog?: ChangelogBadgeData | null;
};
type TaTopic = { uid: string; question: string };

type DebriefSummary = {
  needs_review: boolean;
  flagged_count: number;
  latest_event_id: number;
  show_review_badge: boolean;
};

type ListItem = {
  exercise: Exercise;
  display_title?: string;
  original_title?: string;
  manual_status?: ProgressState | null;
  pinned?: boolean;
  // The student's own claim; `completion` is the assessed verdict against the
  // manager's completion criteria. Two signals, two dots — see ProgressDots.
  state: ProgressState;
  completion?: Completion | null;
  // The session the assessed verdict came from; absent until the summarisation
  // pipeline has produced evidence for this exercise.
  latest_conv_id?: string | null;
  topic_states: TopicState[];
  archived_at: string | null;
  manager_archived: boolean;
  student_archived: boolean;
  debrief?: DebriefSummary | null;
  // Unread manager changes. Null when there is nothing unread, or when this
  // student has never worked on the exercise — a changelog they have no context
  // for is noise, and for TA office hours it would give away the question.
  changelog?: ChangelogBadgeData | null;
  // TA office hours: how many *started* topics carry an unread entry, so the
  // parent card can say "1 topic updated" rather than an "Updated" that the
  // other topics would not bear out.
  changelog_topic_count?: number;
  module_title?: string | null;
  module_position?: number | null;
  section_id?: number | null;
  section_title?: string | null;
  section_position?: number | null;
};

type StudentListResponse = {
  active: ListItem[];
  archived: ListItem[];
  /** Course-run timezone: changelog dates must match the changelog's own headings. */
  timezone?: string;
};

type ShareNotice = {
  kind: 'info' | 'error';
  text: string;
  // When set, renders an inline action (e.g. jump to the mentor chat to discuss).
  action?: { label: string; onClick: () => void };
};

type Props = {
  kind: 'ta_office_hours' | 'pair_coding' | 'broken_code' | 'predict_run' | 'ai_assisted_dev';
};

function collapseStorageKey(kind: string): string {
  return `mira:exlist-collapsed:${kind}`;
}

function displayTitle(item: ListItem): string {
  return item.display_title || item.exercise.title;
}

function safeFilename(value: string): string {
  return value.trim().toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '') || 'transcript';
}

function reportTopicsForExercise(exercise: Exercise): TaTopic[] {
  if (exercise.kind !== 'ta_office_hours') return [];
  const seen = new Set<string>();
  return (exercise.ta_topics ?? []).filter((topic): topic is TaTopic => {
    if (!topic.uid || !topic.question || seen.has(topic.uid)) return false;
    seen.add(topic.uid);
    return true;
  });
}

export function ExerciseListView({ kind }: Props) {
  const [data, setData] = useState<StudentListResponse | null>(null);
  const [archiveConfirm, setArchiveConfirm] = useState<ListItem | null>(null);
  const [restartConfirm, setRestartConfirm] = useState<ListItem | null>(null);
  const [renameTarget, setRenameTarget] = useState<ListItem | null>(null);
  const [renameValue, setRenameValue] = useState('');
  const [renameError, setRenameError] = useState<string | null>(null);
  const [reportTarget, setReportTarget] = useState<ListItem | null>(null);
  const [reportTitle, setReportTitle] = useState('');
  const [reportDescription, setReportDescription] = useState('');
  const [reportTopicUid, setReportTopicUid] = useState('');
  const [reportError, setReportError] = useState<string | null>(null);
  const [shareNotice, setShareNotice] = useState<ShareNotice | null>(null);
  const [debriefTarget, setDebriefTarget] = useState<ListItem | null>(null);
  const [summaryConvId, setSummaryConvId] = useState<string | null>(null);
  const [debriefData, setDebriefData] = useState<Debrief | null>(null);
  const [debriefMessage, setDebriefMessage] = useState<string | null>(null);
  const [changelogTarget, setChangelogTarget] = useState<ListItem | null>(null);
  const [changelogEntries, setChangelogEntries] = useState<ChangelogEntry[]>([]);
  const [changelogUnread, setChangelogUnread] = useState<number[]>([]);
  // Collapse state for the Active/Archived areas and their module rows, persisted
  // as one JSON map per kind. Defaults: Active expanded, Archived collapsed,
  // module rows expanded.
  const [collapsed, setCollapsed] = useState<Record<string, boolean>>(() => loadCollapseState(collapseStorageKey(kind)));

  const isCollapsed = useCallback(
    (subKey: string, defaultCollapsed: boolean): boolean =>
      subKey in collapsed ? collapsed[subKey] : defaultCollapsed,
    [collapsed],
  );

  const toggleCollapsed = useCallback(
    (subKey: string, defaultCollapsed: boolean) => {
      setCollapsed((prev) => {
        const current = subKey in prev ? prev[subKey] : defaultCollapsed;
        const next = { ...prev, [subKey]: !current };
        saveCollapseState(collapseStorageKey(kind), next);
        return next;
      });
    },
    [kind],
  );

  const refresh = useCallback(async () => {
    const token = getToken();
    if (!token) return;
    try {
      const r = await fetch(`/exercises/student-list?kind=${kind}`, {
        headers: { Authorization: `Bearer ${token}` },
      });
      const d = (await r.json()) as StudentListResponse;
      setData(d);
    } catch {
      setData({ active: [], archived: [], timezone: 'UTC' });
    }
  }, [kind]);

  useEffect(() => {
    void (async () => {
      await refresh();
    })();
  }, [refresh]);

  async function openItem(item: ListItem) {
    const exercise = { ...item.exercise, title: displayTitle(item), topic_states: item.topic_states };
    await launchExercise(exercise);
  }

  async function postAction(path: string) {
    const token = getToken();
    if (!token) return;
    await fetch(path, {
      method: 'POST',
      headers: { Authorization: `Bearer ${token}` },
    });
    await refresh();
  }

  async function patchStudentState(item: ListItem, body: Record<string, unknown>): Promise<Response | null> {
    const token = getToken();
    if (!token) return null;
    return fetch(`/exercises/${item.exercise.id}/student-state`, {
      method: 'PATCH',
      headers: {
        'Content-Type': 'application/json',
        Authorization: `Bearer ${token}`,
      },
      body: JSON.stringify(body),
    });
  }

  function requestRename(item: ListItem) {
    setRenameTarget(item);
    setRenameValue(displayTitle(item));
    setRenameError(null);
  }

  async function saveRename() {
    if (!renameTarget) return;
    const next = renameValue.trim();
    const original = renameTarget.original_title || renameTarget.exercise.title;
    const display_title = next && next !== original ? next : null;
    const resp = await patchStudentState(renameTarget, { display_title });
    if (!resp) return;
    if (!resp.ok) {
      try {
        const data = await resp.json() as { detail?: string };
        setRenameError(data.detail || 'Rename failed.');
      } catch {
        setRenameError('Rename failed.');
      }
      return;
    }
    setRenameTarget(null);
    await refresh();
  }

  async function setManualStatus(item: ListItem, status: ProgressState) {
    const resp = await patchStudentState(item, { manual_status: status });
    if (resp?.ok) await refresh();
  }

  async function setPinned(item: ListItem, pinned: boolean) {
    const resp = await patchStudentState(item, { pinned });
    if (resp?.ok) await refresh();
  }

  function showShareNotice(notice: ShareNotice) {
    setShareNotice(notice);
    window.setTimeout(() => setShareNotice(null), 4000);
  }

  async function shareWithMentor(item: ListItem) {
    const token = getToken();
    if (!token) return;
    const body: Record<string, string> = {};
    if (kind === 'pair_coding') {
      const mode = (item.exercise.mode as string | null) ?? 'driver';
      const convId = peekConvIdForPair(item.exercise.id, mode);
      if (convId) body.conv_id = convId;
    } else if (kind === 'broken_code' || kind === 'predict_run' || kind === 'ai_assisted_dev') {
      const convId = peekConvId(kind, { id: item.exercise.id });
      if (convId) body.conv_id = convId;
    }
    try {
      const resp = await fetch(`/exercises/${item.exercise.id}/share-with-mentor`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify(body),
      });
      if (!resp.ok) {
        showShareNotice({ kind: 'error', text: 'Could not share with your mentor.' });
        return;
      }
      showShareNotice({
        kind: 'info',
        text: 'Shared with your mentor.',
        action: { label: 'Discuss with your mentor →', onClick: () => navigate('mentor-standalone') },
      });
    } catch {
      showShareNotice({ kind: 'error', text: 'Could not share with your mentor.' });
    }
  }

  async function openDebrief(item: ListItem) {
    setDebriefTarget(item);
    setDebriefData(null);
    setDebriefMessage(null);
    const { data, message } = await loadDebrief(item.exercise.id);
    setDebriefData(data);
    setDebriefMessage(message);
  }

  async function dismissReviewFlag(item: ListItem) {
    if (await clearReviewFlag(item.exercise.id)) await refresh();
  }

  async function downloadTranscript(item: ListItem) {
    const token = getToken();
    if (!token) return;
    const resp = await fetch(`/exercises/${item.exercise.id}/student-transcript.md`, {
      headers: { Authorization: `Bearer ${token}` },
    });
    if (!resp.ok) return;
    const blob = await resp.blob();
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = `${safeFilename(displayTitle(item))}-transcript.md`;
    document.body.appendChild(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(url);
  }

  function requestReport(item: ListItem) {
    setReportTarget(item);
    setReportTitle('');
    setReportDescription('');
    setReportTopicUid('');
    setReportError(null);
  }

  async function sendReport() {
    if (!reportTarget) return;
    const token = getToken();
    if (!token) return;
    const body: Record<string, string> = { title: reportTitle.trim() };
    if (reportDescription.trim()) body.description = reportDescription.trim();
    if (reportTopicsForExercise(reportTarget.exercise).some((topic) => topic.uid === reportTopicUid)) {
      body.topic_uid = reportTopicUid;
    }
    const resp = await fetch(`/exercises/${reportTarget.exercise.id}/issue-reports`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Authorization: `Bearer ${token}`,
      },
      body: JSON.stringify(body),
    });
    if (!resp.ok) {
      setReportError('Report could not be sent.');
      return;
    }
    setReportTarget(null);
  }

  /**
   * Open the changelog and mark it read.
   *
   * Marking read on *open* rather than on close matches the kind-intro flag: a
   * student who reads it and reloads should not be re-badged. The entries stay
   * readable afterwards from the card menu — the badge is only the unread
   * signal.
   */
  async function openChangelog(item: ListItem) {
    const token = getToken();
    if (!token) return;
    setChangelogTarget(item);
    setChangelogEntries([]);
    setChangelogUnread([]);
    try {
      const resp = await fetch(`/exercises/${item.exercise.id}/changelog/student`, {
        headers: { Authorization: `Bearer ${token}` },
      });
      if (!resp.ok) return;
      const body = (await resp.json()) as {
        entries: ChangelogEntry[];
        unread_ids: number[];
      };
      setChangelogEntries(Array.isArray(body.entries) ? body.entries : []);
      setChangelogUnread(Array.isArray(body.unread_ids) ? body.unread_ids : []);
      await fetch(`/exercises/${item.exercise.id}/changelog/mark-read`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify({}),
      });
      await refresh();
    } catch {
      /* leave the modal empty rather than failing the whole list */
    }
  }

  /** The persona name a TA topic is presented under, so an entry can say which. */
  function topicLabelFor(item: ListItem): (topicUid: string) => string | null {
    const topics = item.exercise.ta_topics ?? [];
    const names = (item.exercise.persona_names ?? '').split('\n');
    return (topicUid: string) => {
      const index = topics.findIndex((topic) => topic.uid === topicUid);
      return index >= 0 ? names[index] ?? null : null;
    };
  }

  function requestRestart(item: ListItem) {
    setRestartConfirm(item);
  }

  async function confirmRestart() {
    if (!restartConfirm) return;
    const item = restartConfirm;
    setRestartConfirm(null);
    const mode = (item.exercise.mode as string | null) ?? 'driver';
    const convId = peekConvIdForPair(item.exercise.id, mode);
    if (!convId) return;
    const token = getToken();
    if (!token) return;
    const resp = await fetch(`/exercises/${item.exercise.id}/restart`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Authorization: `Bearer ${token}`,
      },
      body: JSON.stringify({ conv_id: convId }),
    });
    if (!resp.ok) return;
    await freshConvIdForPair(item.exercise.id, mode);
    await refresh();
  }

  function menuItemsFor(item: ListItem, archived: boolean): CardMenuItem[] {
    if (archived && item.manager_archived && !item.student_archived) return [];
    const archiveItem = archived
      ? { label: 'Unarchive', onClick: () => requestUnarchive(item) }
      : { label: 'Archive', onClick: () => requestArchive(item) };
    const items: CardMenuItem[] = [
      { label: item.pinned ? 'Unpin' : 'Pin', onClick: () => { void setPinned(item, !item.pinned); } },
      { label: 'Rename', onClick: () => requestRename(item) },
      { label: 'Download Transcript', onClick: () => { void downloadTranscript(item); } },
      ...(!archived && kind === 'ta_office_hours'
        ? [{ label: 'Session Debrief', onClick: () => { void openDebrief(item); } }]
        : []),
      // Explains the assessed dot: the summary of the very session that verdict
      // came from. Every kind, unlike the TA-only debrief above.
      ...(item.latest_conv_id
        ? [{ label: 'Session Summary', onClick: () => { setSummaryConvId(item.latest_conv_id!); } }]
        : []),
      {
        label: 'Set Status',
        children: [
          { label: 'Not Started', onClick: () => { void setManualStatus(item, 'not_started'); } },
          { label: 'In Progress', onClick: () => { void setManualStatus(item, 'in_progress'); } },
          { label: 'Finished', onClick: () => { void setManualStatus(item, 'finished'); } },
        ],
      },
      archiveItem,
      // Permanent access to the changelog. The badge is only the *unread*
      // signal, so once a student has read it there has to be a way back.
      { label: 'What changed', onClick: () => { void openChangelog(item); } },
      { label: 'Report a Problem', onClick: () => requestReport(item) },
    ];
    if (!archived && kind === 'pair_coding') {
      const activeItems: CardMenuItem[] = [
        { label: 'Share with my mentor', onClick: () => { void shareWithMentor(item); } },
      ];
      if (item.exercise.allow_student_reset !== false) {
        activeItems.unshift({ label: 'Restart Conversation', onClick: () => requestRestart(item) });
      }
      items.splice(4, 0, ...activeItems);
    }
    if (!archived && (kind === 'broken_code' || kind === 'predict_run' || kind === 'ai_assisted_dev')) {
      items.splice(4, 0, { label: 'Share with my mentor', onClick: () => { void shareWithMentor(item); } });
    }
    return items;
  }

  function requestArchive(item: ListItem) {
    if (kind === 'ta_office_hours' && (item.exercise.ta_topics?.length ?? 0) > 0) {
      setArchiveConfirm(item);
    } else {
      void postAction(`/exercises/${item.exercise.id}/student-archive`);
    }
  }

  function confirmArchive() {
    if (!archiveConfirm) return;
    const id = archiveConfirm.exercise.id;
    setArchiveConfirm(null);
    void postAction(`/exercises/${id}/student-archive`);
  }

  function requestUnarchive(item: ListItem) {
    void postAction(`/exercises/${item.exercise.id}/student-unarchive`);
  }

  const label = kind === 'ta_office_hours' ? 'TA Office Hours'
    : kind === 'broken_code' ? 'Broken Code'
    : kind === 'predict_run' ? 'Predict & Run'
    : kind === 'ai_assisted_dev' ? 'AI-Assisted Development'
    : 'Pair Coding';
  const activeItems = data?.active ?? [];
  const timeZone = data?.timezone ?? 'UTC';
  const archivedItems = data?.archived ?? [];
  const reportTopics = reportTarget ? reportTopicsForExercise(reportTarget.exercise) : [];

  function renderCard(item: ListItem, archived: boolean) {
    const title = displayTitle(item);
    const menuItems = menuItemsFor(item, archived);
    const badges = [
      archived && <span key="archived" className="badge badge--archived">Archived</span>,
      archived && item.manager_archived && (
        <span key="course-archived" className="exercise-badge--course-archived">
          Course archived
        </span>
      ),
      !archived && item.debrief?.show_review_badge && (
        <span key="debrief" className="exercise-badge--debrief-group">
          <button
            type="button"
            className="exercise-badge--debrief"
            onClick={(e) => {
              e.stopPropagation();
              void openDebrief(item);
            }}
          >
            Review suggested
          </button>
          <button
            type="button"
            className="exercise-badge--debrief-dismiss"
            aria-label={`Dismiss review flag for ${title}`}
            title="Dismiss"
            onClick={(e) => {
              e.stopPropagation();
              void dismissReviewFlag(item);
            }}
          >
            ✕
          </button>
        </span>
      ),
      !archived && item.changelog && (
        <ChangelogBadge
          key="changelog"
          badge={item.changelog}
          timeZone={timeZone}
          label={title}
          topicCount={item.changelog_topic_count}
          onClick={() => { void openChangelog(item); }}
        />
      ),
      item.exercise.created_by_user_id && (
        <span key="custom" className="exercise-badge--custom">✦ Custom</span>
      ),
      kind === 'pair_coding' && item.exercise.mode === 'driver' && (
        <span key="mode" className="exercise-badge--mode">you code</span>
      ),
      kind === 'pair_coding' && item.exercise.mode === 'navigator' && (
        <span key="mode" className="exercise-badge--mode">you guide</span>
      ),
    ].filter(Boolean);
    return (
      <div
        key={item.exercise.id}
        className={`card card--${archived ? 'archived' : 'active'}${item.pinned ? ' card--pinned' : ''}`}
        role="button"
        onClick={() => openItem(item)}
      >
        <div className="card__title-row">
          <h3>{title}</h3>
          <ProgressDots state={item.state} completion={item.completion} />
          <CardMenu items={menuItems} ariaLabel={`Open menu for ${title}`} />
        </div>
        {/* Notices get their own line: crowded onto the title row they displaced
            the progress dots, whose position has to be identical on every card
            for the grid to be scannable. */}
        {badges.length > 0 && <div className="card__badge-row">{badges}</div>}
      </div>
    );
  }

  function renderModuleGroup(area: 'active' | 'archived', group: ExerciseGroup<ListItem>) {
    const subKey = `${area}:${group.key}`;
    const groupCollapsed = isCollapsed(subKey, false);
    return (
      <div className="exercise-list-view__module" key={group.key}>
        <button
          type="button"
          className="exercise-list-view__module-toggle"
          onClick={() => toggleCollapsed(subKey, false)}
          aria-expanded={!groupCollapsed}
        >
          <span aria-hidden="true">{groupCollapsed ? '▸' : '▾'}</span>
          {group.title} ({group.items.length})
        </button>
        {!groupCollapsed && (
          <div className="card-grid">
            {group.items.map((item) => renderCard(item, area === 'archived'))}
          </div>
        )}
      </div>
    );
  }

  function renderCourseSection(area: 'active' | 'archived', group: ExerciseSectionGroup<ListItem>) {
    // The "Custom Exercises" section holds a single synthetic module group; render it
    // flat (module groups only) so it does not get a redundant double header.
    if (group.key === CUSTOM_SECTION_KEY) {
      return group.modules.map((module) => renderModuleGroup(area, module));
    }
    const subKey = `${area}:${group.key}`;
    const sectionCollapsed = isCollapsed(subKey, false);
    const count = group.modules.reduce((sum, m) => sum + m.items.length, 0);
    return (
      <div className="exercise-list-view__course-section" key={group.key}>
        <button
          type="button"
          className="exercise-list-view__course-section-toggle"
          onClick={() => toggleCollapsed(subKey, false)}
          aria-expanded={!sectionCollapsed}
        >
          <span aria-hidden="true">{sectionCollapsed ? '▸' : '▾'}</span>
          {group.title} ({count})
        </button>
        {!sectionCollapsed &&
          group.modules.map((module) => renderModuleGroup(area, module))}
      </div>
    );
  }

  function renderArea(area: 'active' | 'archived', items: ListItem[], defaultCollapsed: boolean) {
    if (items.length === 0) return null;
    const areaCollapsed = isCollapsed(area, defaultCollapsed);
    const sections = groupExercisesBySection(items);
    return (
      <section className="exercise-list-view__section" aria-label={`${area} exercises`}>
        <div className="exercise-list-view__section-divider">
          <button
            type="button"
            className="exercise-list-view__section-toggle"
            onClick={() => toggleCollapsed(area, defaultCollapsed)}
            aria-expanded={!areaCollapsed}
          >
            <span aria-hidden="true">{areaCollapsed ? '▸' : '▾'}</span>
            {area === 'active' ? 'Active' : 'Archived'} ({items.length})
          </button>
        </div>
        {!areaCollapsed && sections.map((section) => renderCourseSection(area, section))}
      </section>
    );
  }

  return (
    <div className="exercise-list-view">
      <header className="exercise-list-view__header">
        <h2>{label}</h2>
        <div style={{ flex: 1 }} />
        <HelpButton topicId="exercise-library" />
      </header>
      <main className="exercise-list-view__main">
        {shareNotice && (
          <p className={`alert alert--${shareNotice.kind}`}>
            {shareNotice.text}
            {shareNotice.action && (
              <>
                {' '}
                <button
                  className="alert__action-link"
                  onClick={shareNotice.action.onClick}
                >
                  {shareNotice.action.label}
                </button>
              </>
            )}
          </p>
        )}
        {data === null && <p className="text-muted">Loading…</p>}
        {data !== null && activeItems.length === 0 && archivedItems.length === 0 && (
          <p className="text-muted">No exercises are currently active.</p>
        )}
        {renderArea('active', activeItems, false)}
        {renderArea('archived', archivedItems, true)}
      </main>

      {archiveConfirm && (
        <div className="modal-overlay" onClick={() => setArchiveConfirm(null)}>
          <div className="modal" role="dialog" aria-modal="true" onClick={(e) => e.stopPropagation()}>
            <p>
              Archive all {archiveConfirm.exercise.ta_topics?.length ?? 0} topics in
              "{displayTitle(archiveConfirm)}"? They will move to your Archived
              section. You can unarchive at any time.
            </p>
            <div className="modal-actions">
              <button className="btn-secondary" onClick={() => setArchiveConfirm(null)}>
                Cancel
              </button>
              <button className="btn-primary" onClick={confirmArchive}>
                Archive
              </button>
            </div>
          </div>
        </div>
      )}

      {changelogTarget && (
        <ChangelogModal
          title={displayTitle(changelogTarget)}
          entries={changelogEntries}
          unreadIds={changelogUnread}
          timeZone={timeZone}
          topicLabel={topicLabelFor(changelogTarget)}
          onClose={() => setChangelogTarget(null)}
        />
      )}
      {restartConfirm && (
        <div className="modal-overlay" onClick={() => setRestartConfirm(null)}>
          <div className="modal" role="dialog" aria-modal="true" onClick={(e) => e.stopPropagation()}>
            <p>Archive the current conversation and start fresh?</p>
            <div className="modal-actions">
              <button className="btn-secondary" onClick={() => setRestartConfirm(null)}>
                Cancel
              </button>
              <button className="btn-primary" onClick={() => { void confirmRestart(); }}>
                Restart
              </button>
            </div>
          </div>
        </div>
      )}

      {renameTarget && (
        <div className="modal-overlay" onClick={() => setRenameTarget(null)}>
          <div className="modal" role="dialog" aria-modal="true" onClick={(e) => e.stopPropagation()}>
            <div className="modal-header">
              <h3>Rename Exercise</h3>
            </div>
            <label className="form-field">
              <span>Exercise name</span>
              <input
                value={renameValue}
                onChange={(e) => {
                  setRenameValue(e.target.value);
                  setRenameError(null);
                }}
                autoFocus
              />
            </label>
            {renameError && <p className="alert alert--error">{renameError}</p>}
            <div className="modal-actions">
              <button className="btn-secondary" onClick={() => setRenameTarget(null)}>
                Cancel
              </button>
              <button className="btn-primary" onClick={() => { void saveRename(); }}>
                Save
              </button>
            </div>
          </div>
        </div>
      )}

      {debriefTarget && (
        <DebriefModal
          debrief={debriefData}
          message={debriefMessage}
          onClose={() => setDebriefTarget(null)}
          onClear={
            debriefTarget.debrief?.show_review_badge
              ? () => {
                  const target = debriefTarget;
                  setDebriefTarget(null);
                  void dismissReviewFlag(target);
                }
              : undefined
          }
        />
      )}

      {summaryConvId && (
        <EvidenceModal
          convId={summaryConvId}
          userId={getUsername() ?? ''}
          initialTab="summary"
          source="self"
          onClose={() => setSummaryConvId(null)}
        />
      )}

      {reportTarget && (
        <div className="modal-overlay" onClick={() => setReportTarget(null)}>
          <div className="modal" role="dialog" aria-modal="true" onClick={(e) => e.stopPropagation()}>
            <div className="modal-header">
              <h3>Report a Problem</h3>
            </div>
            <label className="form-field">
              <span>Title</span>
              <input
                value={reportTitle}
                onChange={(e) => {
                  setReportTitle(e.target.value);
                  setReportError(null);
                }}
                required
              />
            </label>
            {reportTopics.length > 0 && (
              <label className="form-field">
                <span>Topic</span>
                <select
                  value={reportTopicUid}
                  onChange={(e) => setReportTopicUid(e.target.value)}
                >
                  <option value="">General exercise</option>
                  {reportTopics.map((topic) => (
                    <option key={topic.uid} value={topic.uid}>
                      {topic.question}
                    </option>
                  ))}
                </select>
              </label>
            )}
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
              <button className="btn-secondary" onClick={() => setReportTarget(null)}>
                Cancel
              </button>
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

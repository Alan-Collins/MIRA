import { useCallback, useEffect, useState } from 'react';
import { getToken, authedFetch } from '../lib/auth';
import { isTourActive } from '../tour/tourState';
import { navigate } from '../lib/navigate';
import { createTestoutConvId } from '../lib/convId';
import { launchExerciseById } from '../lib/launchExercise';
import { loadCollapseState, saveCollapseState } from '../lib/collapseState';
import { HelpButton } from '../components/HelpButton';
import { ProgressDots, type Completion, type ProgressState } from '../components/ProgressDots';

const API_BASE = import.meta.env.VITE_API_URL ?? '';

// Module collapse state persists per course-level module slug (not per user),
// mirroring the exercise list. Sections default to collapsed until expanded.
const COLLAPSE_KEY = 'mira:objectives-collapsed';

export type TargetingExercise = {
  exercise_id: number;
  title: string;
  kind: string;
  // "Has the student ever opened it" — kept because the backend orders
  // objectives by it. Never render it as completion: the two dots below are the
  // progress signals, and they are the same pair the exercise cards show.
  student_completed: boolean;
  state?: ProgressState;
  completion?: Completion | null;
};

export type CriterionItem = {
  label: string;
  position: number;
  student_state: string;
  pending_unassisted?: boolean;
};

export type ObjectiveItem = {
  objective: { slug: string; label: string; description: string | null };
  objective_id: number;
  student_state: string;
  can_test_out: boolean;
  opted_out: boolean;
  language: string | null;
  targeting_exercises: TargetingExercise[];
  criteria?: CriterionItem[];
};

export type ModuleSection = {
  module: { id: number; slug: string; title: string } | null;
  objectives: ObjectiveItem[];
};

export type SectionGroup = {
  section: { id: number; slug: string; title: string } | null;
  modules: ModuleSection[];
};

export type ObjectivesResponse = {
  course_run: { slug: string; title: string } | null;
  optout_enabled: boolean;
  sections: SectionGroup[];
};

const STATE_LABEL: Record<string, string> = {
  mastered: 'Mastered',
  partial: 'In progress',
  struggling: 'Needs work',
  misconception: 'Needs work',
  untouched: 'Not started',
  // An objective reads `not_observed` when its criteria were targeted but every
  // event was inconclusive, and `untouched` when there is no evidence row at all.
  // Real states, but not a distinction a student can act on — both are "you
  // haven't shown me this yet", so the badge says the same thing for both. The
  // criteria breakdown below keeps them apart.
  not_observed: 'Not started',
};

// Per-criterion states use the same vocabulary, but there `not_observed` is the
// one that carries meaning (a criterion has no `untouched`), so it keeps its own
// label. Declared after the spread so it wins.
const CRITERION_STATE_LABEL: Record<string, string> = {
  ...STATE_LABEL,
  not_observed: 'Not observed',
};

function stateClass(state: string): string {
  if (state === 'mastered') return 'badge--finished';
  if (state === 'partial') return 'badge--in-progress';
  if (state === 'misconception' || state === 'struggling') return 'badge--draft';
  return 'badge--not-started';
}

export function ObjectivesView() {
  const [data, setData] = useState<ObjectivesResponse | null>(null);
  const [loading, setLoading] = useState(() => Boolean(getToken()) || isTourActive());
  const [error, setError] = useState<string | null>(null);
  // Per-module collapse map ({ [sectionKey]: collapsed }); absent ⇒ collapsed.
  const [collapsed, setCollapsed] = useState<Record<string, boolean>>(() => loadCollapseState(COLLAPSE_KEY));
  // Per-objective criterion-breakdown expansion, keyed by objective slug.
  const [criteriaOpen, setCriteriaOpen] = useState<Record<string, boolean>>({});
  const [launching, setLaunching] = useState<number | null>(null);
  const [exercisePrompt, setExercisePrompt] = useState<TargetingExercise | null>(null);
  const [goingToExercise, setGoingToExercise] = useState(false);
  // During the guided tour every module and criterion is forced open so the step
  // that spotlights an objective card isn't pointing at collapsed, invisible content.
  const tour = isTourActive();

  const load = useCallback(async (initial: boolean) => {
    try {
      const r = await authedFetch(`${API_BASE}/me/objectives`);
      const d: ObjectivesResponse = await r.json();
      setData(d);
    } catch {
      setError('Could not load your objectives.');
    } finally {
      if (initial) setLoading(false);
    }
  }, []);

  useEffect(() => {
    document.title = 'My Skills';
    if (!getToken() && !isTourActive()) return;
    void (async () => {
      await load(true);
    })();
  }, [load]);

  const optoutEnabled = data?.optout_enabled ?? false;

  async function handleTestOut(item: ObjectiveItem) {
    setLaunching(item.objective_id);
    try {
      const convId = await createTestoutConvId(item.objective_id);
      navigate('testout', { convId, objectiveLabel: item.objective.label, language: item.language });
    } catch {
      setError('Could not start the test-out session. Please try again.');
      setLaunching(null);
    }
  }

  async function confirmGoToExercise() {
    if (!exercisePrompt) return;
    setGoingToExercise(true);
    try {
      const launched = await launchExerciseById(exercisePrompt.exercise_id, exercisePrompt.kind);
      if (!launched) {
        setError('Could not open that exercise. It may no longer be available to you.');
      }
    } finally {
      setGoingToExercise(false);
      setExercisePrompt(null);
    }
  }

  async function toggleObjectiveOptout(item: ObjectiveItem) {
    const method = item.opted_out ? 'DELETE' : 'POST';
    await authedFetch(`${API_BASE}/me/objectives/${item.objective_id}/optout`, { method });
    await load(false);
  }

  async function toggleModuleOptout(moduleId: number, allOptedOut: boolean) {
    const method = allOptedOut ? 'DELETE' : 'POST';
    await authedFetch(`${API_BASE}/me/modules/${moduleId}/optout`, { method });
    await load(false);
  }

  function moduleKey(s: ModuleSection, i: number): string {
    return s.module?.slug ?? `__general_${i}`;
  }

  function courseSectionKey(g: SectionGroup, i: number): string {
    return `sec:${g.section?.slug ?? `__general_${i}`}`;
  }

  function isOpen(key: string): boolean {
    if (tour) return true; // tour: keep every module expanded
    // Module rows: absent from the map ⇒ collapsed (default on first ever visit).
    return collapsed[key] === false;
  }

  function isSectionOpen(key: string): boolean {
    if (tour) return true; // tour: keep every section expanded
    // Course sections default to expanded (absent or false ⇒ open) so a student
    // sees the section headers and collapses the ones they want to hide.
    return collapsed[key] !== true;
  }

  function persistCollapsed(next: Record<string, boolean>) {
    saveCollapseState(COLLAPSE_KEY, next);
    setCollapsed(next);
  }

  function toggleSection(key: string) {
    const current = collapsed[key] ?? true;
    persistCollapsed({ ...collapsed, [key]: !current });
  }

  function toggleCourseSection(key: string) {
    const current = collapsed[key] ?? false;
    persistCollapsed({ ...collapsed, [key]: !current });
  }

  function setAllSections(sectionsCollapsed: boolean) {
    // Drive both levels so "Expand all" reveals objectives and "Collapse all" hides them.
    const next = { ...collapsed };
    data?.sections?.forEach((g, i) => {
      next[courseSectionKey(g, i)] = sectionsCollapsed;
      g.modules.forEach((m, mi) => { next[moduleKey(m, mi)] = sectionsCollapsed; });
    });
    persistCollapsed(next);
  }

  return (
    <div className="objectives-view">
      <div className="objectives-body">
        <div className="view-title-row">
          <h1>My Skills</h1>
          <HelpButton topicId="my-skills" />
        </div>
        <p className="objectives-intro">
          Track what you've mastered and what's left to practise. If you already know a topic,
          you can <strong>test out</strong> of it in a short assessment
          {optoutEnabled && <> — or <strong>opt out</strong> of objectives you don't want to review</>}.
        </p>

        {loading && <p>Loading…</p>}
        {error && <div className="alert alert-error">{error}</div>}
        {!loading && !error && (!data || !data.course_run) && (
          <p>No course objectives are available yet.</p>
        )}

        {data && data.sections && data.sections.length > 0 && (
          <div className="objectives-controls">
            <button className="btn-secondary btn-sm" onClick={() => setAllSections(false)}>Expand all</button>
            <button className="btn-secondary btn-sm" onClick={() => setAllSections(true)}>Collapse all</button>
          </div>
        )}

        {data?.sections?.map((group, gi) => {
          const csKey = courseSectionKey(group, gi);
          const csOpen = isSectionOpen(csKey);
          const count = group.modules.reduce((sum, m) => sum + m.objectives.length, 0);
          const renderModule = (section: ModuleSection, i: number) => {
          const key = moduleKey(section, i);
          const open = isOpen(key);
          const moduleId = section.module?.id;
          const allOptedOut = section.objectives.length > 0 && section.objectives.every((o) => o.opted_out);
          return (
            <section className="objectives-module" key={key}>
              <div className="objectives-module__bar">
                <button
                  className="objectives-module__header"
                  aria-expanded={open}
                  onClick={() => toggleSection(key)}
                >
                  <span className="objectives-module__caret">{open ? '▾' : '▸'}</span>
                  {section.module?.title ?? 'General'}
                  <span className="objectives-module__count">{section.objectives.length}</span>
                </button>
                {optoutEnabled && moduleId !== undefined && (
                  <button
                    className="btn-secondary btn-sm objectives-module__optout"
                    onClick={() => toggleModuleOptout(moduleId, allOptedOut)}
                  >
                    {allOptedOut ? 'Undo opt out' : 'Opt out of module'}
                  </button>
                )}
              </div>
              {open && (
                <ul className="objectives-list">
                  {section.objectives.map((item) => {
                    const critOpen = tour || Boolean(criteriaOpen[item.objective.slug]);
                    return (
                    <li
                      className={`objective-card${item.opted_out ? ' objective-card--opted-out' : ''}`}
                      key={item.objective.slug}
                      data-tour-id={`objective-${item.objective.slug}`}
                    >
                      <div className="objective-card__head">
                        <div>
                          <div className="objective-card__label">{item.objective.label}</div>
                          {item.objective.description && (
                            <div className="objective-card__desc">{item.objective.description}</div>
                          )}
                        </div>
                        <span className={`badge ${item.opted_out ? 'badge--archived' : stateClass(item.student_state)}`}>
                          {item.opted_out ? 'Opted out' : (STATE_LABEL[item.student_state] ?? item.student_state)}
                        </span>
                      </div>
                      {item.targeting_exercises.length > 0 && (
                        <ul className="objective-card__exercises">
                          {item.targeting_exercises.map((ex) => (
                            <li key={ex.exercise_id}>
                              <ProgressDots
                                state={ex.state ?? 'not_started'}
                                completion={ex.completion}
                              />
                              <button
                                type="button"
                                className="objective-card__exercise-link"
                                onClick={() => setExercisePrompt(ex)}
                              >
                                {ex.title}
                              </button>
                            </li>
                          ))}
                        </ul>
                      )}
                      {item.criteria && item.criteria.length > 0 && (
                        <div className="objective-card__criteria">
                          <button
                            type="button"
                            className="objective-card__criteria-toggle"
                            aria-expanded={critOpen}
                            onClick={() =>
                              setCriteriaOpen((c) => ({ ...c, [item.objective.slug]: !c[item.objective.slug] }))
                            }
                          >
                            <span aria-hidden="true">{critOpen ? '▾' : '▸'}</span>{' '}
                            {item.criteria.length} criteria
                          </button>
                          {critOpen && (
                            <ul className="objective-card__criteria-list">
                              {[...item.criteria]
                                .sort((a, b) => a.position - b.position)
                                .map((c) => (
                                  <li key={c.label}>
                                    <span className="objective-card__criterion-label">
                                      {c.label}
                                      {c.pending_unassisted && (
                                        <span className="objective-card__criterion-hint">
                                          Shown with help — demonstrate it without help to master
                                        </span>
                                      )}
                                    </span>
                                    <span className={`badge ${stateClass(c.student_state)}`}>
                                      {CRITERION_STATE_LABEL[c.student_state] ?? c.student_state}
                                    </span>
                                  </li>
                                ))}
                            </ul>
                          )}
                        </div>
                      )}
                      <div className="objective-card__actions">
                        {!item.opted_out && item.can_test_out && (
                          <button
                            className="btn-secondary btn-sm"
                            disabled={launching === item.objective_id}
                            onClick={() => handleTestOut(item)}
                          >
                            {launching === item.objective_id ? 'Starting…' : 'Test out'}
                          </button>
                        )}
                        {optoutEnabled && (
                          <button className="btn-secondary btn-sm objective-card__optout" onClick={() => toggleObjectiveOptout(item)}>
                            {item.opted_out ? 'Undo opt out' : 'Opt out'}
                          </button>
                        )}
                      </div>
                    </li>
                    );
                  })}
                </ul>
              )}
            </section>
          );
          };
          if (!group.section) {
            return <div key={csKey}>{group.modules.map(renderModule)}</div>;
          }
          return (
            <section className="objectives-section" key={csKey}>
              <button
                className="objectives-section__header"
                aria-expanded={csOpen}
                onClick={() => toggleCourseSection(csKey)}
              >
                <span className="objectives-section__caret">{csOpen ? '▾' : '▸'}</span>
                {group.section.title}
                <span className="objectives-section__count">{count}</span>
              </button>
              {csOpen && group.modules.map(renderModule)}
            </section>
          );
        })}
      </div>

      {exercisePrompt && (
        <div className="modal-overlay" onClick={() => setExercisePrompt(null)}>
          <div className="modal" role="dialog" aria-modal="true" onClick={(e) => e.stopPropagation()}>
            <p>Do you want to go to <strong>{exercisePrompt.title}</strong> now?</p>
            <div className="modal-actions">
              <button className="btn-secondary" onClick={() => setExercisePrompt(null)} disabled={goingToExercise}>
                No
              </button>
              <button className="btn-primary" onClick={() => { void confirmGoToExercise(); }} disabled={goingToExercise}>
                {goingToExercise ? 'Opening…' : 'Yes'}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

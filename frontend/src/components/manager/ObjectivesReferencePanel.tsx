import { useMemo, useState } from 'react';
import { ResizeHandle } from '../ResizeHandle';
import { TargetingIndicator } from '../TargetingIndicator';
import { VerbBadge } from '../VerbBadge';
import { Tooltip } from '../Tooltip';
import {
  criterionState,
  objectiveTargetingState,
  type UntargetedCriterion,
} from '../../lib/criterionTargeting';
import { objectivesToMarkdown, type MarkdownObjective } from '../../lib/objectiveMarkdown';
import { criterionKindFit } from '../../lib/verbFit';
import { LITERAL_VERB, VERB_OPTIONS, normalizeVerb, verbShortLabel } from '../../lib/verbs';

// A read-only view of the selected module's approved objectives and mastery criteria,
// docked beside the exercise list.
//
// It exists because the exercise *kind* is chosen by tab, before any form opens — so the
// moment an author decides "what shape of exercise should target this gap?" is exactly the
// moment no objective is on screen. Reaching the same information in Course Configuration
// costs five clicks and shows one objective's criteria at a time. This panel answers the
// question in place: which criteria are still untargeted, what verb each one carries, and
// which of them the currently selected tab could not grade even if it targeted them.
//
// Read-only on purpose. Targeting is *selected* in the form's ObjectivePicker; duplicating
// checkboxes here would give an author two places to express the same intent.

export type PanelCriterion = {
  criterion_uid: string;
  label: string;
  position?: number;
  verb?: string | null;
};

export type PanelObjective = {
  slug: string;
  label: string;
  description?: string | null;
  covered: boolean;
  practice_excluded: boolean;
  criteria?: PanelCriterion[];
  untargeted_criteria?: UntargetedCriterion[];
  targeting_exercises?: Array<{ id: number; title: string; kind: string }>;
};

type Props = {
  /** The module the exercise list is filtered to; null when none is selected. */
  moduleTitle: string | null;
  objectives: PanelObjective[];
  /** Active tab, so criteria it can never grade can be flagged. */
  activeKind: string;
  activeKindLabel: string;
  /** Pair-coding mode, known only while a form is open; null suppresses the mode rule. */
  activeMode: string | null;
  open: boolean;
  onToggleOpen: () => void;
  width: number;
  onResize: (delta: number) => void;
  onResizeStart: () => void;
};

const ALL_VERBS = 'all';

export function ObjectivesReferencePanel({
  moduleTitle,
  objectives,
  activeKind,
  activeKindLabel,
  activeMode,
  open,
  onToggleOpen,
  width,
  onResize,
  onResizeStart,
}: Props) {
  const [gapsOnly, setGapsOnly] = useState(false);
  const [verbFilter, setVerbFilter] = useState<string>(ALL_VERBS);
  // Off by default: exercise titles are long enough to bury the criteria they annotate.
  const [showExercises, setShowExercises] = useState(false);
  // Excluding an objective from practice *is* the decision not to build an exercise
  // for it — because MIRA cannot host it (an interactive terminal, say), or because
  // it is a reach objective that only needs indexed material for the mentor to draw
  // on. Either way it is out of scope for this view, so it is hidden until asked for.
  const [showExcluded, setShowExcluded] = useState(false);
  const [collapsed, setCollapsed] = useState<Record<string, boolean>>({});
  const [copied, setCopied] = useState(false);

  // Criteria sorted and annotated once, so filtering and the summary agree.
  const rows = useMemo(
    () =>
      objectives.map((obj) => {
        const criteria = [...(obj.criteria ?? [])].sort(
          (a, b) => (a.position ?? 0) - (b.position ?? 0),
        );
        return {
          obj,
          state: objectiveTargetingState(
            obj.covered,
            obj.untargeted_criteria,
            criteria.length,
            obj.practice_excluded,
          ),
          criteria: criteria.map((c) => ({
            criterion: c,
            state: criterionState(
              obj.covered,
              obj.untargeted_criteria,
              c.criterion_uid,
              obj.practice_excluded,
            ),
            fit: criterionKindFit(activeKind, activeMode, c.verb),
          })),
        };
      }),
    [objectives, activeKind, activeMode],
  );

  // Counted over the unfiltered set and excluding practice-excluded objectives, which are
  // *meant* to have nothing targeting them — folding them in would report a false gap.
  const summary = useMemo(() => {
    let total = 0;
    let targeted = 0;
    for (const row of rows) {
      if (row.obj.practice_excluded) continue;
      for (const c of row.criteria) {
        total += 1;
        if (c.state === 'targeted') targeted += 1;
      }
    }
    return { total, targeted };
  }, [rows]);

  const excludedCount = useMemo(
    () => rows.filter((row) => row.obj.practice_excluded).length,
    [rows],
  );

  const visible = useMemo(
    () =>
      rows
        // Out of scope by default; and never a gap even when shown, since an
        // excluded objective is *meant* to have no exercise targeting it.
        .filter((row) => !row.obj.practice_excluded || (showExcluded && !gapsOnly))
        .map((row) => ({
          ...row,
          criteria: row.criteria.filter(
            (c) =>
              (!gapsOnly || c.state !== 'targeted') &&
              (verbFilter === ALL_VERBS || normalizeVerb(c.criterion.verb) === verbFilter),
          ),
        }))
        .filter((row) => {
          if (row.criteria.length > 0) return true;
          // An objective with no criteria at all is still a gap worth showing, but only
          // when no verb filter is active — it has no verb to match.
          if ((row.obj.criteria ?? []).length > 0) return false;
          if (verbFilter !== ALL_VERBS) return false;
          return !gapsOnly || (row.state !== 'targeted' && row.state !== 'excluded');
        }),
    [rows, gapsOnly, verbFilter, showExcluded],
  );

  // Built from the same `visible` list the panel renders, so the copy is exactly
  // what is on screen — every filter, and the exercise toggle, carried through.
  const markdownObjectives = useMemo<MarkdownObjective[]>(
    () =>
      visible.map((row) => ({
        label: row.obj.label,
        // The rolled-up state comes from the objective's whole criterion set, not
        // the filtered view, so filtering never changes what an objective claims.
        state: row.state,
        criteria: row.criteria.map((c) => ({
          label: c.criterion.label,
          verb: c.criterion.verb,
          state: c.state,
        })),
        exercises: showExercises
          ? (row.obj.targeting_exercises ?? []).map((e) => e.title)
          : undefined,
      })),
    [visible, showExercises],
  );

  async function copyMarkdown() {
    try {
      await navigator.clipboard?.writeText(
        objectivesToMarkdown(moduleTitle ?? 'Objectives', markdownObjectives),
      );
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    } catch {
      // Clipboard blocked (permissions, insecure context) — leave the label unchanged
      // rather than claiming a copy that did not happen.
    }
  }

  if (!open) {
    return (
      <aside className="objectives-ref objectives-ref--collapsed" aria-label="Objectives reference">
        <button
          type="button"
          className="objectives-ref__rail"
          aria-expanded={false}
          onClick={onToggleOpen}
          title="Show the selected module's objectives and mastery criteria"
        >
          Objectives
        </button>
      </aside>
    );
  }

  return (
    <>
      <ResizeHandle direction="horizontal" onResize={onResize} onDragStart={onResizeStart} />
      <aside
        className="objectives-ref"
        aria-label="Objectives reference"
        style={{ width }}
      >
        <div className="objectives-ref__header">
          <button
            type="button"
            className="objectives-ref__toggle"
            aria-expanded
            onClick={onToggleOpen}
            title="Hide the objectives panel"
          >
            {/* Points the way the panel closes — right, off the edge — rather than
                the up/down of a vertical disclosure. */}
            <span aria-hidden="true">▸</span> Objectives
          </button>
          {moduleTitle !== null && (
            <button
              type="button"
              className="btn-secondary btn-sm"
              // The copy is whatever the filters have left; with nothing left there
              // is nothing to copy, and an empty document would misreport the module.
              disabled={markdownObjectives.length === 0}
              onClick={copyMarkdown}
              title="Copy what this panel is showing as Markdown"
            >
              {copied ? 'Copied' : 'Copy'}
            </button>
          )}
        </div>

        {moduleTitle === null ? (
          <p className="objectives-ref__empty">
            Select a module above to see its objectives and mastery criteria.
          </p>
        ) : (
          <>
            <h2 className="objectives-ref__module">{moduleTitle}</h2>
            <p className="objectives-ref__summary" data-testid="objectives-ref-summary">
              {summary.targeted} of {summary.total} criteria targeted
            </p>

            <div className="objectives-ref__controls">
              <label className="checkbox-label">
                <input
                  type="checkbox"
                  checked={gapsOnly}
                  onChange={(e) => setGapsOnly(e.target.checked)}
                />
                Gaps only
              </label>
              <label className="objectives-ref__verb-filter">
                Verb
                <select value={verbFilter} onChange={(e) => setVerbFilter(e.target.value)}>
                  <option value={ALL_VERBS}>All verbs</option>
                  {VERB_OPTIONS.map((o) => (
                    <option key={o.value} value={o.value}>
                      {o.value === LITERAL_VERB ? 'literal (no controlled verb)' : verbShortLabel(o.value)}
                    </option>
                  ))}
                </select>
              </label>
              <label className="checkbox-label">
                <input
                  type="checkbox"
                  checked={showExercises}
                  onChange={(e) => setShowExercises(e.target.checked)}
                />
                Show targeting exercises
              </label>
              {/* Rendered only when there is something to reveal — the count then
                  answers "are there any?" without needing the click. */}
              {excludedCount > 0 && (
                <label className="checkbox-label">
                  <input
                    type="checkbox"
                    checked={showExcluded}
                    onChange={(e) => setShowExcluded(e.target.checked)}
                  />
                  Show excluded objectives ({excludedCount})
                </label>
              )}
            </div>

            {/* "Not gradable here" is only meaningful if "here" is named. */}
            <p className="objectives-ref__fit-note" data-testid="objectives-ref-fit-note">
              Fit shown for <strong>{activeKindLabel}</strong>
            </p>

            {objectives.length === 0 ? (
              <p className="objectives-ref__empty">No approved objectives in this module.</p>
            ) : visible.length === 0 ? (
              <p className="objectives-ref__empty">
                {!showExcluded && excludedCount === objectives.length
                  ? "This module's objectives are all excluded from practice."
                  : 'No criteria match the current filters.'}
              </p>
            ) : (
              <div className="objectives-ref__list">
                {visible.map((row) => {
                  const isOpen = !collapsed[row.obj.slug];
                  const exercises = row.obj.targeting_exercises ?? [];
                  return (
                    <div
                      key={row.obj.slug}
                      className="objectives-ref__objective"
                      data-testid={`objective-ref-${row.obj.slug}`}
                    >
                      <button
                        type="button"
                        className="objectives-ref__objective-toggle"
                        aria-expanded={isOpen}
                        onClick={() =>
                          setCollapsed((prev) => ({ ...prev, [row.obj.slug]: isOpen }))
                        }
                      >
                        <span className="objectives-ref__caret" aria-hidden="true">
                          {isOpen ? '▾' : '▸'}
                        </span>
                        <TargetingIndicator state={row.state}>{row.obj.label}</TargetingIndicator>
                      </button>
                      {isOpen && (
                        <>
                          {showExercises && (
                            <p className="objectives-ref__exercises">
                              {exercises.length === 0
                                ? 'No exercise targets this yet.'
                                : `Targeted by: ${exercises.map((e) => e.title).join(', ')}`}
                            </p>
                          )}
                          {row.criteria.length === 0 ? (
                            <p className="objectives-ref__empty">No mastery criteria defined yet.</p>
                          ) : (
                            <ul className="objectives-ref__criteria">
                              {row.criteria.map((c) => (
                                <li
                                  key={c.criterion.criterion_uid}
                                  className={`objectives-ref__criterion${c.fit ? ` objectives-ref__criterion--${c.fit.severity}` : ''}`}
                                  data-testid={`criterion-ref-${c.criterion.criterion_uid}`}
                                >
                                  <TargetingIndicator state={c.state}>
                                    {c.criterion.label}
                                  </TargetingIndicator>
                                  <VerbBadge verb={c.criterion.verb} />
                                  {c.fit && (
                                    <Tooltip text={c.fit.message}>
                                      <span className={`objectives-ref__fit objectives-ref__fit--${c.fit.severity}`}>
                                        {c.fit.severity === 'blocking'
                                          ? 'not gradable here'
                                          : 'may cap at partial'}
                                      </span>
                                    </Tooltip>
                                  )}
                                </li>
                              ))}
                            </ul>
                          )}
                        </>
                      )}
                    </div>
                  );
                })}
              </div>
            )}
          </>
        )}
      </aside>
    </>
  );
}

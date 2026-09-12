import { Fragment, useMemo, useState } from 'react';
import { nextSortState, sortRows, type SortState, type SortValue } from '../../views/reporting/tableTools';
import type { RosterEntry, Rosters } from '../../views/reporting/types';
import { CountCell } from './CountCell';
import { SortableTh } from './SortableTh';

/** Criterion progress (the first four, which sum to the row's student_count)
 *  and open misconceptions, which overlap them. */
export type MasteryStatusCounts = {
  mastered: number;
  partial: number;
  struggling: number;
  not_observed: number;
  misconception: number;
};

export type MasteryCriterionRow = {
  criterion_id: number;
  label: string;
  student_count: number;
  counts: MasteryStatusCounts;
  rosters?: Rosters;
};

export type MasteryObjectiveRow = {
  objective_id: number;
  objective_slug: string;
  objective_label: string | null;
  student_count: number;
  counts: MasteryStatusCounts;
  rosters?: Rosters;
  criteria: MasteryCriterionRow[];
};

export type MasteryGridModule = {
  module_id: number | null;
  module_title: string;
  position: number;
  objectives: MasteryObjectiveRow[];
};

export type MasteryGrid = {
  modules: MasteryGridModule[];
};

// Progress in rubric order, then the misconception column that overlaps it.
const STATUS_COLUMNS: { key: keyof MasteryStatusCounts; label: string }[] = [
  { key: 'mastered', label: 'Mastered' },
  { key: 'partial', label: 'Partial' },
  { key: 'struggling', label: 'Struggling' },
  { key: 'not_observed', label: 'Not observed' },
  { key: 'misconception', label: 'Open misconception' },
];

// The tree sorts level by level: objectives within their module, criteria
// within their objective. Flattening the two into one ordered list would throw
// away the grouping that makes the grid readable in the first place.
const objectiveValue = (row: MasteryObjectiveRow, key: string): SortValue => {
  if (key === 'objective') return row.objective_label || row.objective_slug;
  if (key === 'students') return row.student_count;
  return row.counts[key as keyof MasteryStatusCounts];
};

const criterionValue = (row: MasteryCriterionRow, key: string): SortValue => {
  if (key === 'objective') return row.label;
  if (key === 'students') return row.student_count;
  return row.counts[key as keyof MasteryStatusCounts];
};

/** Every cell here is a student count, and until the rosters arrived none of
 *  them could be opened — the richest table in Reporting was the least
 *  clickable. The row's own name goes in the title so the dialog says which
 *  objective or criterion the column was read against. */
function StatusCells({
  studentCount,
  counts,
  rosters,
  rowName,
  onOpenRoster,
}: {
  studentCount: number;
  counts: MasteryStatusCounts;
  rosters?: Rosters;
  rowName: string;
  onOpenRoster?: (title: string, entries: RosterEntry[], unit?: 'student' | 'session') => void;
}) {
  return (
    <>
      {onOpenRoster ? (
        <CountCell
          value={studentCount}
          roster={rosters?.students}
          title={`Students with evidence — ${rowName}`}
          onOpen={onOpenRoster}
        />
      ) : (
        <td className="mastery-grid-count">{studentCount}</td>
      )}
      {STATUS_COLUMNS.map((col) =>
        onOpenRoster ? (
          <CountCell
            key={col.key}
            value={counts[col.key]}
            roster={rosters?.[col.key]}
            title={`${col.label} — ${rowName}`}
            onOpen={onOpenRoster}
          />
        ) : (
          <td key={col.key} className="mastery-grid-count">
            {counts[col.key]}
          </td>
        ),
      )}
    </>
  );
}

export function MasteryGrid({
  grid,
  moduleId = 'all',
  onOpenRoster,
}: {
  grid: MasteryGrid;
  /** The page-level module filter. The grid is already grouped by module, so
   *  the selection is applied here rather than refetched. */
  moduleId?: number | 'all';
  /** Open the students behind a count. Omitted, the cells stay plain text. */
  onOpenRoster?: (title: string, entries: RosterEntry[], unit?: 'student' | 'session') => void;
}) {
  // Modules default expanded (managers want the objective rollups at a glance);
  // objectives default collapsed so criteria stay tucked away until drilled into.
  const [collapsedModules, setCollapsedModules] = useState<Set<string>>(new Set());
  const [expandedObjectives, setExpandedObjectives] = useState<Set<number>>(new Set());
  const [sort, setSort] = useState<SortState>(null);

  const modules = useMemo(() => {
    const all = grid.modules ?? [];
    // A selected module excludes the module-less "Ungrouped" bucket, matching
    // how the overview drops evidence that belongs to no module.
    return moduleId === 'all' ? all : all.filter((module) => module.module_id === moduleId);
  }, [grid.modules, moduleId]);

  function onSort(key: string) {
    setSort((current) => nextSortState(current, key));
  }

  if (modules.length === 0) {
    return <div className="mastery-grid mastery-grid--empty">No objective mastery data yet.</div>;
  }

  function moduleKey(module: MasteryGridModule): string {
    return module.module_id === null ? 'ungrouped' : String(module.module_id);
  }

  function toggleModule(key: string) {
    setCollapsedModules((prev) => {
      const next = new Set(prev);
      if (next.has(key)) next.delete(key);
      else next.add(key);
      return next;
    });
  }

  function toggleObjective(id: number) {
    setExpandedObjectives((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  }

  return (
    <table className="reporting-table mastery-grid">
      <caption className="mastery-grid-caption">
        Each row counts the students with evidence on it — not the whole class. Mastered, partial,
        struggling and not observed add up to Students; an open misconception is counted alongside.
      </caption>
      <thead>
        <tr>
          <SortableTh sortKey="objective" label="Objective" sort={sort} onSort={onSort} />
          <SortableTh sortKey="students" label="Students" sort={sort} onSort={onSort} numeric />
          {STATUS_COLUMNS.map((col) => (
            <SortableTh key={col.key} sortKey={col.key} label={col.label} sort={sort} onSort={onSort} numeric />
          ))}
        </tr>
      </thead>
      <tbody>
        {modules.map((module) => {
          const key = moduleKey(module);
          const moduleOpen = !collapsedModules.has(key);
          return (
            <Fragment key={key}>
              <tr className="mastery-grid-module-row">
                <td colSpan={STATUS_COLUMNS.length + 2}>
                  <button
                    type="button"
                    className="mastery-grid-toggle"
                    aria-expanded={moduleOpen}
                    onClick={() => toggleModule(key)}
                  >
                    <span aria-hidden="true">{moduleOpen ? '▾' : '▸'}</span>{' '}
                    {module.module_title}
                  </button>
                </td>
              </tr>
              {moduleOpen &&
                sortRows(module.objectives, sort, objectiveValue).map((objective) => {
                  const objOpen = expandedObjectives.has(objective.objective_id);
                  const objName = objective.objective_label || objective.objective_slug;
                  const hasCriteria = objective.criteria.length > 0;
                  return (
                    <Fragment key={objective.objective_id}>
                      <tr className="mastery-grid-objective-row">
                        <td className="mastery-grid-objective-cell">
                          {hasCriteria ? (
                            <button
                              type="button"
                              className="mastery-grid-toggle"
                              aria-expanded={objOpen}
                              onClick={() => toggleObjective(objective.objective_id)}
                            >
                              <span aria-hidden="true">{objOpen ? '▾' : '▸'}</span> {objName}
                            </button>
                          ) : (
                            <span className="mastery-grid-objective-static">{objName}</span>
                          )}
                        </td>
                        <StatusCells
                          studentCount={objective.student_count}
                          counts={objective.counts}
                          rosters={objective.rosters}
                          rowName={objName}
                          onOpenRoster={onOpenRoster}
                        />
                      </tr>
                      {objOpen &&
                        sortRows(objective.criteria, sort, criterionValue).map((criterion) => (
                          <tr
                            key={criterion.criterion_id}
                            className="mastery-grid-criterion-row"
                          >
                            <td className="mastery-grid-criterion-cell">– {criterion.label}</td>
                            <StatusCells
                              studentCount={criterion.student_count}
                              counts={criterion.counts}
                              rosters={criterion.rosters}
                              rowName={criterion.label}
                              onOpenRoster={onOpenRoster}
                            />
                          </tr>
                        ))}
                    </Fragment>
                  );
                })}
            </Fragment>
          );
        })}
      </tbody>
    </table>
  );
}

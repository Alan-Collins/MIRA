import { Fragment, useMemo, useState } from 'react';
import { nextSortState, sortRows, type SortState, type SortValue } from '../../views/reporting/tableTools';
import { SortableTh } from './SortableTh';

export type MasteryStatusCounts = {
  mastered: number;
  partial: number;
  struggling: number;
  misconception: number;
  insufficient_evidence: number;
  not_observed: number;
};

export type MasteryCriterionRow = {
  criterion_id: number;
  label: string;
  counts: MasteryStatusCounts;
};

export type MasteryObjectiveRow = {
  objective_id: number;
  objective_slug: string;
  objective_label: string | null;
  student_count: number;
  counts: MasteryStatusCounts;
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

// Status column order is fixed and mirrors the backend MASTERY_STATUS_KEYS.
const STATUS_COLUMNS: { key: keyof MasteryStatusCounts; label: string }[] = [
  { key: 'mastered', label: 'Mastered' },
  { key: 'partial', label: 'Partial' },
  { key: 'struggling', label: 'Struggling' },
  { key: 'misconception', label: 'Misconception' },
  { key: 'insufficient_evidence', label: 'Insufficient Evidence' },
  { key: 'not_observed', label: 'Not Observed' },
];

// The tree sorts level by level: objectives within their module, criteria
// within their objective. Flattening the two into one ordered list would throw
// away the grouping that makes the grid readable in the first place.
const objectiveValue = (row: MasteryObjectiveRow, key: string): SortValue =>
  key === 'objective'
    ? row.objective_label || row.objective_slug
    : row.counts[key as keyof MasteryStatusCounts];

const criterionValue = (row: MasteryCriterionRow, key: string): SortValue =>
  key === 'objective' ? row.label : row.counts[key as keyof MasteryStatusCounts];

function StatusCells({ counts }: { counts: MasteryStatusCounts }) {
  return (
    <>
      {STATUS_COLUMNS.map((col) => (
        <td key={col.key} className="mastery-grid-count">
          {counts[col.key]}
        </td>
      ))}
    </>
  );
}

export function MasteryGrid({
  grid,
  moduleId = 'all',
}: {
  grid: MasteryGrid;
  /** The page-level module filter. The grid is already grouped by module, so
   *  the selection is applied here rather than refetched. */
  moduleId?: number | 'all';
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
      <thead>
        <tr>
          <SortableTh sortKey="objective" label="Objective" sort={sort} onSort={onSort} />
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
                <td colSpan={STATUS_COLUMNS.length + 1}>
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
                        <StatusCells counts={objective.counts} />
                      </tr>
                      {objOpen &&
                        sortRows(objective.criteria, sort, criterionValue).map((criterion) => (
                          <tr
                            key={criterion.criterion_id}
                            className="mastery-grid-criterion-row"
                          >
                            <td className="mastery-grid-criterion-cell">– {criterion.label}</td>
                            <StatusCells counts={criterion.counts} />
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

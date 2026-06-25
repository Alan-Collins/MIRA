import { Fragment, useState } from 'react';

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

export function MasteryGrid({ grid }: { grid: MasteryGrid }) {
  // Modules default expanded (managers want the objective rollups at a glance);
  // objectives default collapsed so criteria stay tucked away until drilled into.
  const [collapsedModules, setCollapsedModules] = useState<Set<string>>(new Set());
  const [expandedObjectives, setExpandedObjectives] = useState<Set<number>>(new Set());

  const modules = grid.modules ?? [];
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
          <th>Objective</th>
          {STATUS_COLUMNS.map((col) => (
            <th key={col.key}>{col.label}</th>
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
                module.objectives.map((objective) => {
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
                        objective.criteria.map((criterion) => (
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

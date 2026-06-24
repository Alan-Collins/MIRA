import { useMemo, useState } from 'react';

// A reusable objective selector shared by all exercise kinds. Objectives are
// grouped into collapsible module sections (ordered like the Course Config
// sidebar), color-coded by whether an existing exercise already targets them,
// and excluded-from-practice objectives live in a nested collapsible sub-section.
//
// `single` mode (pair / broken code) allows one text entry per objective;
// `multi` mode (TA office hours) allows several expected-answer entries per
// objective. Selection is represented uniformly as slug -> list of texts.

export type PickableCriterion = {
  criterion_uid: string;
  label: string;
  position: number;
};

export type PickableObjective = {
  id: number;
  slug: string;
  label: string;
  module_id: number | null;
  success_criteria: string | null;
  practice_excluded: boolean;
  covered: boolean;
  // Mastery criteria, present in 'criteria' mode (exercise authoring). The
  // exercise targets the selected `criterion_uid`s; none selected = all of them.
  criteria?: PickableCriterion[];
};

export type PickerModule = { id: number; title: string; position?: number };

type Props = {
  objectives: PickableObjective[];
  modules: PickerModule[];
  selectedModuleId: number | null;
  // 'single'/'multi' render a per-objective textarea (success criteria / expected
  // answers). 'criteria' renders a collapsible criterion checkbox tree instead.
  mode: 'single' | 'multi' | 'criteria';
  textLabel: string;
  // slug -> texts ('single'/'multi') or selected criterion_uids ('criteria').
  // In 'criteria' mode an objective is linked iff its slug is a key (even with []).
  selection: Record<string, string[]>;
  onToggle: (objective: PickableObjective, checked: boolean) => void;
  onChangeText: (slug: string, index: number, text: string) => void;
  onAddEntry?: (slug: string) => void;
  onRemoveEntry?: (slug: string, index: number) => void;
  onToggleCriterion?: (objective: PickableObjective, criterionUid: string, checked: boolean) => void;
  onSelectExcluded: (objective: PickableObjective) => void;
};

const UNASSIGNED = -1;

type Group = { key: number; title: string; objectives: PickableObjective[] };

export function ObjectivePicker({
  objectives,
  modules,
  selectedModuleId,
  mode,
  textLabel,
  selection,
  onToggle,
  onChangeText,
  onAddEntry,
  onRemoveEntry,
  onToggleCriterion,
  onSelectExcluded,
}: Props) {
  const groups = useMemo<Group[]>(() => {
    const titleById = new Map(modules.map((m) => [m.id, m.title]));
    const positionById = new Map(modules.map((m) => [m.id, m.position ?? 0]));
    const byModule = new Map<number, PickableObjective[]>();
    for (const obj of objectives) {
      const key = obj.module_id != null && titleById.has(obj.module_id) ? obj.module_id : UNASSIGNED;
      const bucket = byModule.get(key) ?? [];
      bucket.push(obj);
      byModule.set(key, bucket);
    }
    return [...byModule.entries()]
      .sort((a, b) => {
        if (a[0] === UNASSIGNED) return 1;
        if (b[0] === UNASSIGNED) return -1;
        return (positionById.get(a[0]) ?? 0) - (positionById.get(b[0]) ?? 0)
          || (titleById.get(a[0]) ?? '').localeCompare(titleById.get(b[0]) ?? '');
      })
      .map(([key, objs]) => ({
        key,
        title: key === UNASSIGNED ? 'Unassigned' : (titleById.get(key) ?? 'Module'),
        objectives: objs,
      }));
  }, [objectives, modules]);

  // Modules start collapsed except the one selected for the exercise.
  const [collapsed, setCollapsed] = useState<Record<number, boolean>>(() => {
    const initial: Record<number, boolean> = {};
    for (const group of groups) initial[group.key] = group.key !== selectedModuleId;
    return initial;
  });
  const [excludedOpen, setExcludedOpen] = useState<Record<number, boolean>>({});
  // 'criteria' mode: which objectives have their criterion list expanded (keyed by slug).
  const [criteriaOpen, setCriteriaOpen] = useState<Record<string, boolean>>({});

  const isModuleCollapsed = (key: number) =>
    key in collapsed ? collapsed[key] : key !== selectedModuleId;
  const toggleModule = (key: number) =>
    setCollapsed((prev) => ({ ...prev, [key]: !isModuleCollapsed(key) }));

  // Expand every module + objective that has a current selection, so the author
  // can collapse sections while working and re-open just their picks to review.
  function expandAllSelected() {
    const selectedSlugs = new Set(Object.keys(selection));
    setCollapsed((prev) => {
      const next = { ...prev };
      for (const group of groups) {
        if (group.objectives.some((o) => selectedSlugs.has(o.slug))) next[group.key] = false;
      }
      return next;
    });
    setCriteriaOpen((prev) => {
      const next = { ...prev };
      for (const slug of selectedSlugs) next[slug] = true;
      return next;
    });
  }

  if (objectives.length === 0) {
    return <p className="exercise-card__meta">No approved objectives loaded.</p>;
  }

  function renderObjectiveRow(obj: PickableObjective) {
    const texts = selection[obj.slug] ?? [];
    const checked = texts.length > 0;
    return (
      <div
        key={obj.slug}
        className={`objective-row objective-row--${obj.covered ? 'covered' : 'uncovered'}`}
      >
        <label className="checkbox-label">
          <input
            type="checkbox"
            checked={checked}
            onChange={(e) => {
              if (obj.practice_excluded && e.target.checked) {
                onSelectExcluded(obj);
              } else {
                onToggle(obj, e.target.checked);
              }
            }}
          />
          {obj.label}
          {obj.covered && <span className="objective-row__badge">targeted</span>}
        </label>
        {checked && (
          <div className="objective-row__entries">
            {(mode === 'single' ? texts.slice(0, 1) : texts).map((text, index) => (
              <div key={index} className="objective-row__entry">
                <label>
                  {textLabel}
                  <textarea
                    value={text}
                    onChange={(e) => onChangeText(obj.slug, index, e.target.value)}
                  />
                </label>
                {mode === 'multi' && (
                  <button
                    type="button"
                    className="btn-secondary btn-sm"
                    disabled={texts.length === 1}
                    onClick={() => onRemoveEntry?.(obj.slug, index)}
                  >
                    Remove
                  </button>
                )}
              </div>
            ))}
            {mode === 'multi' && (
              <button
                type="button"
                className="btn-secondary btn-sm"
                onClick={() => onAddEntry?.(obj.slug)}
              >
                + add expected answer
              </button>
            )}
          </div>
        )}
      </div>
    );
  }

  function renderCriteriaObjectiveRow(obj: PickableObjective) {
    const selectedUids = selection[obj.slug] ?? [];
    const linked = obj.slug in selection;
    const criteria = [...(obj.criteria ?? [])].sort((a, b) => a.position - b.position);
    const open = Boolean(criteriaOpen[obj.slug]);
    return (
      <div
        key={obj.slug}
        className={`objective-row objective-row--${obj.covered ? 'covered' : 'uncovered'}`}
      >
        <div className="objective-row__head">
          <label className="checkbox-label">
            <input
              type="checkbox"
              checked={linked}
              onChange={(e) => {
                if (obj.practice_excluded && e.target.checked) {
                  onSelectExcluded(obj);
                } else {
                  onToggle(obj, e.target.checked);
                }
              }}
            />
            {obj.label}
            {obj.covered && <span className="objective-row__badge">targeted</span>}
          </label>
          {criteria.length > 0 && (
            <button
              type="button"
              className="objective-row__criteria-toggle"
              onClick={() => setCriteriaOpen((prev) => ({ ...prev, [obj.slug]: !open }))}
              aria-expanded={open}
            >
              <span aria-hidden="true">{open ? '▾' : '▸'}</span>
              {criteria.length} criteria
              {selectedUids.length > 0 ? ` (${selectedUids.length} selected)` : ''}
            </button>
          )}
        </div>
        {open && criteria.length > 0 && (
          <div className="objective-row__criteria">
            {criteria.map((c) => (
              <label key={c.criterion_uid} className="checkbox-label objective-criterion">
                <input
                  type="checkbox"
                  checked={selectedUids.includes(c.criterion_uid)}
                  onChange={(e) => onToggleCriterion?.(obj, c.criterion_uid, e.target.checked)}
                />
                {c.label}
              </label>
            ))}
            {linked && selectedUids.length === 0 && (
              <p className="objective-row__all-hint">
                No criteria selected — targets all of this objective's criteria.
              </p>
            )}
          </div>
        )}
      </div>
    );
  }

  const renderRow = mode === 'criteria' ? renderCriteriaObjectiveRow : renderObjectiveRow;

  return (
    <div className="objective-picker">
      {mode === 'criteria' && (
        <button
          type="button"
          className="objective-picker__expand-selected btn-secondary btn-sm"
          onClick={expandAllSelected}
        >
          Expand all selected
        </button>
      )}
      {groups.map((group) => {
        const normal = group.objectives.filter((o) => !o.practice_excluded);
        const excluded = group.objectives.filter((o) => o.practice_excluded);
        const groupCollapsed = isModuleCollapsed(group.key);
        return (
          <div key={group.key} className="objective-picker__module">
            <button
              type="button"
              className="objective-picker__module-toggle"
              onClick={() => toggleModule(group.key)}
              aria-expanded={!groupCollapsed}
            >
              <span aria-hidden="true">{groupCollapsed ? '▸' : '▾'}</span>
              {group.title} ({group.objectives.length})
            </button>
            {!groupCollapsed && (
              <div className="objective-picker__module-body">
                {normal.map(renderRow)}
                {excluded.length > 0 && (
                  <div className="objective-picker__excluded">
                    <button
                      type="button"
                      className="objective-picker__excluded-toggle"
                      onClick={() =>
                        setExcludedOpen((prev) => ({ ...prev, [group.key]: !prev[group.key] }))
                      }
                      aria-expanded={Boolean(excludedOpen[group.key])}
                    >
                      <span aria-hidden="true">{excludedOpen[group.key] ? '▾' : '▸'}</span>
                      Excluded from practice ({excluded.length})
                    </button>
                    {excludedOpen[group.key] && excluded.map(renderRow)}
                  </div>
                )}
              </div>
            )}
          </div>
        );
      })}
    </div>
  );
}

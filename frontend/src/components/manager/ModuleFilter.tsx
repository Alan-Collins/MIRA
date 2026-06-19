import type { ModuleOption } from '../../views/reporting/types';

/**
 * Module filter dropdown shared by the "Manager Analytics Overview" and
 * "Exercise Outcomes & Effectiveness" panes. "All modules" (value 'all') applies no
 * filter. Renders nothing when there are no modules to filter by.
 */
export function ModuleFilter({
  idPrefix,
  modules,
  value,
  onChange,
}: {
  idPrefix: string;
  modules: ModuleOption[];
  value: number | 'all';
  onChange: (value: number | 'all') => void;
}) {
  if (modules.length === 0) return null;
  const id = `${idPrefix}-module-filter`;
  return (
    <div className="reporting-toolbar">
      <label htmlFor={id}>Module</label>
      <select
        id={id}
        value={value === 'all' ? 'all' : String(value)}
        onChange={(e) => onChange(e.target.value === 'all' ? 'all' : Number(e.target.value))}
      >
        <option value="all">All modules</option>
        {modules.map((m) => (
          <option key={m.id} value={m.id}>
            {m.title}
          </option>
        ))}
      </select>
    </div>
  );
}

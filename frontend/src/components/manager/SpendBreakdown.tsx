import { Fragment, useState } from 'react';
import { Bar, BarChart, Tooltip, XAxis, YAxis } from 'recharts';

export type SubLabelSpend = {
  sub_label: string;
  spend_usd: number;
  input_tokens: number;
  output_tokens: number;
  cache_read_tokens: number;
  cache_creation_tokens: number;
};

export type LabelSpend = {
  label: string;
  spend_usd: number;
  input_tokens: number;
  output_tokens: number;
  cache_read_tokens: number;
  cache_creation_tokens: number;
  sub_labels: SubLabelSpend[];
};

/** Sessions and messages per session kind, joined onto the label rows by kind.
 *  This used to be its own two-column table under a breakdown that already had
 *  a row per kind — the same key rendered twice on one page. */
export type KindUsage = { kind: string; session_count: number; message_count: number };

export type CategorySpend = {
  category: string;
  spend_usd: number;
  labels: LabelSpend[];
};

export type SpendBreakdownResponse = {
  total_spend_usd: number;
  by_model: Record<string, number>;
  categories: CategorySpend[];
};

// Stable category palette so colors don't shift as data changes between fetches.
const CATEGORY_COLORS: Record<string, string> = {
  live_conversation: '#388bfd',       // accent (blue)
  manager_activities: '#db61a2',      // manager (magenta)
  post_session_pipeline: '#3fb950',   // success (green)
  course_setup: '#d29922',            // warning (yellow)
  utility: '#58a6ff',                 // info (lighter blue)
  test_runs: '#a371f7',               // manager test runs (purple)
  other: '#8b949e',                   // text-muted (grey)
};

function colorFor(category: string): string {
  return CATEGORY_COLORS[category] ?? CATEGORY_COLORS.other;
}

// Human-readable names. Internal labels like "student" are never shown raw — "student"
// is the office-hours roleplay persona, displayed to managers as "TA office hours".
const CATEGORY_DISPLAY: Record<string, string> = {
  live_conversation: 'exercises/mentor sessions',
  manager_activities: 'manager activities',
  post_session_pipeline: 'post-session pipeline',
  course_setup: 'course setup',
  utility: 'utility',
  test_runs: 'exercise test runs',
  other: 'other',
};

const LABEL_DISPLAY: Record<string, string> = {
  student: 'TA office hours',
  pair_coder: 'pair coding',
  broken_code: 'broken code',
  predict_run: 'predict & run',
  ai_assisted_dev: 'AI-assisted dev',
  // A student taking a quiz to test out of an objective — not a manager's test
  // run, which carries the `test_` prefix below.
  testout: 'test-out quiz',
  mentor: 'mentor (popup)',
  mentor_standalone: 'mentor standalone',
  course_objective_extraction: 'objective extraction',
  exercise_draft: 'exercise drafting',
  learning_evidence_extraction: 'learning evidence',
  course_material_indexing: 'material indexing',
  auto_title: 'auto-title',
  test_student: 'test: TA office hours',
  test_pair_coder: 'test: pair coding',
  test_broken_code: 'test: broken code',
  test_predict_run: 'test: predict & run',
  test_ai_assisted_dev: 'test: AI-assisted dev',
};

function categoryDisplay(category: string): string {
  return CATEGORY_DISPLAY[category] ?? category;
}

function labelDisplay(label: string): string {
  return LABEL_DISPLAY[label] ?? label;
}

// Within "exercises/mentor sessions", roll the per-persona labels into two expandable
// groups so the table stays scannable.
// Keep the Exercises members in step with `_LIVE_CONVERSATION_LABELS` in
// `manager/spend_breakdown.py`: a kind missing here still reaches the category
// but renders as its own row beside the group, understating what the group says
// exercises cost.
const LIVE_GROUPS: { name: string; members: string[] }[] = [
  {
    name: 'Exercises',
    members: [
      'student', 'pair_coder', 'broken_code', 'predict_run', 'ai_assisted_dev', 'testout',
    ],
  },
  { name: 'mentor sessions', members: ['mentor', 'mentor_standalone'] },
];

function groupLiveConversation(category: CategorySpend): CategorySpend {
  const byLabel = new Map(category.labels.map((l) => [l.label, l]));
  const grouped = new Set<string>();
  const newLabels: LabelSpend[] = [];
  for (const group of LIVE_GROUPS) {
    const members = group.members
      .map((m) => byLabel.get(m))
      .filter((l): l is LabelSpend => Boolean(l));
    if (members.length === 0) continue;
    members.forEach((m) => grouped.add(m.label));
    newLabels.push({
      label: group.name,
      spend_usd: members.reduce((s, m) => s + m.spend_usd, 0),
      input_tokens: members.reduce((s, m) => s + m.input_tokens, 0),
      output_tokens: members.reduce((s, m) => s + m.output_tokens, 0),
      cache_read_tokens: members.reduce((s, m) => s + m.cache_read_tokens, 0),
      cache_creation_tokens: members.reduce((s, m) => s + m.cache_creation_tokens, 0),
      // Each component persona becomes a drill-down row under the group.
      sub_labels: members.map((m) => ({
        sub_label: m.label,
        spend_usd: m.spend_usd,
        input_tokens: m.input_tokens,
        output_tokens: m.output_tokens,
        cache_read_tokens: m.cache_read_tokens,
        cache_creation_tokens: m.cache_creation_tokens,
      })),
    });
  }
  // Defensive: surface any label not covered by a group as its own row.
  for (const label of category.labels) {
    if (!grouped.has(label.label)) newLabels.push(label);
  }
  return { ...category, labels: newLabels };
}

function forDisplay(category: CategorySpend): CategorySpend {
  return category.category === 'live_conversation' ? groupLiveConversation(category) : category;
}

function formatUsd(v: number): string {
  return v.toLocaleString('en-US', { style: 'currency', currency: 'USD' });
}

function formatPercent(part: number, whole: number): string {
  if (whole <= 0) return '—';
  return `${((part / whole) * 100).toFixed(1)}%`;
}

export function SpendBreakdown({
  breakdown,
  usageByKind = [],
}: {
  breakdown: SpendBreakdownResponse | null;
  usageByKind?: KindUsage[];
}) {
  const [expandedLabels, setExpandedLabels] = useState<Set<string>>(new Set());
  const usage = new Map(usageByKind.map((row) => [row.kind, row]));

  if (breakdown === null) {
    return <div className="spend-breakdown spend-breakdown--empty">Loading spend data…</div>;
  }
  if (breakdown.categories.length === 0) {
    return (
      <div className="spend-breakdown spend-breakdown--empty">
        No spend recorded yet for this semester.
      </div>
    );
  }

  const total = breakdown.total_spend_usd;

  // Single-row dataset where each category becomes a separate stacked field.
  const stackedRow: Record<string, number | string> = { name: 'class_total' };
  for (const c of breakdown.categories) {
    stackedRow[c.category] = c.spend_usd;
  }

  function toggleLabel(category: string, label: string) {
    const key = `${category}:${label}`;
    setExpandedLabels((prev) => {
      const next = new Set(prev);
      if (next.has(key)) {
        next.delete(key);
      } else {
        next.add(key);
      }
      return next;
    });
  }

  function isExpanded(category: string, label: string): boolean {
    return expandedLabels.has(`${category}:${label}`);
  }

  return (
    <div className="spend-breakdown">
      <header className="spend-breakdown-header">
        <span className="spend-breakdown-total-label">Semester total</span>
        <span className="spend-breakdown-total-value">{formatUsd(total)}</span>
      </header>

      <BarChart
        layout="vertical"
        width={600}
        height={48}
        data={[stackedRow]}
        margin={{ top: 4, right: 12, left: 12, bottom: 4 }}
        className="spend-breakdown-chart"
      >
        <XAxis type="number" hide />
        <YAxis type="category" dataKey="name" hide />
        <Tooltip
          contentStyle={{
            background: 'var(--surface2)',
            border: '1px solid var(--border)',
            borderRadius: 'var(--radius)',
            color: 'var(--text)',
            fontSize: 12,
          }}
          formatter={(value, name) => {
            const num = typeof value === 'number' ? value : Number(value);
            return [
              `${formatUsd(num)} (${formatPercent(num, total)})`,
              String(name),
            ] as [string, string];
          }}
        />
        {breakdown.categories.map((c) => (
          <Bar
            key={c.category}
            dataKey={c.category}
            stackId="a"
            fill={colorFor(c.category)}
            isAnimationActive={false}
          />
        ))}
      </BarChart>

      <table className="spend-breakdown-table">
        <thead>
          <tr>
            <th>Category / label</th>
            <th className="num">Sessions</th>
            <th className="num">Messages</th>
            <th className="num">Spend</th>
            <th className="num">% of total</th>
          </tr>
        </thead>
        <tbody>
          {breakdown.categories.map(forDisplay).map((c) => (
            <CategoryRows
              key={c.category}
              category={c}
              total={total}
              usage={usage}
              isExpanded={isExpanded}
              onToggle={toggleLabel}
            />
          ))}
          <tr className="spend-breakdown-models">
            <td colSpan={3}>
              <em>By model:</em>{' '}
              {Object.entries(breakdown.by_model)
                .map(([model, spend]) => `${model}: ${formatUsd(spend)}`)
                .join(' · ')}
            </td>
            <td className="num"><strong>{formatUsd(total)}</strong></td>
            <td className="num">100%</td>
          </tr>
        </tbody>
      </table>
    </div>
  );
}

/** Sessions and messages for a label: its own kind, or the sum over the kinds
 *  grouped under it. Only session kinds have sessions at all — a pipeline label
 *  showing 0 would read as "nobody used it" rather than "not that sort of
 *  thing" — so a label with no match renders a dash. */
function usageFor(
  label: { label: string; sub_labels: { sub_label: string }[] },
  usage: Map<string, KindUsage>,
): KindUsage | undefined {
  const own = usage.get(label.label);
  if (own) return own;
  const members = label.sub_labels
    .map((sub) => usage.get(sub.sub_label))
    .filter((row): row is KindUsage => Boolean(row));
  if (members.length === 0) return undefined;
  return {
    kind: label.label,
    session_count: members.reduce((sum, row) => sum + row.session_count, 0),
    message_count: members.reduce((sum, row) => sum + row.message_count, 0),
  };
}

function UsageCells({ row }: { row: KindUsage | undefined }) {
  return (
    <>
      <td className="num" title="Sessions">{row ? row.session_count : '—'}</td>
      <td className="num" title="Messages">{row ? row.message_count : '—'}</td>
    </>
  );
}

function CategoryRows({
  category,
  total,
  usage,
  isExpanded,
  onToggle,
}: {
  category: CategorySpend;
  total: number;
  usage: Map<string, KindUsage>;
  isExpanded: (category: string, label: string) => boolean;
  onToggle: (category: string, label: string) => void;
}) {
  return (
    <>
      <tr className="spend-breakdown-category-row">
        <td>
          <span className="spend-breakdown-swatch" style={{ background: colorFor(category.category) }} />
          {categoryDisplay(category.category)}
        </td>
        <td className="num" />
        <td className="num" />
        <td className="num">{formatUsd(category.spend_usd)}</td>
        <td className="num">{formatPercent(category.spend_usd, total)}</td>
      </tr>
      {category.labels.map((label) => {
        const expanded = isExpanded(category.category, label.label);
        const hasSubLabels = label.sub_labels.length > 0;
        return (
          <Fragment key={`${category.category}/${label.label}`}>
            <tr className="spend-breakdown-label-row">
              <td className="spend-breakdown-label-cell">
                {hasSubLabels ? (
                  <button
                    type="button"
                    className="spend-breakdown-expand"
                    aria-label={`Expand ${labelDisplay(label.label)} breakdown`}
                    aria-expanded={expanded}
                    onClick={() => onToggle(category.category, label.label)}
                  >
                    {expanded ? '▼' : '▶'}
                  </button>
                ) : (
                  <span className="spend-breakdown-bullet">·</span>
                )}{' '}
                {labelDisplay(label.label)}
              </td>
              <UsageCells row={usageFor(label, usage)} />
              <td className="num">{formatUsd(label.spend_usd)}</td>
              <td className="num">{formatPercent(label.spend_usd, total)}</td>
            </tr>
            {expanded &&
              label.sub_labels.map((sub) => (
                <tr
                  key={`${category.category}/${label.label}/${sub.sub_label}`}
                  className="spend-breakdown-sub-row"
                >
                  <td>
                    <span className="spend-breakdown-sub-indent" />
                    from {labelDisplay(sub.sub_label)} sessions
                  </td>
                  <UsageCells row={usage.get(sub.sub_label)} />
                  <td className="num">{formatUsd(sub.spend_usd)}</td>
                  <td className="num">{formatPercent(sub.spend_usd, total)}</td>
                </tr>
              ))}
          </Fragment>
        );
      })}
    </>
  );
}

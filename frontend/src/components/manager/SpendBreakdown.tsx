import { useState } from 'react';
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
  post_session_pipeline: '#3fb950',   // success (green)
  course_setup: '#d29922',            // warning (yellow)
  utility: '#58a6ff',                 // info (lighter blue)
  other: '#8b949e',                   // text-muted (grey)
};

function colorFor(category: string): string {
  return CATEGORY_COLORS[category] ?? CATEGORY_COLORS.other;
}

function formatUsd(v: number): string {
  return v.toLocaleString('en-US', { style: 'currency', currency: 'USD' });
}

function formatPercent(part: number, whole: number): string {
  if (whole <= 0) return '—';
  return `${((part / whole) * 100).toFixed(1)}%`;
}

export function SpendBreakdown({ breakdown }: { breakdown: SpendBreakdownResponse | null }) {
  const [expandedLabels, setExpandedLabels] = useState<Set<string>>(new Set());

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
            <th className="num">Spend</th>
            <th className="num">% of total</th>
          </tr>
        </thead>
        <tbody>
          {breakdown.categories.map((c) => (
            <CategoryRows
              key={c.category}
              category={c}
              total={total}
              isExpanded={isExpanded}
              onToggle={toggleLabel}
            />
          ))}
          <tr className="spend-breakdown-models">
            <td>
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

function CategoryRows({
  category,
  total,
  isExpanded,
  onToggle,
}: {
  category: CategorySpend;
  total: number;
  isExpanded: (category: string, label: string) => boolean;
  onToggle: (category: string, label: string) => void;
}) {
  return (
    <>
      <tr className="spend-breakdown-category-row">
        <td>
          <span className="spend-breakdown-swatch" style={{ background: colorFor(category.category) }} />
          {category.category}
        </td>
        <td className="num">{formatUsd(category.spend_usd)}</td>
        <td className="num">{formatPercent(category.spend_usd, total)}</td>
      </tr>
      {category.labels.map((label) => {
        const expanded = isExpanded(category.category, label.label);
        const hasSubLabels = label.sub_labels.length > 0;
        return (
          <>
            <tr key={`${category.category}/${label.label}`} className="spend-breakdown-label-row">
              <td className="spend-breakdown-label-cell">
                {hasSubLabels ? (
                  <button
                    type="button"
                    className="spend-breakdown-expand"
                    aria-label={`Expand ${label.label} breakdown`}
                    aria-expanded={expanded}
                    onClick={() => onToggle(category.category, label.label)}
                  >
                    {expanded ? '▼' : '▶'}
                  </button>
                ) : (
                  <span className="spend-breakdown-bullet">·</span>
                )}{' '}
                {label.label}
              </td>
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
                    from {sub.sub_label} sessions
                  </td>
                  <td className="num">{formatUsd(sub.spend_usd)}</td>
                  <td className="num">{formatPercent(sub.spend_usd, total)}</td>
                </tr>
              ))}
          </>
        );
      })}
    </>
  );
}

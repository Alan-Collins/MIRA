// Shared formatting/auth helpers for the manager Reporting & Statistics panels.
import { getToken } from '../../lib/auth';

export function authHeaders(): Record<string, string> {
  return { Authorization: `Bearer ${getToken()}` };
}

export function formatDate(iso: string | null, timeZone?: string): string {
  if (!iso) return '—';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '—';
  return d.toLocaleDateString(undefined, timeZone ? { timeZone } : undefined);
}

export function formatEffectiveness(value: string | null): string {
  if (!value) return '—';
  return value.replaceAll('_', ' ');
}

export function formatPercent(value: number | null | undefined): string {
  if (typeof value !== 'number' || Number.isNaN(value)) return '—';
  return `${Math.round(value * 100)}%`;
}

export function textValue(value: unknown): string {
  return typeof value === 'string' && value.trim() ? value : '—';
}

export function displayUserName(
  user: { username?: string | null; preferred_name?: string | null; user_id?: string | null } | null,
): string {
  if (!user) return 'Unknown student';
  return user.preferred_name || user.username || (user.user_id ? `user ${user.user_id}` : 'Unknown student');
}

// Analytics rows identify an objective by both its slug (the internal,
// LLM-facing identifier) and its label. Managers only ever see the label; the
// dash covers rows whose objective has since been deleted, where the backend
// nulls both fields.
export function displayObjectiveName(
  row: { objective_label?: string | null } | null,
): string {
  return row?.objective_label || '—';
}

export function renderEvidenceAnchor(label: string, href: string | null) {
  if (!href) return '—';
  return <a href={href}>{label}</a>;
}

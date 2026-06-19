// Shared formatting/auth helpers for the manager Reporting & Statistics panels.
import { getToken } from '../../lib/auth';

export function authHeaders(): Record<string, string> {
  return { Authorization: `Bearer ${getToken()}` };
}

export function formatDate(iso: string | null): string {
  if (!iso) return '—';
  return new Date(iso).toLocaleDateString();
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

export function renderEvidenceAnchor(label: string, href: string | null) {
  if (!href) return '—';
  return <a href={href}>{label}</a>;
}

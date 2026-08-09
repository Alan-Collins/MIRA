import { authedFetch, getToken } from './auth';

export type RunnerImageStatus =
  | 'draft'
  | 'building'
  | 'ready'
  | 'build_failed'
  | 'smoke_failed'
  | 'missing';

export interface RunnerImageSummary {
  id: number;
  slug: string;
  title: string;
  description: string;
  packages: string[];
  tag: string;
  status: RunnerImageStatus;
  default_mem_limit_mb: number | null;
  // Declared build architecture, or null to let MIRA infer it.
  platform: string | null;
  is_builtin: boolean;
  built_at: string | null;
  size_bytes: number | null;
}

/** One file staged into the image's build context, for a `COPY` to pick up. */
export interface RunnerImageFile {
  filename: string;
  size_bytes: number;
}

export interface RunnerImageDetail extends RunnerImageSummary {
  dockerfile: string;
  build_log: string;
  image_digest: string | null;
  // Commands that must succeed in the built image. Absent on an older backend.
  tool_checks?: string[];
  // Absent on an older backend, so callers must tolerate undefined rather than
  // assume an array.
  files?: RunnerImageFile[];
}

export interface RunnerImageList {
  images: RunnerImageSummary[];
  builds_allowed: boolean;
  max_images: number;
}

export interface BuildLogChunk {
  status: RunnerImageStatus;
  chunk: string;
  offset: number;
  building: boolean;
}

/** Human-readable status, chosen to say what the manager should do next. */
export const STATUS_LABELS: Record<RunnerImageStatus, string> = {
  draft: 'Not built',
  building: 'Building…',
  ready: 'Ready',
  build_failed: 'Build failed',
  smoke_failed: 'Smoke test failed',
  missing: 'Missing from Docker',
};

export function authHeaders(): Record<string, string> {
  return { 'Content-Type': 'application/json', Authorization: `Bearer ${getToken()}` };
}

/** Pull the API's `detail` message out of a failed response, with a fallback. */
export async function errorDetail(resp: Response, fallback: string): Promise<string> {
  try {
    const body = await resp.json();
    if (typeof body?.detail === 'string') return body.detail;
  } catch {
    // Non-JSON error body (a proxy error page, say) — the fallback is better
    // than surfacing raw HTML.
  }
  return fallback;
}

export async function fetchRunnerImages(): Promise<RunnerImageList> {
  const resp = await authedFetch('/manager/runner-images', { headers: authHeaders() });
  if (!resp.ok) throw new Error(await errorDetail(resp, 'Could not load runner images.'));
  return resp.json();
}

/**
 * Images that can actually run code — what every picker offers.
 *
 * A draft or failed image is deliberately absent: selecting one would silently
 * fall back to the default at run time, which reads as the picker lying rather
 * than as a build that has not happened yet.
 */
export async function fetchSelectableImages(): Promise<RunnerImageSummary[]> {
  const resp = await authedFetch('/manager/runner-images/selectable', { headers: authHeaders() });
  if (!resp.ok) return [];
  // Always an array: callers render straight from this, so a response missing
  // `images` (an older backend, a proxy error page that still parses as JSON)
  // must degrade to "no custom images" rather than crash the page.
  const body: Partial<RunnerImageList> = await resp.json().catch(() => ({}));
  return Array.isArray(body?.images) ? body.images : [];
}

export function formatSize(bytes: number | null): string {
  if (!bytes) return '';
  const gb = bytes / 1_000_000_000;
  if (gb >= 1) return `${gb.toFixed(1)} GB`;
  return `${Math.round(bytes / 1_000_000)} MB`;
}

/**
 * Reading the reason out of a failed API response.
 *
 * FastAPI answers in two shapes and a caller that handles only one shows a bare
 * status code for the other: MIRA's own `HTTPException` sends `detail` as a
 * string ("Check 1 never invokes 'seqstat'"), while request validation sends it
 * as a list of per-field objects. Both carry exactly what the user needs to fix,
 * so both are worth unpacking — that is the whole difference between a form that
 * says what is wrong and one that says "Save failed (422)".
 */

/** The reason as a sentence, or null when the body carries none. */
export function detailText(body: unknown): string | null {
  const detail = (body as { detail?: unknown } | null)?.detail;
  if (typeof detail === 'string' && detail.trim()) return detail;
  if (!Array.isArray(detail)) return null;
  const parts = detail
    .map((entry) => {
      const item = entry as { loc?: unknown[]; msg?: unknown };
      const msg = typeof item?.msg === 'string' ? item.msg : '';
      if (!msg) return '';
      // Drop the leading "body"/"query" segment: it names the part of the
      // request, which tells the author nothing about which field to fix.
      const loc = Array.isArray(item.loc)
        ? item.loc.filter((seg) => seg !== 'body' && seg !== 'query').join('.')
        : '';
      return loc ? `${loc}: ${msg}` : msg;
    })
    .filter(Boolean);
  return parts.length ? parts.join('; ') : null;
}

/** `detailText` for an already-parsed body, falling back to a caller's message. */
export function errorDetail(body: unknown, fallback: string): string {
  return detailText(body) ?? fallback;
}

/** `detailText` read straight off a Response, prefixed with the caller's summary. */
export async function responseDetail(resp: Response, fallback: string): Promise<string> {
  const body = await resp.json().catch(() => null);
  const cause = detailText(body);
  return cause ? `${fallback}: ${cause}` : `${fallback} (${resp.status})`;
}

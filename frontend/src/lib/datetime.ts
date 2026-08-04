/**
 * Helpers for moving between `<input type="datetime-local">` values (a naive
 * wall-clock string `YYYY-MM-DDTHH:mm`) and ISO 8601 timestamps anchored to a
 * specific IANA timezone.
 *
 * Module/exercise scheduling stores timestamps as offset-bearing ISO strings so
 * the backend's visibility gating (`is_window_visible`) is unambiguous. The
 * picker, however, only deals in wall-clock time, so a wall-clock value is
 * interpreted in — and displayed back from — the course run's timezone.
 */

function pad(value: number): string {
  return String(value).padStart(2, '0');
}

/** Minutes that `timeZone` is ahead of UTC at the given absolute instant. */
function tzOffsetMinutes(timeZone: string, instant: Date): number {
  const dtf = new Intl.DateTimeFormat('en-US', {
    timeZone,
    hour12: false,
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
  });
  const map: Record<string, number> = {};
  for (const part of dtf.formatToParts(instant)) {
    if (part.type !== 'literal') map[part.type] = Number(part.value);
  }
  let hour = map.hour;
  if (hour === 24) hour = 0; // some engines emit hour 24 for midnight
  const asUTC = Date.UTC(map.year, map.month - 1, map.day, hour, map.minute, map.second);
  return Math.round((asUTC - instant.getTime()) / 60000);
}

/** Whole hours that `timeZone` is ahead of UTC at `instant` (rounded to nearest). */
export function tzOffsetHours(timeZone: string, instant: Date = new Date()): number {
  return Math.round(tzOffsetMinutes(timeZone, instant) / 60);
}

/** Short timezone abbreviation (e.g. "EST", "UTC") for display labels. */
export function tzAbbrev(timeZone: string): string {
  const parts = new Intl.DateTimeFormat('en-US', {
    timeZone,
    timeZoneName: 'short',
  }).formatToParts(new Date());
  return parts.find((p) => p.type === 'timeZoneName')?.value ?? timeZone;
}

/**
 * Relabel hour-of-day buckets (keyed 0–23 in UTC) to wall-clock hours in
 * `timeZone`, re-sorted ascending. Used to render the manager "active users by
 * hour" histogram in the course timezone. Sub-hour offsets are rounded to the
 * nearest whole hour — adequate for an activity histogram.
 */
export function shiftHourBucketsToTimeZone<T extends { hour: number }>(
  buckets: T[],
  timeZone: string,
): T[] {
  const offset = tzOffsetHours(timeZone);
  return buckets
    .map((b) => ({ ...b, hour: (((b.hour + offset) % 24) + 24) % 24 }))
    .sort((a, b) => a.hour - b.hour);
}

function offsetString(minutes: number): string {
  const sign = minutes >= 0 ? '+' : '-';
  const abs = Math.abs(minutes);
  return `${sign}${pad(Math.floor(abs / 60))}:${pad(abs % 60)}`;
}

/** True when an ISO string already carries a `Z` or numeric UTC offset. */
function hasOffset(iso: string): boolean {
  return /(Z|[+-]\d{2}:?\d{2})$/.test(iso.trim());
}

/**
 * Interpret a `datetime-local` value as wall-clock time in `timeZone` and return
 * an offset-bearing ISO 8601 string. Returns `null` for blank/invalid input.
 */
export function localInputToIso(local: string, timeZone: string): string | null {
  const trimmed = local.trim();
  const match = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})$/.exec(trimmed);
  if (!match) return null;
  const [, y, mo, d, h, mi] = match.map(Number) as unknown as number[];
  const provisional = Date.UTC(y, mo - 1, d, h, mi);
  // Two passes: the offset can differ across a DST boundary once the provisional
  // instant is corrected, so recompute at the corrected instant for stability.
  let offset = tzOffsetMinutes(timeZone, new Date(provisional));
  offset = tzOffsetMinutes(timeZone, new Date(provisional - offset * 60000));
  return `${match[1]}-${match[2]}-${match[3]}T${match[4]}:${match[5]}:00${offsetString(offset)}`;
}

/**
 * Render an ISO 8601 timestamp as a `datetime-local` value (wall-clock time in
 * `timeZone`). Offset-less strings are treated as UTC. Returns `''` for null.
 */
export function isoToLocalInput(iso: string | null | undefined, timeZone: string): string {
  if (!iso) return '';
  const normalized = hasOffset(iso) ? iso : `${iso}Z`;
  const instant = new Date(normalized);
  if (Number.isNaN(instant.getTime())) return '';
  const dtf = new Intl.DateTimeFormat('en-US', {
    timeZone,
    hour12: false,
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
  });
  const map: Record<string, string> = {};
  for (const part of dtf.formatToParts(instant)) {
    if (part.type !== 'literal') map[part.type] = part.value;
  }
  const hour = map.hour === '24' ? '00' : map.hour;
  return `${map.year}-${map.month}-${map.day}T${hour}:${map.minute}`;
}

/** Calendar date parts of an ISO timestamp as observed in `timeZone`. */
function calendarParts(
  iso: string | null | undefined,
  timeZone: string,
): { month: string; day: string; year: string } | null {
  if (!iso) return null;
  const instant = new Date(hasOffset(iso) ? iso : `${iso}Z`);
  if (Number.isNaN(instant.getTime())) return null;
  const map: Record<string, string> = {};
  const dtf = new Intl.DateTimeFormat('en-US', {
    timeZone,
    year: '2-digit',
    month: 'short',
    day: 'numeric',
  });
  for (const part of dtf.formatToParts(instant)) {
    if (part.type !== 'literal') map[part.type] = part.value;
  }
  return { month: map.month, day: map.day, year: map.year };
}

/**
 * One-line rendering of a module's start/end window, e.g. `Sep 1 → Dec 12 26`.
 *
 * Deliberately drops the time-of-day and timezone that `formatDateTime` carries:
 * this is the at-a-glance form for the course-config module cards, where two
 * full timestamps cost more vertical space than they earn. The precise values
 * stay available in the edit modal (and in the card's hover title).
 *
 * The two-digit year rides on the *end* date so an imported course whose dates
 * were never updated is obvious at a glance. It is repeated on the start date
 * only when the window straddles a year boundary — otherwise a spring semester
 * would read as if it began and ended in the same year.
 *
 * Returns null when neither endpoint is set, leaving the caller to decide how to
 * word a fully unscheduled module.
 */
export function formatDateRangeCompact(
  startIso: string | null | undefined,
  endIso: string | null | undefined,
  timeZone: string,
): string | null {
  const start = calendarParts(startIso, timeZone);
  const end = calendarParts(endIso, timeZone);
  if (!start && !end) return null;
  // The year is implied by the end date, so the start only needs its own when
  // they disagree — or when there is no end date to imply it.
  const startNeedsYear = !end || start?.year !== end.year;
  const render = (parts: typeof start, withYear: boolean): string =>
    parts ? `${parts.month} ${parts.day}${withYear ? ` ${parts.year}` : ''}` : 'not set';
  return `${render(start, startNeedsYear)} → ${render(end, true)}`;
}

/**
 * Human-readable rendering of an ISO timestamp in `timeZone`, including the
 * timezone abbreviation. Offset-less strings are treated as UTC. Null for empty.
 */
export function formatDateTime(
  iso: string | null | undefined,
  timeZone: string,
): string | null {
  if (!iso) return null;
  const normalized = hasOffset(iso) ? iso : `${iso}Z`;
  const instant = new Date(normalized);
  if (Number.isNaN(instant.getTime())) return null;
  return new Intl.DateTimeFormat(undefined, {
    timeZone,
    year: 'numeric',
    month: 'short',
    day: 'numeric',
    hour: 'numeric',
    minute: '2-digit',
    timeZoneName: 'short',
  }).format(instant);
}

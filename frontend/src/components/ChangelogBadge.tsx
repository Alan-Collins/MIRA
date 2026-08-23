import { Tooltip } from './Tooltip';
import { formatDateTime } from '../lib/datetime';

export type ChangelogBadgeData = {
  unread_count: number;
  /** UTC ISO timestamp of the newest unread entry. */
  latest_at: string;
  /** The newest unread entry ended sessions. */
  sessions_reset: boolean;
};

type Props = {
  badge: ChangelogBadgeData;
  /** Course-run timezone, so the date matches the changelog's own headings. */
  timeZone: string;
  /** What the badge is attached to, for the accessible name. */
  label: string;
  /**
   * TA office hours only: how many of this student's started topics carry an
   * unread entry. Renders "1 topic updated" rather than a bare "Updated" that
   * none of the other topics would bear out.
   */
  topicCount?: number;
  onClick: () => void;
};

/**
 * "Updated" / "Session reset" on an exercise or topic card.
 *
 * Accessibility, in the order the channels carry meaning:
 *
 * 1. **The word.** Both states are text, never an icon alone — readable in
 *    greyscale, at any zoom, under every theme, and by a screen reader with no
 *    extra markup.
 * 2. **Form.** A pill, matching the other notice badges. Deliberately not a
 *    circle: the circles are the completion/mastery vocabulary (`StateDot`) and
 *    the two families must not be confusable. "Session reset" takes the heavier
 *    border, a weight difference legible without hue.
 * 3. **A redundant glyph**, following the `✦ Custom` precedent — a second read
 *    of the word, never a substitute for it.
 * 4. **Colour, last.** Blue for Updated, amber for Session reset: a pair that
 *    survives protanopia, deuteranopia and tritanopia alike. Deliberately not
 *    green, which the completion dots own and which collapses against amber for
 *    red-green colour vision deficiency.
 *
 * There is no read/unread styling. The badge *is* the unread signal — it
 * appears when there is something unread and goes when there is not — because
 * encoding "already read" as a paler pill would put real meaning back onto
 * colour. The changelog itself stays reachable from the card menu forever.
 */
export function ChangelogBadge({ badge, timeZone, label, topicCount, onClick }: Props) {
  const when = formatDateTime(badge.latest_at, timeZone);
  const reset = badge.sessions_reset;
  const text = reset
    ? 'Session reset'
    : topicCount && topicCount > 0
    ? `${topicCount} topic${topicCount === 1 ? '' : 's'} updated`
    : 'Updated';
  const accessibleName = [
    reset
      ? `Your session in ${label} was reset by your manager`
      : `${label} was updated by your manager`,
    when ? `on ${when}` : null,
    badge.unread_count > 1 ? `— ${badge.unread_count} changes you have not read` : null,
    '. Opens what changed.',
  ]
    .filter(Boolean)
    .join(' ')
    .replace(' . ', '. ');

  return (
    <Tooltip text={accessibleName}>
      <button
        type="button"
        className={`exercise-badge--changelog${reset ? ' exercise-badge--changelog-reset' : ''}`}
        aria-label={accessibleName}
        onClick={(e) => {
          e.stopPropagation();
          onClick();
        }}
      >
        <span aria-hidden="true">{reset ? '⟲' : '✎'}</span> {text}
      </button>
    </Tooltip>
  );
}

/**
 * The circle every completion and mastery indicator in the app is drawn from.
 *
 * The circles are an accessibility feature, not decoration: one indicator
 * vocabulary means a student learns "empty / half / full" once and reads it
 * everywhere, and each dot carries its wording in its accessible name and in a
 * hover tooltip, so the shape is never the only channel.
 *
 * Everything about the geometry lives here — diameter included — so a change
 * lands on every indicator at once and none of them can drift.
 */

import { Tooltip } from './Tooltip';

// Fast enough that a passing hover explains the dot, slow enough that dragging
// the pointer across a row of cards doesn't flash tooltips.
const HOVER_DELAY_MS = 500;

/** Rendered diameter in px. Authored geometry is in a 16-unit box and scaled. */
export const DOT_PX = 21;

/**
 * How much of the circle is filled:
 *
 * - `none` — no signal at all (nothing assessed, opted out): a muted dash,
 *   which must not read as "assessed, nothing met";
 * - `empty` / `half` / `full` — the progress axis, shared by every indicator;
 * - `attention` — off that axis: something needs work. A centred pip rather
 *   than a paler `empty`, because colour alone may never carry the difference.
 */
export type DotFill = 'none' | 'empty' | 'attention' | 'half' | 'full';

export function StateDot({
  variant,
  fill,
  target = false,
  label,
}: {
  /** Hue modifier — which signal this is (`progress-dot--<variant>`). */
  variant: string;
  fill: DotFill;
  /** Draw the outer ring that marks an assessed, not self-reported, verdict. */
  target?: boolean;
  /** Accessible name and tooltip text. Always a full phrase, never a bare word. */
  label: string;
}) {
  return (
    // Our own tooltip rather than a native `title`: the browser sits on a title
    // for a second or two, long enough that the dots read as unexplained.
    <Tooltip text={label} delay={HOVER_DELAY_MS}>
      <span
        className={`progress-dot progress-dot--${variant}`}
        data-fill={fill}
        role="img"
        aria-label={label}
      >
        <svg viewBox="0 0 16 16" width={DOT_PX} height={DOT_PX} aria-hidden="true" focusable="false">
          {target && <circle className="progress-dot__target" cx="8" cy="8" r="7" />}
          {fill === 'none' ? (
            <line className="progress-dot__na" x1="4.5" y1="8" x2="11.5" y2="8" />
          ) : (
            <>
              <circle className="progress-dot__ring" cx="8" cy="8" r="4.5" />
              {fill === 'half' && (
                <path className="progress-dot__fill" d="M8 3.5 A4.5 4.5 0 0 1 8 12.5 Z" />
              )}
              {fill === 'full' && <circle className="progress-dot__fill" cx="8" cy="8" r="4.5" />}
              {fill === 'attention' && (
                <circle className="progress-dot__fill" cx="8" cy="8" r="1.75" />
              )}
            </>
          )}
        </svg>
      </span>
    </Tooltip>
  );
}

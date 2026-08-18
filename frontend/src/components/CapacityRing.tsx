import { Tooltip } from './Tooltip';

// Geometry of the 16px dial: an 8-unit radius in a 20-unit box leaves room for
// the 2.5-unit stroke to sit inside the viewBox without clipping.
const RADIUS = 8;
const CIRCUMFERENCE = 2 * Math.PI * RADIUS;

// Where the colour changes. Three stops rather than a continuous blue→red
// sweep: the sweep passes through purple and muddy grey on the way, reading as
// noise rather than as a warning, and a stepped ramp survives being the only
// signal for someone who cannot separate the hues.
const WARN_AT = 0.6;
const LIMIT_AT = 0.9;

export interface CapacityRingProps {
  /** What is being measured, as it should read in the tooltip: "Message", "Code". */
  label: string;
  used: number;
  limit: number;
}

/**
 * A small dial showing how much of a character budget a part of the turn has
 * spent. Ambient by design: it is always present and neutral while there is
 * room, so the budget is something a student learns before they hit it rather
 * than an error they meet at the moment of sending.
 */
export function CapacityRing({ label, used, limit }: CapacityRingProps) {
  const ratio = limit > 0 ? Math.min(used / limit, 1) : 0;
  const tone = ratio >= LIMIT_AT ? ' capacity-ring--limit' : ratio >= WARN_AT ? ' capacity-ring--warn' : '';
  const description =
    `${label} uses ${used.toLocaleString('en-US')} characters ` +
    `out of a maximum of ${limit.toLocaleString('en-US')}`;

  return (
    <Tooltip text={description}>
      <svg
        className={`capacity-ring${tone}`}
        viewBox="0 0 20 20"
        width="16"
        height="16"
        role="progressbar"
        aria-label={label}
        aria-valuenow={used}
        aria-valuemin={0}
        aria-valuemax={limit}
        aria-valuetext={description}
      >
        <circle className="capacity-ring-track" cx="10" cy="10" r={RADIUS} />
        <circle
          className="capacity-ring-arc"
          cx="10"
          cy="10"
          r={RADIUS}
          strokeDasharray={CIRCUMFERENCE}
          // Fills clockwise from twelve o'clock: the whole circumference is the
          // gap at zero, and none of it once the budget is spent.
          strokeDashoffset={CIRCUMFERENCE * (1 - ratio)}
          transform="rotate(-90 10 10)"
        />
      </svg>
    </Tooltip>
  );
}

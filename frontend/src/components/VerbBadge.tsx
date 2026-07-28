import { Tooltip } from './Tooltip';
import { verbFullLabel, verbShortLabel } from '../lib/verbs';

// A mastery criterion's verb, shown beside its label. The verb fixes the evidence
// floor the grader applies, so it is what tells an author which exercise shapes can
// grade the criterion at all — hence it appears wherever criteria are read, not just
// where they are edited. The badge is terse ("predicts / traces") with the full
// definition on hover.

export function VerbBadge({ verb }: { verb: string | null | undefined }) {
  return (
    <Tooltip text={verbFullLabel(verb)}>
      <span className="criterion-verb-badge">{verbShortLabel(verb)}</span>
    </Tooltip>
  );
}

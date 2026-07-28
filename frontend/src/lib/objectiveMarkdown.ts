// Markdown rendering of a module's approved objectives, for the "Copy objectives"
// button on the exercise-config objectives panel and the course-config approved
// objectives panel.
//
// The clipboard is a one-way channel: whatever is missing from the text is missing
// for good. So each line carries the two fields an author actually reasons with —
// the criterion's **verb** (which fixes what evidence counts, and therefore which
// exercise shapes can grade it) and its **targeting state** — and a legend spells
// the glyphs out, since a bare "○" pasted into a doc or an LLM chat is otherwise
// unreadable. Glyphs match the on-screen ones (`lib/criterionTargeting`) so the
// copy and the panel it came from say the same thing.

import {
  criterionState,
  objectiveTargetingState,
  targetingGlyph,
  targetingShortLabel,
  type TargetingState,
  type UntargetedCriterion,
} from './criterionTargeting';
import { verbShortLabel } from './verbs';

export type MarkdownCriterion = {
  criterion_uid: string;
  label: string;
  position?: number;
  verb?: string | null;
};

export type MarkdownObjective = {
  label: string;
  covered: boolean;
  practice_excluded: boolean;
  criteria?: MarkdownCriterion[];
  untargeted_criteria?: UntargetedCriterion[];
};

const LEGEND_STATES: TargetingState[] = ['targeted', 'partial', 'untargeted', 'excluded'];

function legend(): string {
  const parts = LEGEND_STATES.map((s) => `${targetingGlyph(s)} ${targetingShortLabel(s)}`);
  return `Targeting: ${parts.join(' · ')}`;
}

export function objectivesToMarkdown(
  moduleTitle: string,
  objectives: MarkdownObjective[],
): string {
  const lines: string[] = [`# ${moduleTitle}`, ''];
  if (objectives.length === 0) {
    lines.push('_No approved objectives._', '');
    return lines.join('\n');
  }
  lines.push(legend(), '');

  for (const obj of objectives) {
    const criteria = [...(obj.criteria ?? [])].sort(
      (a, b) => (a.position ?? 0) - (b.position ?? 0),
    );
    const state = objectiveTargetingState(
      obj.covered,
      obj.untargeted_criteria,
      criteria.length,
      obj.practice_excluded,
    );
    const suffix = obj.practice_excluded ? ' (excluded from practice)' : '';
    lines.push(`## ${targetingGlyph(state)} ${obj.label}${suffix}`);
    if (criteria.length === 0) {
      lines.push('', '_No mastery criteria defined._', '');
      continue;
    }
    lines.push('');
    for (const c of criteria) {
      const cs = criterionState(
        obj.covered,
        obj.untargeted_criteria,
        c.criterion_uid,
        obj.practice_excluded,
      );
      // `*` rather than `-` for the bullet: the excluded glyph is an em dash, and
      // "- —" at the head of a line reads as two dashes doing one job.
      lines.push(`* ${targetingGlyph(cs)} (${verbShortLabel(c.verb)}) ${c.label}`);
    }
    lines.push('');
  }
  return lines.join('\n');
}

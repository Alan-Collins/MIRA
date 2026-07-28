// Markdown rendering of a module's objectives, for the "Copy" button on the
// exercise-config objectives panel and "Copy as Markdown" on the course-config
// approved objectives panel.
//
// The clipboard is a one-way channel: whatever is missing from the text is missing
// for good. So each line carries the two fields an author actually reasons with —
// the criterion's **verb** (which fixes what evidence counts, and therefore which
// exercise shapes can grade it) and its **targeting state** — and a legend spells
// the glyphs out, since a bare "○" pasted into a doc or an LLM chat is otherwise
// unreadable. Glyphs match the on-screen ones (`lib/criterionTargeting`).
//
// This is a **pure renderer**: it takes resolved targeting states and the exact
// objectives and criteria to print, and decides nothing about what is included.
// Filtering lives with the panel, so a copy cannot disagree with the view it was
// taken from — and a filtered criterion list can't skew an objective's rolled-up
// state, which is computed over the objective's *whole* criterion set.

import { targetingGlyph, targetingShortLabel, type TargetingState } from './criterionTargeting';
import { verbShortLabel } from './verbs';

export type MarkdownCriterion = {
  label: string;
  verb?: string | null;
  state: TargetingState;
};

export type MarkdownObjective = {
  label: string;
  state: TargetingState;
  /** Printed in the order given — the caller owns sorting and filtering. */
  criteria: MarkdownCriterion[];
  /** Titles of the exercises targeting this objective. Omit to print no exercise
   *  line at all; an empty array prints "no exercise targets this yet". */
  exercises?: string[];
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
    const suffix = obj.state === 'excluded' ? ' (excluded from practice)' : '';
    lines.push(`## ${targetingGlyph(obj.state)} ${obj.label}${suffix}`, '');

    if (obj.exercises) {
      lines.push(
        obj.exercises.length === 0
          ? '_No exercise targets this yet._'
          : `Targeted by: ${obj.exercises.join(', ')}`,
        '',
      );
    }

    if (obj.criteria.length === 0) {
      lines.push('_No mastery criteria defined._', '');
      continue;
    }
    for (const c of obj.criteria) {
      // `*` rather than `-` for the bullet: the excluded glyph is an em dash, and
      // "- —" at the head of a line reads as two dashes doing one job.
      lines.push(`* ${targetingGlyph(c.state)} (${verbShortLabel(c.verb)}) ${c.label}`);
    }
    lines.push('');
  }
  return lines.join('\n');
}

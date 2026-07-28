import { describe, expect, it } from 'vitest';
import { objectivesToMarkdown, type MarkdownObjective } from './objectiveMarkdown';

const objectives: MarkdownObjective[] = [
  {
    label: 'Trace a while loop',
    covered: true,
    practice_excluded: false,
    untargeted_criteria: [{ criterion_uid: 'c-predict', label: 'states the accumulator' }],
    criteria: [
      { criterion_uid: 'c-explain', label: 'explains why the loop terminates', position: 2, verb: 'explains_justifies' },
      { criterion_uid: 'c-predict', label: 'states the accumulator', position: 1, verb: 'predicts_traces' },
    ],
  },
  {
    label: 'Write a for loop',
    covered: false,
    practice_excluded: false,
    criteria: [
      { criterion_uid: 'c-write', label: 'writes a loop over a list', position: 1, verb: 'writes_implements' },
    ],
  },
];

describe('objectivesToMarkdown', () => {
  it('renders the module as an h1 and each objective as an h2', () => {
    const md = objectivesToMarkdown('Loops and Iteration', objectives);
    expect(md).toContain('# Loops and Iteration');
    expect(md).toContain('## ◐ Trace a while loop');
    expect(md).toContain('## ○ Write a for loop');
  });

  it('lists criteria in position order with their verb and targeting glyph', () => {
    const md = objectivesToMarkdown('Loops', objectives);
    const predictLine = '* ○ (predicts / traces) states the accumulator';
    const explainLine = '* ● (explains / justifies) explains why the loop terminates';
    expect(md).toContain(predictLine);
    expect(md).toContain(explainLine);
    expect(md.indexOf(predictLine)).toBeLessThan(md.indexOf(explainLine));
  });

  it('includes a legend so the glyphs are readable out of context', () => {
    const md = objectivesToMarkdown('Loops', objectives);
    expect(md).toContain('● targeted');
    expect(md).toContain('○ not targeted');
  });

  it('marks an excluded objective and does not report its criteria as gaps', () => {
    const md = objectivesToMarkdown('Loops', [
      {
        label: 'Recite the grammar',
        covered: false,
        practice_excluded: true,
        criteria: [{ criterion_uid: 'c1', label: 'names each keyword', position: 1, verb: 'states_defines' }],
      },
    ]);
    expect(md).toContain('## — Recite the grammar (excluded from practice)');
    expect(md).toContain('* — (states / defines) names each keyword');
  });

  it('notes an objective that has no criteria yet', () => {
    const md = objectivesToMarkdown('Loops', [
      { label: 'Undefined objective', covered: false, practice_excluded: false, criteria: [] },
    ]);
    expect(md).toContain('_No mastery criteria defined._');
  });

  it('falls back to the literal verb when none is stored', () => {
    const md = objectivesToMarkdown('Loops', [
      {
        label: 'Loose objective',
        covered: false,
        practice_excluded: false,
        criteria: [{ criterion_uid: 'c1', label: 'does the thing', position: 1 }],
      },
    ]);
    expect(md).toContain('* ○ (literal) does the thing');
  });

  it('returns just the heading when the module has no objectives', () => {
    expect(objectivesToMarkdown('Empty', [])).toContain('# Empty');
    expect(objectivesToMarkdown('Empty', [])).toContain('_No approved objectives._');
  });
});

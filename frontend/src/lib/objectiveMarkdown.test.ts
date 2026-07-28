import { describe, expect, it } from 'vitest';
import { objectivesToMarkdown, type MarkdownObjective } from './objectiveMarkdown';

const objectives: MarkdownObjective[] = [
  {
    label: 'Trace a while loop',
    state: 'partial',
    criteria: [
      { label: 'states the accumulator', verb: 'predicts_traces', state: 'untargeted' },
      { label: 'explains why the loop terminates', verb: 'explains_justifies', state: 'targeted' },
    ],
  },
  {
    label: 'Write a for loop',
    state: 'untargeted',
    criteria: [
      { label: 'writes a loop over a list', verb: 'writes_implements', state: 'untargeted' },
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

  it('lists criteria in the order given, with their verb and targeting glyph', () => {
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

  it('marks an excluded objective', () => {
    const md = objectivesToMarkdown('Loops', [
      {
        label: 'Recite the grammar',
        state: 'excluded',
        criteria: [{ label: 'names each keyword', verb: 'states_defines', state: 'excluded' }],
      },
    ]);
    expect(md).toContain('## — Recite the grammar (excluded from practice)');
    expect(md).toContain('* — (states / defines) names each keyword');
  });

  it('names the exercises targeting an objective when they are supplied', () => {
    const md = objectivesToMarkdown('Loops', [
      { ...objectives[0], exercises: ['Accumulator walkthrough', 'Loop clinic'] },
    ]);
    expect(md).toContain('Targeted by: Accumulator walkthrough, Loop clinic');
  });

  it('says so when an objective is shown with no exercise targeting it', () => {
    const md = objectivesToMarkdown('Loops', [{ ...objectives[0], exercises: [] }]);
    expect(md).toContain('No exercise targets this yet.');
  });

  it('omits the exercise line entirely when exercises are not supplied', () => {
    const md = objectivesToMarkdown('Loops', objectives);
    expect(md).not.toContain('Targeted by');
    expect(md).not.toContain('No exercise targets');
  });

  it('notes an objective that has no criteria', () => {
    const md = objectivesToMarkdown('Loops', [
      { label: 'Undefined objective', state: 'untargeted', criteria: [] },
    ]);
    expect(md).toContain('_No mastery criteria defined._');
  });

  it('falls back to the literal verb when none is stored', () => {
    const md = objectivesToMarkdown('Loops', [
      {
        label: 'Loose objective',
        state: 'untargeted',
        criteria: [{ label: 'does the thing', state: 'untargeted' }],
      },
    ]);
    expect(md).toContain('* ○ (literal) does the thing');
  });

  it('returns just the heading when there are no objectives', () => {
    expect(objectivesToMarkdown('Empty', [])).toContain('# Empty');
    expect(objectivesToMarkdown('Empty', [])).toContain('_No approved objectives._');
  });
});

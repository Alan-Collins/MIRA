import { describe, it, expect } from 'vitest';
import { summarizeTaTopic } from './taTopicSummary';

function makeTopic(over: Partial<Parameters<typeof summarizeTaTopic>[0]> = {}) {
  return {
    question: 'Why are tuples immutable?',
    objective_references: [{ objective_slug: 'tuple-mutability', criterion_uids: [] }],
    expected_answers: ['Item assignment raises TypeError.'],
    ...over,
  };
}

describe('summarizeTaTopic — headline', () => {
  it('uses the question as the headline when it is a single line', () => {
    expect(summarizeTaTopic(makeTopic()).headline).toBe('Why are tuples immutable?');
  });

  it('trims surrounding whitespace from the headline', () => {
    expect(summarizeTaTopic(makeTopic({ question: '  Why lists?  ' })).headline).toBe('Why lists?');
  });

  it('keeps only the first line and marks the truncation with an ellipsis', () => {
    const summary = summarizeTaTopic(makeTopic({ question: 'Why use a list?\nAnd when not to?' }));
    expect(summary.headline).toBe('Why use a list?…');
  });

  it('skips leading blank lines when picking the first line', () => {
    const summary = summarizeTaTopic(makeTopic({ question: '\n\nWhat is stdin?' }));
    expect(summary.headline).toBe('What is stdin?');
  });

  it('does not add an ellipsis when the trailing lines are only whitespace', () => {
    const summary = summarizeTaTopic(makeTopic({ question: 'What is stdin?\n\n   ' }));
    expect(summary.headline).toBe('What is stdin?');
  });

  it('falls back to an empty headline for a blank question', () => {
    expect(summarizeTaTopic(makeTopic({ question: '   ' })).headline).toBe('');
  });
});

describe('summarizeTaTopic — counts', () => {
  it('counts the linked objectives', () => {
    const summary = summarizeTaTopic(makeTopic({
      objective_references: [
        { objective_slug: 'a', criterion_uids: [] },
        { objective_slug: 'b', criterion_uids: ['crit-1'] },
      ],
    }));
    expect(summary.objectiveCount).toBe(2);
  });

  it('counts only non-blank expected answers', () => {
    const summary = summarizeTaTopic(makeTopic({ expected_answers: ['Lists are mutable.', '', '   '] }));
    expect(summary.answerCount).toBe(1);
  });

  it('treats missing arrays as empty', () => {
    const summary = summarizeTaTopic({ question: 'Q' });
    expect(summary.objectiveCount).toBe(0);
    expect(summary.answerCount).toBe(0);
  });
});

describe('summarizeTaTopic — missing pieces', () => {
  it('reports nothing missing for a fully filled topic', () => {
    expect(summarizeTaTopic(makeTopic()).missing).toEqual([]);
  });

  it('reports a blank question as missing', () => {
    expect(summarizeTaTopic(makeTopic({ question: '' })).missing).toEqual(['question']);
  });

  it('reports absent objective references as missing', () => {
    expect(summarizeTaTopic(makeTopic({ objective_references: [] })).missing).toEqual(['objectives']);
  });

  it('reports blank-only expected answers as missing', () => {
    expect(summarizeTaTopic(makeTopic({ expected_answers: [''] })).missing).toEqual(['expected answers']);
  });

  it('lists every missing piece in question/objectives/answers order', () => {
    const summary = summarizeTaTopic({ question: '', objective_references: [], expected_answers: [] });
    expect(summary.missing).toEqual(['question', 'objectives', 'expected answers']);
  });
});

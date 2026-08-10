import { describe, it, expect } from 'vitest';
import { objectiveSaveNotice } from './objectiveSaveNotice';

describe('objectiveSaveNotice', () => {
  it('says nothing when the save touched nothing beyond the objective', () => {
    expect(objectiveSaveNotice({ pruned_exercises: [], resettled_students: 0 })).toBeNull();
    expect(objectiveSaveNotice(null)).toBeNull();
    expect(objectiveSaveNotice({})).toBeNull();
  });

  it('counts exercises whose targeting was tidied', () => {
    const notice = objectiveSaveNotice({
      pruned_exercises: [
        { id: 1, title: 'Drill', unlinked_objective_slugs: [] },
        { id: 2, title: 'Quiz', unlinked_objective_slugs: [] },
      ],
      resettled_students: 0,
    });
    expect(notice).toMatch(/2 exercises/);
    // Nothing alarming happened to them, so none is named.
    expect(notice).not.toMatch(/Drill/);
  });

  it('names an exercise that stopped targeting the objective', () => {
    const notice = objectiveSaveNotice({
      pruned_exercises: [
        { id: 1, title: 'Branching drill', unlinked_objective_slugs: ['branching'] },
        { id: 2, title: 'Quiz', unlinked_objective_slugs: [] },
      ],
      resettled_students: 0,
    });
    expect(notice).toMatch(/Branching drill/);
    expect(notice).toMatch(/no longer targets/i);
  });

  it('reports deleted student evidence, which is the destructive half', () => {
    const notice = objectiveSaveNotice({ pruned_exercises: [], resettled_students: 3 });
    expect(notice).toMatch(/3 students/);
    expect(notice).toMatch(/deleted/i);
  });

  it('uses singular wording for one exercise and one student', () => {
    const notice = objectiveSaveNotice({
      pruned_exercises: [{ id: 1, title: 'Drill', unlinked_objective_slugs: [] }],
      resettled_students: 1,
    });
    expect(notice).toMatch(/1 exercise\b/);
    expect(notice).toMatch(/1 student\b/);
    expect(notice).not.toMatch(/exercises/);
    expect(notice).not.toMatch(/students/);
  });

  it('reports both halves together', () => {
    const notice = objectiveSaveNotice({
      pruned_exercises: [{ id: 7, title: 'Drill', unlinked_objective_slugs: ['branching'] }],
      resettled_students: 2,
    });
    expect(notice).toMatch(/Drill/);
    expect(notice).toMatch(/2 students/);
  });

  it('ignores a malformed payload rather than throwing', () => {
    expect(objectiveSaveNotice({ pruned_exercises: 'nope', resettled_students: 'lots' })).toBeNull();
  });
});

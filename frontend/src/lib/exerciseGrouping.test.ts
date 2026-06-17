import { describe, expect, it } from 'vitest';
import { CUSTOM_GROUP_TITLE, groupExercisesByModule } from './exerciseGrouping';

function item(id: number, moduleId: number | null, title: string | null, position: number | null) {
  return { exercise: { id, module_id: moduleId }, module_title: title, module_position: position };
}

describe('groupExercisesByModule', () => {
  it('returns no groups for an empty list', () => {
    expect(groupExercisesByModule([])).toEqual([]);
  });

  it('orders module groups by position then title', () => {
    const groups = groupExercisesByModule([
      item(1, 20, 'Beta', 2),
      item(2, 10, 'Alpha', 1),
    ]);
    expect(groups.map((g) => g.title)).toEqual(['Alpha', 'Beta']);
  });

  it('collects items into their module group preserving order', () => {
    const groups = groupExercisesByModule([
      item(1, 10, 'Alpha', 1),
      item(2, 10, 'Alpha', 1),
    ]);
    expect(groups).toHaveLength(1);
    expect(groups[0].items.map((i) => i.exercise.id)).toEqual([1, 2]);
  });

  it('places custom (module-less) exercises in a trailing Custom Exercises group', () => {
    const groups = groupExercisesByModule([
      item(1, null, null, null),
      item(2, 10, 'Alpha', 1),
    ]);
    expect(groups.map((g) => g.title)).toEqual(['Alpha', CUSTOM_GROUP_TITLE]);
    expect(groups[1].items.map((i) => i.exercise.id)).toEqual([1]);
  });

  it('treats items with a module_id but missing title as custom', () => {
    const groups = groupExercisesByModule([item(1, 10, null, null)]);
    expect(groups).toHaveLength(1);
    expect(groups[0].title).toBe(CUSTOM_GROUP_TITLE);
  });
});

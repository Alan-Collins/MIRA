import { describe, expect, it } from 'vitest';
import {
  CUSTOM_GROUP_TITLE,
  groupExercisesByModule,
  groupExercisesBySection,
} from './exerciseGrouping';

function item(id: number, moduleId: number | null, title: string | null, position: number | null) {
  return { exercise: { id, module_id: moduleId }, module_title: title, module_position: position };
}

function secItem(
  id: number,
  mod: [number, string, number] | null,
  sec: [number, string, number] | null,
) {
  return {
    exercise: { id, module_id: mod ? mod[0] : null },
    module_title: mod ? mod[1] : null,
    module_position: mod ? mod[2] : null,
    section_id: sec ? sec[0] : null,
    section_title: sec ? sec[1] : null,
    section_position: sec ? sec[2] : null,
  };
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

describe('groupExercisesBySection', () => {
  it('returns no sections for an empty list', () => {
    expect(groupExercisesBySection([])).toEqual([]);
  });

  it('nests modules under sections, ordered by section then module position', () => {
    const sections = groupExercisesBySection([
      secItem(1, [21, 'Py Wk2', 2], [2, 'Python', 1]),
      secItem(2, [20, 'Py Wk1', 1], [2, 'Python', 1]),
      secItem(3, [10, 'Bash Wk1', 1], [1, 'Bash', 0]),
    ]);
    expect(sections.map((s) => s.title)).toEqual(['Bash', 'Python']);
    expect(sections[1].modules.map((m) => m.title)).toEqual(['Py Wk1', 'Py Wk2']);
    expect(sections[0].modules[0].items.map((i) => i.exercise.id)).toEqual([3]);
  });

  it('places custom (module-less) exercises in a trailing Custom Exercises section', () => {
    const sections = groupExercisesBySection([
      secItem(1, null, null),
      secItem(2, [10, 'Bash Wk1', 1], [1, 'Bash', 0]),
    ]);
    expect(sections.map((s) => s.title)).toEqual(['Bash', CUSTOM_GROUP_TITLE]);
    expect(sections[1].modules[0].items.map((i) => i.exercise.id)).toEqual([1]);
  });

  it('treats a module item missing section info as custom', () => {
    const sections = groupExercisesBySection([secItem(1, [10, 'Wk1', 1], null)]);
    expect(sections).toHaveLength(1);
    expect(sections[0].title).toBe(CUSTOM_GROUP_TITLE);
  });
});

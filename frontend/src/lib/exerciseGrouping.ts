// Groups student exercise-list items into module rows for display.
//
// Real modules come first, ordered by module_position (then title); mentor-created
// custom exercises (no module) are collected into a trailing "Custom Exercises"
// group. Item order within a group is preserved (the backend already sorts items).

export const CUSTOM_GROUP_TITLE = 'Custom Exercises';
export const CUSTOM_GROUP_KEY = 'custom';

export type GroupableItem = {
  exercise: { module_id?: number | null };
  module_title?: string | null;
  module_position?: number | null;
};

export type ExerciseGroup<T> = { key: string; title: string; items: T[] };

export function groupExercisesByModule<T extends GroupableItem>(items: T[]): ExerciseGroup<T>[] {
  const custom: T[] = [];
  const byModule = new Map<number, { title: string; position: number; items: T[] }>();

  for (const item of items) {
    const moduleId = item.exercise.module_id;
    if (moduleId == null || !item.module_title) {
      custom.push(item);
      continue;
    }
    let group = byModule.get(moduleId);
    if (!group) {
      group = { title: item.module_title, position: item.module_position ?? 0, items: [] };
      byModule.set(moduleId, group);
    }
    group.items.push(item);
  }

  const groups: ExerciseGroup<T>[] = [...byModule.entries()]
    .sort((a, b) => a[1].position - b[1].position || a[1].title.localeCompare(b[1].title))
    .map(([id, group]) => ({ key: `mod:${id}`, title: group.title, items: group.items }));

  if (custom.length > 0) {
    groups.push({ key: CUSTOM_GROUP_KEY, title: CUSTOM_GROUP_TITLE, items: custom });
  }
  return groups;
}

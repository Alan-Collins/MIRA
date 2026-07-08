// Groups student exercise-list items for display.
//
// Two levels: Section → Module → items. Real modules always belong to a section;
// they are ordered by section_position then module_position. Mentor-created custom
// exercises (no module, hence no section) are collected into a trailing
// "Custom Exercises" section. Item order within a module is preserved (the backend
// already sorts items).

export const CUSTOM_GROUP_TITLE = 'Custom Exercises';
export const CUSTOM_GROUP_KEY = 'custom';
export const CUSTOM_SECTION_KEY = 'sec:custom';

export type GroupableItem = {
  exercise: { module_id?: number | null };
  module_title?: string | null;
  module_position?: number | null;
  section_id?: number | null;
  section_title?: string | null;
  section_position?: number | null;
};

export type ExerciseGroup<T> = { key: string; title: string; items: T[] };
export type ExerciseSectionGroup<T> = { key: string; title: string; modules: ExerciseGroup<T>[] };

// Flat module grouping (single level), preserved for callers that only need modules.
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

// Two-level grouping: Section → Module. Real modules nest under their section
// (ordered by section_position, then module_position); custom exercises land in a
// trailing "Custom Exercises" section holding a single module group.
export function groupExercisesBySection<T extends GroupableItem>(
  items: T[],
): ExerciseSectionGroup<T>[] {
  type ModuleAcc = { title: string; position: number; items: T[] };
  type SectionAcc = { title: string; position: number; modules: Map<number, ModuleAcc> };

  const bySection = new Map<number, SectionAcc>();
  const custom: T[] = [];

  for (const item of items) {
    const moduleId = item.exercise.module_id;
    const sectionId = item.section_id;
    if (moduleId == null || !item.module_title || sectionId == null || !item.section_title) {
      custom.push(item);
      continue;
    }
    let section = bySection.get(sectionId);
    if (!section) {
      section = {
        title: item.section_title,
        position: item.section_position ?? 0,
        modules: new Map(),
      };
      bySection.set(sectionId, section);
    }
    let module = section.modules.get(moduleId);
    if (!module) {
      module = { title: item.module_title, position: item.module_position ?? 0, items: [] };
      section.modules.set(moduleId, module);
    }
    module.items.push(item);
  }

  const sections: ExerciseSectionGroup<T>[] = [...bySection.entries()]
    .sort((a, b) => a[1].position - b[1].position || a[1].title.localeCompare(b[1].title))
    .map(([sectionId, section]) => ({
      key: `sec:${sectionId}`,
      title: section.title,
      modules: [...section.modules.entries()]
        .sort((a, b) => a[1].position - b[1].position || a[1].title.localeCompare(b[1].title))
        .map(([moduleId, module]) => ({
          key: `mod:${moduleId}`,
          title: module.title,
          items: module.items,
        })),
    }));

  if (custom.length > 0) {
    sections.push({
      key: CUSTOM_SECTION_KEY,
      title: CUSTOM_GROUP_TITLE,
      modules: [{ key: CUSTOM_GROUP_KEY, title: CUSTOM_GROUP_TITLE, items: custom }],
    });
  }
  return sections;
}

/**
 * Course-module ordering, shared by every manager surface that lists modules.
 *
 * A module's `position` is scoped to its *section* — each section restarts at 0
 * — so sorting a run's modules by position alone interleaves the sections
 * ("Bash 1", "Python 1", "Bash 2", "Python 2"). Modules are therefore ordered
 * section-first: the section's own order, then the module's position inside it,
 * with `id` (creation order) as a stable tiebreak. Titles and slugs never enter
 * the ordering. Mirrors `CourseRepository.list_modules` on the backend, so a
 * locally re-sorted list matches what the API returns.
 */

export type OrderableSection = { id: number; position: number; slug: string };
export type OrderableModule = { id: number; section_id: number; position: number };

/** Rank a section the way `list_sections` does: position, then slug. */
function sectionRank(sections: OrderableSection[]): Map<number, number> {
  const ranked = [...sections].sort(
    (a, b) => a.position - b.position || a.slug.localeCompare(b.slug),
  );
  return new Map(ranked.map((s, index) => [s.id, index]));
}

/** A copy of `modules` in section-then-position order. Never mutates the input. */
export function sortModulesBySection<M extends OrderableModule>(
  modules: M[],
  sections: OrderableSection[],
): M[] {
  const rank = sectionRank(sections);
  // A module whose section is missing (stale cache, partial fetch) sorts last
  // rather than vanishing from the list.
  const rankOf = (m: M) => rank.get(m.section_id) ?? Number.MAX_SAFE_INTEGER;
  return [...modules].sort(
    (a, b) => rankOf(a) - rankOf(b) || a.position - b.position || a.id - b.id,
  );
}

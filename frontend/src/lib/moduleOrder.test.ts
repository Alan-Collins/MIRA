import { describe, it, expect } from 'vitest';
import { sortModulesBySection } from './moduleOrder';

const SECTIONS = [
  // "Python" leads despite sorting after "Bash" by name.
  { id: 1, slug: 'python', position: 0 },
  { id: 2, slug: 'bash', position: 1 },
];

// Deliberately shuffled, and each section restarts its positions at 0.
const MODULES = [
  { id: 40, section_id: 2, position: 1, title: 'Bash 2' },
  { id: 10, section_id: 1, position: 0, title: 'Python 1' },
  { id: 30, section_id: 2, position: 0, title: 'Bash 1' },
  { id: 20, section_id: 1, position: 1, title: 'Python 2' },
];

describe('sortModulesBySection', () => {
  it('groups modules by section order, then by position within the section', () => {
    expect(sortModulesBySection(MODULES, SECTIONS).map((m) => m.title)).toEqual([
      'Python 1',
      'Python 2',
      'Bash 1',
      'Bash 2',
    ]);
  });

  it('ignores module titles entirely — only section and position decide', () => {
    // Same modules, but the section order is flipped: the titles are unchanged
    // yet the whole listing inverts.
    const flipped = [
      { id: 1, slug: 'python', position: 1 },
      { id: 2, slug: 'bash', position: 0 },
    ];
    expect(sortModulesBySection(MODULES, flipped).map((m) => m.title)).toEqual([
      'Bash 1',
      'Bash 2',
      'Python 1',
      'Python 2',
    ]);
  });

  it('breaks a position tie by id (creation order), not by name', () => {
    const tied = [
      { id: 9, section_id: 1, position: 0, title: 'Zeta' },
      { id: 8, section_id: 1, position: 0, title: 'Alpha' },
    ];
    expect(sortModulesBySection(tied, SECTIONS).map((m) => m.title)).toEqual(['Alpha', 'Zeta']);
  });

  it('sorts sections of equal position by slug, matching the backend listing', () => {
    const sameRank = [
      { id: 1, slug: 'python', position: 0 },
      { id: 2, slug: 'bash', position: 0 },
    ];
    expect(sortModulesBySection(MODULES, sameRank).map((m) => m.title)).toEqual([
      'Bash 1',
      'Bash 2',
      'Python 1',
      'Python 2',
    ]);
  });

  it('puts modules with an unknown section last rather than dropping them', () => {
    const orphaned = [...MODULES, { id: 50, section_id: 99, position: 0, title: 'Orphan' }];
    expect(sortModulesBySection(orphaned, SECTIONS).map((m) => m.title)).toEqual([
      'Python 1',
      'Python 2',
      'Bash 1',
      'Bash 2',
      'Orphan',
    ]);
  });

  it('does not mutate the input array', () => {
    const input = [...MODULES];
    sortModulesBySection(input, SECTIONS);
    expect(input.map((m) => m.title)).toEqual(MODULES.map((m) => m.title));
  });
});

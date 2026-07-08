import { describe, it, expect } from 'vitest';
import {
  STUDENT_SECTIONS,
  MANAGER_SECTIONS,
  isDirectSection,
  sectionNavLabel,
  sectionTargetRoute,
  sectionTargetState,
  isSectionActive,
} from './appShellNav';

function section(sections: typeof STUDENT_SECTIONS, id: string) {
  const s = sections.find((x) => x.id === id);
  if (!s) throw new Error(`no section ${id}`);
  return s;
}

describe('appShellNav — section model', () => {
  it('treats a single-item section as direct and multi-item as a landing section', () => {
    const account = section(MANAGER_SECTIONS, 'account');
    const content = section(MANAGER_SECTIONS, 'content');
    expect(isDirectSection(account)).toBe(true);
    expect(isDirectSection(content)).toBe(false);
  });

  it('a direct section links straight to its single item', () => {
    const account = section(MANAGER_SECTIONS, 'account');
    expect(sectionNavLabel(account)).toBe('Settings');
    expect(sectionTargetRoute(account)).toBe('settings');
    expect(sectionTargetState(account)).toBeUndefined();
  });

  it('a multi-item section links to its landing route under the section label', () => {
    const practice = section(STUDENT_SECTIONS, 'practice');
    expect(sectionNavLabel(practice)).toBe('Practice');
    expect(sectionTargetRoute(practice)).toBe('practice');
    expect(sectionTargetState(practice)).toBeUndefined();
  });

  it('marks a section active on its landing route and any member route', () => {
    const practice = section(STUDENT_SECTIONS, 'practice');
    expect(isSectionActive(practice, 'practice')).toBe(true);
    expect(isSectionActive(practice, 'exercise-list')).toBe(true);
    expect(isSectionActive(practice, 'persona-select')).toBe(true);
    expect(isSectionActive(practice, 'objectives')).toBe(false);
  });

  it('exposes each exercise kind with an availability hint and a description', () => {
    const practice = section(STUDENT_SECTIONS, 'practice');
    const ta = practice.items.find((i) => i.label === 'TA Office Hours')!;
    expect(ta.availabilityKind).toBe('ta_office_hours');
    expect(ta.state).toEqual({ kind: 'ta_office_hours' });
    expect(ta.description.length).toBeGreaterThan(0);
    const mentor = practice.items.find((i) => i.label === 'Mentor Chat')!;
    expect(mentor.availabilityKind).toBeUndefined();
  });

  it('every landing route is unique across roles for unambiguous routing', () => {
    const multi = [...STUDENT_SECTIONS, ...MANAGER_SECTIONS].filter((s) => !isDirectSection(s));
    const routes = multi.map((s) => s.landingRoute);
    expect(new Set(routes).size).toBe(routes.length);
  });
});

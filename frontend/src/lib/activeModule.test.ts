import { describe, expect, it } from 'vitest';
import { activeModuleId, type ModuleWindow } from './activeModule';

const NOW = new Date('2026-06-15T12:00:00Z');

function mod(id: number, title: string, starts: string | null, ends: string | null): ModuleWindow {
  return { id, title, starts_at: starts, ends_at: ends };
}

describe('activeModuleId', () => {
  it('returns null when no modules are active at `now`', () => {
    const modules = [mod(1, 'Past', '2026-01-01', '2026-02-01')];
    expect(activeModuleId(modules, NOW)).toBeNull();
  });

  it('returns null for an empty list', () => {
    expect(activeModuleId([], NOW)).toBeNull();
  });

  it('selects the single module whose window contains now', () => {
    const modules = [
      mod(1, 'Past', '2026-01-01', '2026-02-01'),
      mod(2, 'Current', '2026-06-01', '2026-06-30'),
      mod(3, 'Future', '2026-07-01', '2026-08-01'),
    ];
    expect(activeModuleId(modules, NOW)).toBe(2);
  });

  it('treats null bounds as open-ended', () => {
    const modules = [mod(1, 'Open', null, null)];
    expect(activeModuleId(modules, NOW)).toBe(1);
  });

  it('tie-breaks overlapping active modules by later start date', () => {
    const modules = [
      mod(1, 'Earlier start', '2026-06-01', '2026-06-30'),
      mod(2, 'Later start', '2026-06-10', '2026-06-30'),
    ];
    expect(activeModuleId(modules, NOW)).toBe(2);
  });

  it('tie-breaks equal starts by later end date', () => {
    const modules = [
      mod(1, 'Ends sooner', '2026-06-10', '2026-06-20'),
      mod(2, 'Ends later', '2026-06-10', '2026-06-30'),
    ];
    expect(activeModuleId(modules, NOW)).toBe(2);
  });

  it('tie-breaks equal windows alphabetically by title', () => {
    const modules = [
      mod(1, 'Bravo', '2026-06-10', '2026-06-30'),
      mod(2, 'Alpha', '2026-06-10', '2026-06-30'),
    ];
    expect(activeModuleId(modules, NOW)).toBe(2);
  });
});

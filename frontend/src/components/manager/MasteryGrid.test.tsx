import { describe, expect, it } from 'vitest';
import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import type { MasteryGrid as MasteryGridData } from './MasteryGrid';
import { MasteryGrid } from './MasteryGrid';

const zero = {
  mastered: 0,
  partial: 0,
  struggling: 0,
  not_observed: 0,
  misconception: 0,
};

const FIXTURE: MasteryGridData = {
  modules: [
    {
      module_id: 1,
      module_title: 'Python 1',
      position: 0,
      objectives: [
        {
          objective_id: 10,
          objective_slug: 'python-types',
          objective_label: 'Python types',
          student_count: 5,
          counts: { ...zero, mastered: 3, partial: 1, not_observed: 1, misconception: 1 },
          criteria: [
            {
              criterion_id: 100,
              label: 'knows what str is',
              student_count: 5,
              counts: { ...zero, mastered: 5 },
            },
            {
              criterion_id: 101,
              label: 'a second criterion',
              student_count: 1,
              counts: { ...zero, mastered: 1 },
            },
          ],
        },
        {
          objective_id: 11,
          objective_slug: 'assignment',
          objective_label: 'Assignment',
          student_count: 5,
          counts: { ...zero, mastered: 5 },
          criteria: [],
        },
      ],
    },
    {
      module_id: null,
      module_title: 'Ungrouped',
      position: -1,
      objectives: [
        {
          objective_id: 20,
          objective_slug: 'orphan',
          objective_label: 'Orphan',
          student_count: 1,
          counts: { ...zero, not_observed: 1 },
          criteria: [],
        },
      ],
    },
  ],
};

/** Objective-row labels in render order, ignoring module and criterion rows.
 *  An objective with criteria carries an expand caret; one without does not. */
function objectiveOrder(): string[] {
  return screen
    .getAllByRole('row')
    .filter((row) => row.className.includes('mastery-grid-objective-row'))
    .map((row) => (within(row).getAllByRole('cell')[0].textContent ?? '').replace(/^[▸▾]\s*/, ''));
}

describe('MasteryGrid', () => {
  it('renders the denominator, four progress columns and misconceptions, in order', () => {
    render(<MasteryGrid grid={FIXTURE} />);
    // Each header is a sort button; the caret beside it is aria-hidden, so the
    // accessible name is still just the column label.
    const headers = screen
      .getAllByRole('columnheader')
      .map((h) => within(h).getByRole('button').textContent?.replace(/[↕↑↓]/g, ''));
    expect(headers).toEqual([
      'Objective',
      'Students',
      'Mastered',
      'Partial',
      'Struggling',
      'Not observed',
      'Open misconception',
    ]);
  });

  it('shows module titles and objective rollup counts by default', () => {
    render(<MasteryGrid grid={FIXTURE} />);
    expect(screen.getByText('Python 1')).toBeInTheDocument();
    const objRow = screen.getByText('Python types').closest('tr')!;
    const cells = within(objRow).getAllByRole('cell').map((c) => c.textContent);
    // [label, students, mastered, partial, struggling, not observed, open misconception]
    expect(cells.slice(1)).toEqual(['5', '3', '1', '0', '1', '1']);
  });

  it('hides criterion rows until the objective is expanded', async () => {
    render(<MasteryGrid grid={FIXTURE} />);
    expect(screen.queryByText(/knows what str is/)).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: /Python types/ }));
    const critRow = screen.getByText(/knows what str is/).closest('tr')!;
    const cells = within(critRow).getAllByRole('cell').map((c) => c.textContent);
    expect(cells.slice(1)).toEqual(['5', '5', '0', '0', '0', '0']);
  });

  // Not every student uses MIRA, so the row states what its counts are out of.
  it('says the students with evidence are the denominator', () => {
    render(<MasteryGrid grid={FIXTURE} />);
    expect(screen.getByText(/students with evidence/i)).toBeInTheDocument();
  });

  it('collapsing a module hides its objective rows', async () => {
    render(<MasteryGrid grid={FIXTURE} />);
    expect(screen.getByText('Python types')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: /Python 1/ }));
    expect(screen.queryByText('Python types')).not.toBeInTheDocument();
  });

  it('renders an empty-state message when there are no modules', () => {
    render(<MasteryGrid grid={{ modules: [] }} />);
    expect(screen.getByText(/no objective mastery data/i)).toBeInTheDocument();
  });

  describe('module filter', () => {
    it('shows every module when no module is selected', () => {
      render(<MasteryGrid grid={FIXTURE} moduleId="all" />);
      expect(screen.getByText('Python 1')).toBeInTheDocument();
      expect(screen.getByText('Ungrouped')).toBeInTheDocument();
    });

    it('narrows to the selected module', () => {
      render(<MasteryGrid grid={FIXTURE} moduleId={1} />);
      expect(screen.getByText('Python 1')).toBeInTheDocument();
      // Ungrouped objectives belong to no module, so a module selection excludes
      // them — the same rule the overview applies to module-less evidence.
      expect(screen.queryByText('Ungrouped')).not.toBeInTheDocument();
      expect(screen.queryByText('Orphan')).not.toBeInTheDocument();
    });

    it('says so rather than looking broken when the module has no objectives', () => {
      render(<MasteryGrid grid={FIXTURE} moduleId={99} />);
      expect(screen.getByText(/no objective mastery data/i)).toBeInTheDocument();
    });
  });

  describe('column sorting', () => {
    it('sorts objectives by name, ascending then descending', async () => {
      render(<MasteryGrid grid={FIXTURE} moduleId={1} />);
      expect(objectiveOrder()).toEqual(['Python types', 'Assignment']);

      const header = screen.getByRole('button', { name: 'Objective' });
      await userEvent.click(header);
      expect(objectiveOrder()).toEqual(['Assignment', 'Python types']);

      await userEvent.click(header);
      expect(objectiveOrder()).toEqual(['Python types', 'Assignment']);
    });

    it('sorts objectives by a status count', async () => {
      render(<MasteryGrid grid={FIXTURE} moduleId={1} />);
      await userEvent.click(screen.getByRole('button', { name: 'Mastered' }));
      // 3 before 5 ascending.
      expect(objectiveOrder()).toEqual(['Python types', 'Assignment']);

      await userEvent.click(screen.getByRole('button', { name: 'Mastered' }));
      expect(objectiveOrder()).toEqual(['Assignment', 'Python types']);
    });

    it('marks the sorted column for screen readers', async () => {
      render(<MasteryGrid grid={FIXTURE} moduleId={1} />);
      const column = screen.getByRole('columnheader', { name: /Mastered/ });
      expect(column).toHaveAttribute('aria-sort', 'none');

      await userEvent.click(within(column).getByRole('button'));
      expect(column).toHaveAttribute('aria-sort', 'ascending');
    });

    it('sorts criteria within an expanded objective too', async () => {
      render(<MasteryGrid grid={FIXTURE} moduleId={1} />);
      await userEvent.click(screen.getByRole('button', { name: /Python types/ }));
      const criteria = () =>
        screen
          .getAllByRole('row')
          .filter((row) => row.className.includes('mastery-grid-criterion-row'))
          .map((row) => within(row).getAllByRole('cell')[0].textContent);
      expect(criteria()).toEqual(['– knows what str is', '– a second criterion']);

      await userEvent.click(screen.getByRole('button', { name: 'Objective' }));
      expect(criteria()).toEqual(['– a second criterion', '– knows what str is']);
    });

    it('sorts within each module rather than flattening them together', async () => {
      render(<MasteryGrid grid={FIXTURE} moduleId="all" />);
      await userEvent.click(screen.getByRole('button', { name: 'Objective' }));
      // Modules keep their own order and their objectives sort inside them.
      expect(objectiveOrder()).toEqual(['Assignment', 'Python types', 'Orphan']);
    });
  });
});

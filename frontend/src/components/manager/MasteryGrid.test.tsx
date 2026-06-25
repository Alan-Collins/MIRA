import { describe, expect, it } from 'vitest';
import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import type { MasteryGrid as MasteryGridData } from './MasteryGrid';
import { MasteryGrid } from './MasteryGrid';

const zero = {
  mastered: 0,
  partial: 0,
  struggling: 0,
  misconception: 0,
  insufficient_evidence: 0,
  not_observed: 0,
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
          counts: { ...zero, mastered: 3, partial: 1, misconception: 1 },
          criteria: [
            {
              criterion_id: 100,
              label: 'knows what str is',
              counts: { ...zero, mastered: 5 },
            },
          ],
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
          counts: { ...zero, insufficient_evidence: 1 },
          criteria: [],
        },
      ],
    },
  ],
};

describe('MasteryGrid', () => {
  it('renders six status columns in order', () => {
    render(<MasteryGrid grid={FIXTURE} />);
    const headers = screen.getAllByRole('columnheader').map((h) => h.textContent);
    expect(headers).toEqual([
      'Objective',
      'Mastered',
      'Partial',
      'Struggling',
      'Misconception',
      'Insufficient Evidence',
      'Not Observed',
    ]);
  });

  it('shows module titles and objective rollup counts by default', () => {
    render(<MasteryGrid grid={FIXTURE} />);
    expect(screen.getByText('Python 1')).toBeInTheDocument();
    const objRow = screen.getByText('Python types').closest('tr')!;
    const cells = within(objRow).getAllByRole('cell').map((c) => c.textContent);
    // [label, mastered, partial, struggling, misconception, insufficient, not_observed]
    expect(cells.slice(1)).toEqual(['3', '1', '0', '1', '0', '0']);
  });

  it('hides criterion rows until the objective is expanded', async () => {
    render(<MasteryGrid grid={FIXTURE} />);
    expect(screen.queryByText(/knows what str is/)).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: /Python types/ }));
    const critRow = screen.getByText(/knows what str is/).closest('tr')!;
    const cells = within(critRow).getAllByRole('cell').map((c) => c.textContent);
    expect(cells.slice(1)).toEqual(['5', '0', '0', '0', '0', '0']);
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
});

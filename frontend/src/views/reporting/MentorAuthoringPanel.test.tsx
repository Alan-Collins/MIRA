import { describe, it, expect } from 'vitest';
import { render, screen, within } from '@testing-library/react';

import { MentorAuthoringPanel } from './MentorAuthoringPanel';
import { NO_REPORT_FILTERS } from './tableTools';
import type { MentorAuthoringRow } from './types';

function makeRow(over: Partial<MentorAuthoringRow> = {}): MentorAuthoringRow {
  return {
    objective_id: 1,
    objective_slug: 'loop-invariants',
    objective_label: 'Loop invariants',
    course_run_id: 4,
    module_id: 9,
    mentor_exercise_count: 0,
    course_exercise_count: 0,
    student_count: 0,
    by_kind: {},
    ...over,
  };
}

function renderPanel(rows: MentorAuthoringRow[]) {
  return render(
    <MentorAuthoringPanel rows={rows} filters={NO_REPORT_FILTERS} hideEmpty={false} />,
  );
}

describe('MentorAuthoringPanel', () => {
  it('shows mentor demand beside the course’s own coverage', () => {
    renderPanel([
      makeRow({ mentor_exercise_count: 3, student_count: 2, course_exercise_count: 1 }),
    ]);
    const row = screen.getByText('Loop invariants').closest('tr')!;
    expect(within(row).getByText('3')).toBeInTheDocument();
    expect(within(row).getByText('2')).toBeInTheDocument();
  });

  it('flags an objective the mentor builds for and the course does not', () => {
    // The actionable cell: students have been routing around this gap one at a
    // time, and no other view puts the two numbers side by side.
    renderPanel([
      makeRow({ mentor_exercise_count: 4, student_count: 3, course_exercise_count: 0 }),
    ]);
    const row = screen.getByText('Loop invariants').closest('tr')!;
    expect(within(row).getByText(/gap/i)).toBeInTheDocument();
  });

  it('does not flag a gap where the course already offers practice', () => {
    renderPanel([
      makeRow({ mentor_exercise_count: 4, student_count: 3, course_exercise_count: 2 }),
    ]);
    const row = screen.getByText('Loop invariants').closest('tr')!;
    expect(within(row).queryByText(/gap/i)).toBeNull();
  });

  it('does not flag an objective nobody asked the mentor about', () => {
    renderPanel([makeRow({ mentor_exercise_count: 0, course_exercise_count: 0 })]);
    const row = screen.getByText('Loop invariants').closest('tr')!;
    expect(within(row).queryByText(/gap/i)).toBeNull();
  });

  it('summarises which kinds of practice the mentor reached for', () => {
    renderPanel([
      makeRow({
        mentor_exercise_count: 3,
        by_kind: { broken_code: 2, pair_coding: 1 },
      }),
    ]);
    expect(screen.getByText(/Broken code ×2/)).toBeInTheDocument();
    expect(screen.getByText(/Pair coding ×1/)).toBeInTheDocument();
  });

  it('falls back to the slug when an objective has no label', () => {
    renderPanel([makeRow({ objective_label: null })]);
    expect(screen.getByText('loop-invariants')).toBeInTheDocument();
  });

  it('reports an empty result rather than a bare table', () => {
    renderPanel([]);
    expect(screen.getByText(/no approved objectives yet/i)).toBeInTheDocument();
  });
});

describe('MentorAuthoringPanel — practice beyond the objectives', () => {
  it('lists what students asked the mentor for that no objective describes', () => {
    render(
      <MentorAuthoringPanel
        rows={[makeRow()]}
        untargeted={[
          {
            course_run_id: 4,
            module_id: 9,
            module_title: 'Pipelines',
            mentor_exercise_count: 2,
            student_count: 2,
            by_kind: { pair_coding: 2 },
            titles: ['Parse a VCF file', 'Tee a pipeline'],
          },
        ]}
        filters={NO_REPORT_FILTERS}
        hideEmpty={false}
      />,
    );
    const table = screen.getByRole('table', { name: /practice beyond the objectives/i });
    const row = within(table).getByText('Pipelines').closest('tr')!;
    expect(within(row).getByText(/Parse a VCF file/)).toBeInTheDocument();
    expect(within(row).getByText(/Tee a pipeline/)).toBeInTheDocument();
  });

  it('omits the table when there is no untargeted practice', () => {
    renderPanel([makeRow()]);
    expect(screen.queryByRole('table', { name: /practice beyond the objectives/i })).toBeNull();
  });
});

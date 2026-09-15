import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';

import { DraftExerciseModal } from './DraftExerciseModal';
import type { PickableObjective } from './ObjectivePicker';

const OBJECTIVES: PickableObjective[] = [
  {
    id: 1,
    slug: 'list-comprehensions',
    label: 'List comprehensions',
    module_id: 10,
    practice_excluded: false,
    covered: false,
    criteria: [{ criterion_uid: 'crit-1', label: 'Filtering', position: 1 }],
  },
];
const MODULES = [{ id: 10, title: 'Week 1', position: 1 }];

function renderModal(overrides: Partial<Parameters<typeof DraftExerciseModal>[0]> = {}) {
  const props = {
    kind: 'pair_coding' as const,
    objectives: OBJECTIVES,
    modules: MODULES,
    selectedModuleId: null,
    selection: {},
    subject: '',
    drafting: false,
    error: null,
    hasCourseRun: true,
    onToggle: vi.fn(),
    onToggleCriterion: vi.fn(),
    onSelectExcluded: vi.fn(),
    onChangeSubject: vi.fn(),
    onCancel: vi.fn(),
    onDraft: vi.fn(),
    ...overrides,
  };
  render(<DraftExerciseModal {...props} />);
  return props;
}

describe('DraftExerciseModal', () => {
  it('shows the kind in the heading', () => {
    renderModal({ kind: 'broken_code' });
    expect(screen.getByRole('dialog', { name: 'Draft exercise with AI' })).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: /broken code/i })).toBeInTheDocument();
  });

  it('disables Draft with neither an objective nor a subject', () => {
    renderModal({ selection: {}, subject: '   ' });
    expect(screen.getByRole('button', { name: 'Draft' })).toBeDisabled();
  });

  // An exercise may target no objective, so its draft need not either: the
  // subject hint is then the whole brief.
  it('enables Draft from a subject alone', () => {
    renderModal({ selection: {}, subject: 'probe a FASTA parser' });
    expect(screen.getByRole('button', { name: 'Draft' })).toBeEnabled();
  });

  it('enables Draft once an objective is selected', () => {
    renderModal({ selection: { 'list-comprehensions': [] } });
    expect(screen.getByRole('button', { name: 'Draft' })).toBeEnabled();
  });

  it('calls onDraft when Draft is clicked', async () => {
    const user = userEvent.setup();
    const props = renderModal({ selection: { 'list-comprehensions': ['crit-1'] } });
    await user.click(screen.getByRole('button', { name: 'Draft' }));
    expect(props.onDraft).toHaveBeenCalledOnce();
  });

  it('shows a loading label and disables actions while drafting', () => {
    renderModal({ selection: { 'list-comprehensions': [] }, drafting: true });
    expect(screen.getByRole('button', { name: 'Drafting…' })).toBeDisabled();
    expect(screen.getByRole('button', { name: 'Cancel' })).toBeDisabled();
  });

  it('surfaces an error message', () => {
    renderModal({ error: 'Drafting failed (502)' });
    expect(screen.getByText('Drafting failed (502)')).toBeInTheDocument();
  });

  it('prompts to pick a course run when none is selected', () => {
    renderModal({ hasCourseRun: false });
    expect(screen.getByText(/select a course run/i)).toBeInTheDocument();
  });

  it('reports the subject change', async () => {
    const user = userEvent.setup();
    const props = renderModal();
    await user.type(screen.getByLabelText('Subject hint'), 'x');
    expect(props.onChangeSubject).toHaveBeenCalledWith('x');
  });
});

import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';

import { ConfirmDeleteModal } from './ConfirmDeleteModal';

describe('ConfirmDeleteModal', () => {
  it('renders item label and title', () => {
    render(
      <ConfirmDeleteModal
        title="Delete module"
        itemLabel={<strong>Week 1</strong>}
        childCounts={{}}
        onBack={vi.fn()}
        onConfirm={vi.fn()}
      />,
    );

    expect(screen.getByRole('dialog', { name: 'Delete module' })).toHaveAttribute('aria-modal', 'true');
    expect(screen.getByRole('heading', { name: 'Delete module' })).toBeInTheDocument();
    expect(screen.getByText('Week 1')).toBeInTheDocument();
  });

  it('shows "Checking impact…" when childCounts is null', () => {
    render(
      <ConfirmDeleteModal
        title="Delete course run"
        itemLabel={<strong>CS1</strong>}
        childCounts={null}
        onBack={vi.fn()}
        onConfirm={vi.fn()}
      />,
    );

    expect(screen.getByText('Checking impact…')).toBeInTheDocument();
  });

  it('hides the impact list when all counts are zero', () => {
    render(
      <ConfirmDeleteModal
        title="Delete material"
        itemLabel={<strong>Notes</strong>}
        childCounts={{ modules: 0, materials: 0 }}
        onBack={vi.fn()}
        onConfirm={vi.fn()}
      />,
    );

    expect(screen.queryByRole('list')).not.toBeInTheDocument();
    expect(screen.queryByText(/associated items/i)).not.toBeInTheDocument();
  });

  it('renders only non-zero counts', () => {
    render(
      <ConfirmDeleteModal
        title="Delete course run"
        itemLabel={<strong>CS1</strong>}
        childCounts={{ modules: 2, materials: 0, exercises: 1 }}
        onBack={vi.fn()}
        onConfirm={vi.fn()}
      />,
    );

    expect(screen.getByText('2 modules')).toBeInTheDocument();
    expect(screen.getByText('1 exercises')).toBeInTheDocument();
    expect(screen.queryByText('0 materials')).not.toBeInTheDocument();
  });

  it('calls onBack when Back is clicked', async () => {
    const user = userEvent.setup();
    const onBack = vi.fn();
    render(
      <ConfirmDeleteModal
        title="Delete module"
        itemLabel={<strong>Week 1</strong>}
        childCounts={{}}
        onBack={onBack}
        onConfirm={vi.fn()}
      />,
    );

    await user.click(screen.getByRole('button', { name: 'Back' }));

    expect(onBack).toHaveBeenCalledOnce();
  });

  it('labels the back button for callers where backing out undoes something', async () => {
    // The objective editor's removal is only revertible from here, so "Back" would
    // understate what the button does.
    const user = userEvent.setup();
    const onBack = vi.fn();
    render(
      <ConfirmDeleteModal
        title="Delete mastery criterion"
        itemLabel={<strong>Writes if/elif/else</strong>}
        childCounts={{}}
        backLabel="Keep criterion"
        onBack={onBack}
        onConfirm={vi.fn()}
      />,
    );

    expect(screen.queryByRole('button', { name: 'Back' })).not.toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Keep criterion' }));

    expect(onBack).toHaveBeenCalledOnce();
  });

  it('calls onConfirm when Confirm delete is clicked', async () => {
    const user = userEvent.setup();
    const onConfirm = vi.fn();
    render(
      <ConfirmDeleteModal
        title="Delete module"
        itemLabel={<strong>Week 1</strong>}
        childCounts={{}}
        onBack={vi.fn()}
        onConfirm={onConfirm}
      />,
    );

    await user.click(screen.getByRole('button', { name: 'Confirm delete' }));

    expect(onConfirm).toHaveBeenCalledOnce();
  });
});

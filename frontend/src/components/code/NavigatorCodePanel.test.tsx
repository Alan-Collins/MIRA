import { describe, it, expect, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { NavigatorCodePanel } from './NavigatorCodePanel';
import type { CodeSnapshot } from '../../lib/protocol';

function makeSnapshot(content: string, ts = '2024-01-01T00:00:00.000Z'): CodeSnapshot {
  return { language: 'python', content, ts };
}

const SINGLE = [makeSnapshot('x = 1')];
const TWO = [makeSnapshot('x = 1', '2024-01-01T00:00:00.000Z'), makeSnapshot('x = 2', '2024-01-01T00:01:00.000Z')];
const THREE = [
  makeSnapshot('x = 1', '2024-01-01T00:00:00.000Z'),
  makeSnapshot('x = 2', '2024-01-01T00:01:00.000Z'),
  makeSnapshot('x = 3', '2024-01-01T00:02:00.000Z'),
];

describe('NavigatorCodePanel — navigation arrows', () => {
  it('does not render navigation arrows when history has only one entry', () => {
    render(<NavigatorCodePanel history={SINGLE} historyIndex={0} onBack={vi.fn()} onForward={vi.fn()} />);
    expect(screen.queryByRole('button', { name: /back/i })).toBeNull();
    expect(screen.queryByRole('button', { name: /forward/i })).toBeNull();
  });

  it('renders back and forward arrows when history has two or more entries', () => {
    render(<NavigatorCodePanel history={TWO} historyIndex={1} onBack={vi.fn()} onForward={vi.fn()} />);
    expect(screen.getByRole('button', { name: /back/i })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /forward/i })).toBeInTheDocument();
  });

  it('back arrow is disabled at the first entry', () => {
    render(<NavigatorCodePanel history={TWO} historyIndex={0} onBack={vi.fn()} onForward={vi.fn()} />);
    expect(screen.getByRole('button', { name: /back/i })).toBeDisabled();
  });

  it('back arrow is enabled when not at the first entry', () => {
    render(<NavigatorCodePanel history={TWO} historyIndex={1} onBack={vi.fn()} onForward={vi.fn()} />);
    expect(screen.getByRole('button', { name: /back/i })).not.toBeDisabled();
  });

  it('forward arrow is disabled at the latest entry', () => {
    render(<NavigatorCodePanel history={TWO} historyIndex={1} onBack={vi.fn()} onForward={vi.fn()} />);
    expect(screen.getByRole('button', { name: /forward/i })).toBeDisabled();
  });

  it('forward arrow is enabled when not at the latest entry', () => {
    render(<NavigatorCodePanel history={TWO} historyIndex={0} onBack={vi.fn()} onForward={vi.fn()} />);
    expect(screen.getByRole('button', { name: /forward/i })).not.toBeDisabled();
  });

  it('calls onBack when back arrow is clicked', async () => {
    const user = userEvent.setup();
    const onBack = vi.fn();
    render(<NavigatorCodePanel history={TWO} historyIndex={1} onBack={onBack} onForward={vi.fn()} />);
    await user.click(screen.getByRole('button', { name: /back/i }));
    expect(onBack).toHaveBeenCalledOnce();
  });

  it('calls onForward when forward arrow is clicked', async () => {
    const user = userEvent.setup();
    const onForward = vi.fn();
    render(<NavigatorCodePanel history={TWO} historyIndex={0} onBack={vi.fn()} onForward={onForward} />);
    await user.click(screen.getByRole('button', { name: /forward/i }));
    expect(onForward).toHaveBeenCalledOnce();
  });
});

describe('NavigatorCodePanel — step label', () => {
  it('shows "Current" label when at the latest entry', () => {
    render(<NavigatorCodePanel history={TWO} historyIndex={1} onBack={vi.fn()} onForward={vi.fn()} />);
    expect(screen.getByText('Current')).toBeInTheDocument();
  });

  it('shows step label when viewing a historical entry', () => {
    render(<NavigatorCodePanel history={THREE} historyIndex={1} onBack={vi.fn()} onForward={vi.fn()} />);
    expect(screen.getByText('Step 2 of 3')).toBeInTheDocument();
  });

  it('shows step 1 when viewing the first of three entries', () => {
    render(<NavigatorCodePanel history={THREE} historyIndex={0} onBack={vi.fn()} onForward={vi.fn()} />);
    expect(screen.getByText('Step 1 of 3')).toBeInTheDocument();
  });
});

describe('NavigatorCodePanel — historical state indicator', () => {
  it('adds historical CSS class to wrapper when not at latest entry', () => {
    const { container } = render(
      <NavigatorCodePanel history={TWO} historyIndex={0} onBack={vi.fn()} onForward={vi.fn()} />
    );
    expect(container.firstChild).toHaveClass('historical');
  });

  it('does not add historical CSS class when at the latest entry', () => {
    const { container } = render(
      <NavigatorCodePanel history={TWO} historyIndex={1} onBack={vi.fn()} onForward={vi.fn()} />
    );
    expect(container.firstChild).not.toHaveClass('historical');
  });
});

describe('NavigatorCodePanel — diff view', () => {
  it('shows Source and Diff buttons when at index > 0', () => {
    render(<NavigatorCodePanel history={TWO} historyIndex={1} onBack={vi.fn()} onForward={vi.fn()} />);
    expect(screen.getByRole('button', { name: /source/i })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /diff/i })).toBeInTheDocument();
  });

  it('does not show Diff button when at index 0 (no previous state)', () => {
    render(<NavigatorCodePanel history={TWO} historyIndex={0} onBack={vi.fn()} onForward={vi.fn()} />);
    expect(screen.queryByRole('button', { name: /diff/i })).toBeNull();
  });
});

describe('NavigatorCodePanel — view mode persistence', () => {
  it('auto-switches to Diff when first arriving at a state with a diff', () => {
    render(<NavigatorCodePanel history={TWO} historyIndex={1} onBack={vi.fn()} onForward={vi.fn()} />);
    expect(screen.getByRole('button', { name: /diff/i })).toHaveClass('active');
  });

  it('preserves Source view when navigating between two diff states', async () => {
    const user = userEvent.setup();
    const { rerender } = render(
      <NavigatorCodePanel history={THREE} historyIndex={2} onBack={vi.fn()} onForward={vi.fn()} />,
    );
    await user.click(screen.getByRole('button', { name: /source/i }));
    expect(screen.getByRole('button', { name: /source/i })).toHaveClass('active');

    rerender(<NavigatorCodePanel history={THREE} historyIndex={1} onBack={vi.fn()} onForward={vi.fn()} />);
    expect(screen.getByRole('button', { name: /source/i })).toHaveClass('active');
  });

  it('preserves Diff view when navigating between two diff states', async () => {
    const user = userEvent.setup();
    const { rerender } = render(
      <NavigatorCodePanel history={THREE} historyIndex={1} onBack={vi.fn()} onForward={vi.fn()} />,
    );
    // already on Diff (auto-switched); navigate forward
    rerender(<NavigatorCodePanel history={THREE} historyIndex={2} onBack={vi.fn()} onForward={vi.fn()} />);
    expect(screen.getByRole('button', { name: /diff/i })).toHaveClass('active');
  });

  it('auto-switches to Diff when a new snapshot arrives', async () => {
    const user = userEvent.setup();
    const { rerender } = render(
      <NavigatorCodePanel history={TWO} historyIndex={1} onBack={vi.fn()} onForward={vi.fn()} />,
    );
    await user.click(screen.getByRole('button', { name: /source/i }));
    expect(screen.getByRole('button', { name: /source/i })).toHaveClass('active');

    const FOUR = [...THREE, makeSnapshot('x = 4', '2024-01-01T00:03:00.000Z')];
    rerender(<NavigatorCodePanel history={FOUR} historyIndex={3} onBack={vi.fn()} onForward={vi.fn()} />);
    expect(screen.getByRole('button', { name: /diff/i })).toHaveClass('active');
  });
});

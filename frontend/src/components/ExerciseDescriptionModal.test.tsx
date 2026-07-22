import { describe, it, expect, vi } from 'vitest';
import { fireEvent, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

import { ExerciseDescriptionModal } from './ExerciseDescriptionModal';

describe('ExerciseDescriptionModal', () => {
  it('renders plain description text', () => {
    render(<ExerciseDescriptionModal description="Practice recursion." onClose={() => {}} />);
    expect(screen.getByRole('dialog')).toBeInTheDocument();
    expect(screen.getByText('Practice recursion.')).toBeInTheDocument();
  });

  it('renders markdown headings', () => {
    render(<ExerciseDescriptionModal description={'## Goal\n\nWrite a parser.'} onClose={() => {}} />);
    expect(screen.getByRole('heading', { name: 'Goal' })).toBeInTheDocument();
  });

  it('renders markdown bullet lists', () => {
    render(
      <ExerciseDescriptionModal description={'- first step\n- second step'} onClose={() => {}} />
    );
    const items = screen.getAllByRole('listitem');
    expect(items).toHaveLength(2);
    expect(items[0]).toHaveTextContent('first step');
    expect(items[1]).toHaveTextContent('second step');
  });

  it('renders fenced code blocks as a pre/code element', () => {
    const { container } = render(
      <ExerciseDescriptionModal
        description={'```python\nprint("hi")\n```'}
        onClose={() => {}}
      />
    );
    const code = container.querySelector('pre code');
    expect(code).not.toBeNull();
    expect(code).toHaveTextContent('print("hi")');
  });

  it('renders inline emphasis and code spans', () => {
    const { container } = render(
      <ExerciseDescriptionModal description={'Use **bold** and `x = 1` here.'} onClose={() => {}} />
    );
    expect(container.querySelector('strong')).toHaveTextContent('bold');
    expect(container.querySelector('code')).toHaveTextContent('x = 1');
  });

  it('sanitizes script tags out of the description', () => {
    const { container } = render(
      <ExerciseDescriptionModal
        description={'Safe text<script>window.pwned = true;</script>'}
        onClose={() => {}}
      />
    );
    expect(container.querySelector('script')).toBeNull();
    expect(screen.getByText(/Safe text/)).toBeInTheDocument();
  });

  it('calls onClose when the close button is clicked', async () => {
    const onClose = vi.fn();
    render(<ExerciseDescriptionModal description="Anything" onClose={onClose} />);
    await userEvent.click(screen.getByRole('button', { name: /close/i }));
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it('closes on a genuine backdrop click', () => {
    const onClose = vi.fn();
    render(<ExerciseDescriptionModal description="Anything" onClose={onClose} />);
    const overlay = screen.getByRole('dialog').parentElement as HTMLElement;

    fireEvent.mouseDown(overlay);
    fireEvent.click(overlay);

    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it('does not close when a corner-resize drag ends on the backdrop', () => {
    const onClose = vi.fn();
    render(<ExerciseDescriptionModal description="Anything" onClose={onClose} />);
    const dialog = screen.getByRole('dialog');
    const overlay = dialog.parentElement as HTMLElement;

    fireEvent.mouseDown(dialog);
    fireEvent.click(overlay);

    expect(onClose).not.toHaveBeenCalled();
  });
});

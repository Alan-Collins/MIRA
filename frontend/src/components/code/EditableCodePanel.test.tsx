import { describe, it, expect, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { EditableCodePanel } from './EditableCodePanel';

describe('EditableCodePanel', () => {
  it('renders the current value in the textarea', () => {
    render(<EditableCodePanel language="python" value="print('hello')" onChange={() => {}} />);
    const textarea = screen.getByRole('textbox');
    expect(textarea).toHaveValue("print('hello')");
  });

  it('calls onChange with new value when user types', async () => {
    const user = userEvent.setup();
    const handleChange = vi.fn();
    render(<EditableCodePanel language="python" value="" onChange={handleChange} />);
    const textarea = screen.getByRole('textbox');
    await user.type(textarea, 'x = 1');
    expect(handleChange).toHaveBeenCalled();
    const lastCall = handleChange.mock.calls[handleChange.mock.calls.length - 1];
    expect(lastCall[0]).toContain('1');
  });

  it('shows the panel title "Code"', () => {
    render(<EditableCodePanel language="python" value="" onChange={() => {}} />);
    expect(screen.getByText('Code')).toBeInTheDocument();
  });

  it('shows python filename badge for python language', () => {
    render(<EditableCodePanel language="python" value="" onChange={() => {}} />);
    expect(screen.getByText('solution.py')).toBeInTheDocument();
  });

  it('shows bash filename badge for bash language', () => {
    render(<EditableCodePanel language="bash" value="" onChange={() => {}} />);
    expect(screen.getByText('solution.sh')).toBeInTheDocument();
  });

  it('textarea has spellCheck disabled', () => {
    render(<EditableCodePanel language="python" value="code" onChange={() => {}} />);
    const textarea = screen.getByRole('textbox');
    expect(textarea).toHaveAttribute('spellcheck', 'false');
  });

  it('textarea is not readOnly by default', () => {
    render(<EditableCodePanel language="python" value="code" onChange={() => {}} />);
    expect(screen.getByRole('textbox')).not.toHaveAttribute('readonly');
  });

  it('textarea is readOnly when readOnly prop is true', () => {
    render(<EditableCodePanel language="python" value="code" onChange={() => {}} readOnly />);
    expect(screen.getByRole('textbox')).toHaveAttribute('readonly');
  });

  it('does not call onChange when readOnly and user tries to type', async () => {
    const user = userEvent.setup();
    const handleChange = vi.fn();
    render(<EditableCodePanel language="python" value="x = 1" onChange={handleChange} readOnly />);
    await user.type(screen.getByRole('textbox'), 'abc');
    expect(handleChange).not.toHaveBeenCalled();
  });
});

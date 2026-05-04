import { describe, it, expect, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { ChatInput } from './ChatInput';

describe('ChatInput', () => {
  it('renders a textarea with placeholder text', () => {
    render(<ChatInput onSend={vi.fn()} />);
    expect(screen.getByRole('textbox')).toBeInTheDocument();
  });

  it('renders a disabled send button when textarea is empty', () => {
    render(<ChatInput onSend={vi.fn()} />);
    expect(screen.getByRole('button')).toBeDisabled();
  });

  it('renders an enabled send button when textarea has content', async () => {
    const user = userEvent.setup();
    render(<ChatInput onSend={vi.fn()} />);
    await user.type(screen.getByRole('textbox'), 'hello');
    expect(screen.getByRole('button')).not.toBeDisabled();
  });

  it('calls onSend with the trimmed text when Enter is pressed', async () => {
    const user = userEvent.setup();
    const onSend = vi.fn();
    render(<ChatInput onSend={onSend} />);
    await user.type(screen.getByRole('textbox'), 'hello{Enter}');
    expect(onSend).toHaveBeenCalledWith('hello');
  });

  it('does NOT call onSend when Shift+Enter is pressed', async () => {
    const user = userEvent.setup();
    const onSend = vi.fn();
    render(<ChatInput onSend={onSend} />);
    await user.type(screen.getByRole('textbox'), 'hello');
    await user.keyboard('{Shift>}{Enter}{/Shift}');
    expect(onSend).not.toHaveBeenCalled();
  });

  it('does NOT call onSend when Enter is pressed on whitespace-only content', async () => {
    const user = userEvent.setup();
    const onSend = vi.fn();
    render(<ChatInput onSend={onSend} />);
    await user.type(screen.getByRole('textbox'), '   {Enter}');
    expect(onSend).not.toHaveBeenCalled();
  });

  it('clears the textarea after sending via Enter', async () => {
    const user = userEvent.setup();
    render(<ChatInput onSend={vi.fn()} />);
    const textarea = screen.getByRole('textbox');
    await user.type(textarea, 'hello{Enter}');
    expect((textarea as HTMLTextAreaElement).value).toBe('');
  });

  it('calls onSend when the send button is clicked', async () => {
    const user = userEvent.setup();
    const onSend = vi.fn();
    render(<ChatInput onSend={onSend} />);
    await user.type(screen.getByRole('textbox'), 'click test');
    await user.click(screen.getByRole('button'));
    expect(onSend).toHaveBeenCalledWith('click test');
  });

  it('trims leading/trailing whitespace before calling onSend', async () => {
    const user = userEvent.setup();
    const onSend = vi.fn();
    render(<ChatInput onSend={onSend} />);
    await user.type(screen.getByRole('textbox'), '  hello  {Enter}');
    expect(onSend).toHaveBeenCalledWith('hello');
  });

  it('button is disabled when content is only whitespace', async () => {
    const user = userEvent.setup();
    render(<ChatInput onSend={vi.fn()} />);
    await user.type(screen.getByRole('textbox'), '   ');
    expect(screen.getByRole('button')).toBeDisabled();
  });

  it('textarea has maxLength of 2000', () => {
    render(<ChatInput onSend={vi.fn()} />);
    expect((screen.getByRole('textbox') as HTMLTextAreaElement).maxLength).toBe(2000);
  });

  it('does not show character counter when content is short', async () => {
    const user = userEvent.setup();
    render(<ChatInput onSend={vi.fn()} />);
    await user.type(screen.getByRole('textbox'), 'hello');
    expect(screen.queryByText(/\/2000/)).not.toBeInTheDocument();
  });

  it('shows character counter when content exceeds 1800 characters', async () => {
    const user = userEvent.setup();
    render(<ChatInput onSend={vi.fn()} />);
    const textarea = screen.getByRole('textbox') as HTMLTextAreaElement;
    await user.type(textarea, 'x'.repeat(1801));
    expect(screen.getByText('1801/2000')).toBeInTheDocument();
  });

  it('adds limit CSS class on counter when content reaches 2000 characters', async () => {
    const user = userEvent.setup();
    render(<ChatInput onSend={vi.fn()} />);
    const textarea = screen.getByRole('textbox') as HTMLTextAreaElement;
    await user.type(textarea, 'x'.repeat(2000));
    const counter = screen.getByText('2000/2000');
    expect(counter).toHaveClass('char-counter--limit');
  });
});

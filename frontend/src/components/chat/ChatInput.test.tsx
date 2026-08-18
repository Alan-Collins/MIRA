import { describe, it, expect, vi } from 'vitest';
import { fireEvent, render, screen } from '@testing-library/react';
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

  it('shows character counter when content exceeds 1800 characters', () => {
    render(<ChatInput onSend={vi.fn()} />);
    const textarea = screen.getByRole('textbox') as HTMLTextAreaElement;
    fireEvent.change(textarea, { target: { value: 'x'.repeat(1801) } });
    expect(screen.getByText('1801/2000')).toBeInTheDocument();
  });

  it('adds limit CSS class on counter when content reaches 2000 characters', () => {
    render(<ChatInput onSend={vi.fn()} />);
    const textarea = screen.getByRole('textbox') as HTMLTextAreaElement;
    fireEvent.change(textarea, { target: { value: 'x'.repeat(2000) } });
    const counter = screen.getByText('2000/2000');
    expect(counter).toHaveClass('char-counter--limit');
  });
});

describe('ChatInput — capacity dial', () => {
  it('shows a dial for the typed message from the start', () => {
    render(<ChatInput onSend={vi.fn()} />);
    const dial = screen.getByRole('progressbar');
    expect(dial).toHaveAttribute('aria-valuenow', '0');
    expect(dial).toHaveAttribute('aria-valuemax', '2000');
  });

  it('tracks what has been typed', () => {
    render(<ChatInput onSend={vi.fn()} />);
    fireEvent.change(screen.getByRole('textbox'), { target: { value: 'x'.repeat(600) } });
    expect(screen.getByRole('progressbar')).toHaveAttribute('aria-valuenow', '600');
  });

  it('describes the message budget in words', () => {
    render(<ChatInput onSend={vi.fn()} />);
    fireEvent.change(screen.getByRole('textbox'), { target: { value: 'x'.repeat(600) } });
    expect(screen.getByRole('progressbar')).toHaveAttribute(
      'aria-valuetext',
      'Message uses 600 characters out of a maximum of 2,000',
    );
  });
});

describe('ChatInput — a refused send keeps the text', () => {
  it('keeps the typed text when onSend reports the message was not sent', async () => {
    const user = userEvent.setup();
    render(<ChatInput onSend={() => false} />);
    const textarea = screen.getByRole('textbox') as HTMLTextAreaElement;
    await user.type(textarea, 'my careful question{Enter}');
    expect(textarea.value).toBe('my careful question');
  });

  it('clears the textarea when onSend reports success', async () => {
    const user = userEvent.setup();
    render(<ChatInput onSend={() => true} />);
    const textarea = screen.getByRole('textbox') as HTMLTextAreaElement;
    await user.type(textarea, 'went fine{Enter}');
    expect(textarea.value).toBe('');
  });

  it('still clears for a handler that returns nothing', async () => {
    const user = userEvent.setup();
    render(<ChatInput onSend={vi.fn()} />);
    const textarea = screen.getByRole('textbox') as HTMLTextAreaElement;
    await user.type(textarea, 'legacy handler{Enter}');
    expect(textarea.value).toBe('');
  });
});

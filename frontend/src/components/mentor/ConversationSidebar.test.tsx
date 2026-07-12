import { describe, it, expect, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

vi.mock('../../lib/auth', () => ({
  getToken: () => 'test-token',
  getUsername: () => 'testuser',
  getUserRole: () => 'user',
}));

const CONVERSATIONS = [
  { conv_id: 'mentor-standalone-aaa', title: 'Python Basics', created_at: '2024-01-01T00:00:00Z', last_message_at: '2024-01-03T10:00:00Z' },
  { conv_id: 'mentor-standalone-bbb', title: null, created_at: '2024-01-02T00:00:00Z', last_message_at: '2024-01-02T09:00:00Z' },
];

async function renderSidebar(overrides: Partial<Parameters<typeof import('./ConversationSidebar').ConversationSidebar>[0]> = {}) {
  const { ConversationSidebar } = await import('./ConversationSidebar');
  const defaults = {
    conversations: CONVERSATIONS,
    activeConvId: null as string | null,
    onSelect: vi.fn(),
    onNew: vi.fn(),
    onRename: vi.fn(),
  };
  return render(<ConversationSidebar {...defaults} {...overrides} />);
}

describe('ConversationSidebar — rendering', () => {
  it('renders all conversation titles', async () => {
    await renderSidebar();
    expect(screen.getByText('Python Basics')).toBeInTheDocument();
  });

  it('renders fallback title for untitled conversations', async () => {
    await renderSidebar();
    expect(screen.getByText('Conversation 2')).toBeInTheDocument();
  });

  it('renders a New Conversation button', async () => {
    await renderSidebar();
    expect(screen.getByRole('button', { name: /new conversation/i })).toBeInTheDocument();
  });

  it('applies active class to the active conversation', async () => {
    await renderSidebar({ activeConvId: 'mentor-standalone-aaa' });
    const item = screen.getByText('Python Basics').closest('li');
    expect(item).toHaveClass('active');
  });

  it('does not apply active class to inactive conversations', async () => {
    await renderSidebar({ activeConvId: 'mentor-standalone-aaa' });
    const item = screen.getByText('Conversation 2').closest('li');
    expect(item).not.toHaveClass('active');
  });
});

describe('ConversationSidebar — interactions', () => {
  it('calls onNew when New Conversation button is clicked', async () => {
    const user = userEvent.setup();
    const onNew = vi.fn();
    await renderSidebar({ onNew });
    await user.click(screen.getByRole('button', { name: /new conversation/i }));
    expect(onNew).toHaveBeenCalledOnce();
  });

  it('calls onSelect with conv_id when a conversation is clicked', async () => {
    const user = userEvent.setup();
    const onSelect = vi.fn();
    await renderSidebar({ onSelect });
    await user.click(screen.getByText('Python Basics'));
    expect(onSelect).toHaveBeenCalledWith('mentor-standalone-aaa');
  });
});

describe('ConversationSidebar — inline rename', () => {
  it('clicking a title turns it into an input', async () => {
    const user = userEvent.setup();
    await renderSidebar({ activeConvId: 'mentor-standalone-aaa' });
    await user.click(screen.getByText('Python Basics'));
    expect(screen.getByRole('textbox')).toBeInTheDocument();
  });

  it('blurring the input calls onRename with new value', async () => {
    const user = userEvent.setup();
    const onRename = vi.fn();
    await renderSidebar({ activeConvId: 'mentor-standalone-aaa', onRename });
    await user.click(screen.getByText('Python Basics'));
    const input = screen.getByRole('textbox');
    await user.clear(input);
    await user.type(input, 'New Title');
    await user.tab(); // trigger blur
    expect(onRename).toHaveBeenCalledWith('mentor-standalone-aaa', 'New Title');
  });

  it('blurring with empty input does not call onRename and reverts title', async () => {
    const user = userEvent.setup();
    const onRename = vi.fn();
    await renderSidebar({ activeConvId: 'mentor-standalone-aaa', onRename });
    await user.click(screen.getByText('Python Basics'));
    const input = screen.getByRole('textbox');
    await user.clear(input); // leave empty
    await user.tab(); // blur without typing anything
    expect(onRename).not.toHaveBeenCalled();
    expect(screen.getByText('Python Basics')).toBeInTheDocument();
  });
});

describe('ConversationSidebar — ordering and starred filter', () => {
  const MIXED = [
    { conv_id: 'a', title: 'Oldest', created_at: '2024-01-01T00:00:00Z', last_message_at: '2024-01-01T00:00:00Z' },
    { conv_id: 'b', title: 'Newest starred', created_at: '2024-01-05T00:00:00Z', last_message_at: '2024-01-05T00:00:00Z', starred: true },
    { conv_id: 'c', title: 'Middle', created_at: '2024-01-03T00:00:00Z', last_message_at: '2024-01-03T00:00:00Z' },
  ];

  function renderedTitles(): string[] {
    return Array.from(document.querySelectorAll('.conv-sidebar__title')).map(
      (el) => el.textContent?.replace('★', '').trim() ?? '',
    );
  }

  it('orders conversations newest-first regardless of input order (no starred pinning)', async () => {
    await renderSidebar({ conversations: MIXED });
    // Starred "Newest starred" leads only because it is the most recent — not because it is starred.
    expect(renderedTitles()).toEqual(['Newest starred', 'Middle', 'Oldest']);
  });

  it('offers a "Starred only" filter when a starred conversation exists, and applies it newest-first', async () => {
    const user = userEvent.setup();
    await renderSidebar({ conversations: MIXED });
    const toggle = screen.getByRole('checkbox', { name: /starred only/i });
    await user.click(toggle);
    expect(renderedTitles()).toEqual(['Newest starred']);
  });

  it('does not offer the starred filter when nothing is starred', async () => {
    await renderSidebar({ conversations: CONVERSATIONS });
    expect(screen.queryByRole('checkbox', { name: /starred only/i })).toBeNull();
  });
});

describe('ConversationSidebar — empty-string title', () => {
  it('renders fallback title when title is an empty string', async () => {
    const { ConversationSidebar } = await import('./ConversationSidebar');
    render(
      <ConversationSidebar
        conversations={[
          { conv_id: 'mentor-standalone-aaa', title: '', created_at: '2024-01-01T00:00:00Z', last_message_at: null },
        ]}
        activeConvId="mentor-standalone-aaa"
        onSelect={vi.fn()}
        onNew={vi.fn()}
        onRename={vi.fn()}
      />
    );
    expect(screen.getByText('Conversation 1')).toBeInTheDocument();
  });
});

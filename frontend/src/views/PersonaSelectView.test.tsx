import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

const mockNavigate = vi.fn();
vi.mock('../lib/navigate', () => ({ navigate: mockNavigate }));

const mockGetOrCreate = vi.fn(() => 'office_hours_1_0-testid');
vi.mock('../lib/convId', () => ({
  getOrCreateConvIdForPersona: (exerciseId: number, topicIndex: number, updatedAt: string) =>
    mockGetOrCreate(exerciseId, topicIndex, updatedAt),
}));

const EXERCISE = {
  id: 1, kind: 'ta_office_hours', title: 'Intro Python',
  description: 'Learn Python basics', topics: null,
  ta_topics: [
    { uid: 'lists', question: 'Can you explain lists?' },
    { uid: 'tuples', question: 'Can you explain tuples?' },
    { uid: 'dicts', question: 'Can you explain dictionaries?' },
  ],
  persona_names: 'Kai\nAisha\nRaid', is_active: true,
  created_at: '2026-01-01T00:00:00Z', updated_at: '2026-01-01T00:00:00Z',
};

async function renderView(exercise = EXERCISE) {
  vi.resetModules();
  const { PersonaSelectView } = await import('./PersonaSelectView');
  return render(<PersonaSelectView exercise={exercise} />);
}

describe('PersonaSelectView — renders personas', () => {
  beforeEach(() => {
    mockNavigate.mockReset();
    mockGetOrCreate.mockReset();
    mockGetOrCreate.mockReturnValue('office_hours_1_0-testid');
  });

  it('renders one card per topic/persona pair', async () => {
    await renderView();
    expect(screen.getByText('Kai')).toBeInTheDocument();
    expect(screen.getByText('Aisha')).toBeInTheDocument();
    expect(screen.getByText('Raid')).toBeInTheDocument();
  });

  it('shows the exercise description on each persona card', async () => {
    await renderView();
    const descriptions = screen.getAllByText('Learn Python basics');
    expect(descriptions).toHaveLength(3);
  });

  it('shows topic questions without expected answer components', async () => {
    await renderView();
    expect(screen.getByText('Can you explain lists?')).toBeInTheDocument();
    expect(screen.getByText('Can you explain tuples?')).toBeInTheDocument();
    expect(screen.queryByText(/expected/i)).not.toBeInTheDocument();
  });

  it('shows the exercise title', async () => {
    await renderView();
    expect(screen.getByText('Intro Python')).toBeInTheDocument();
  });
});

describe('PersonaSelectView — navigation', () => {
  beforeEach(() => {
    mockNavigate.mockReset();
    mockGetOrCreate.mockReset();
  });

  it('clicking first persona navigates to ta-office-hours with topicIndex 0', async () => {
    mockGetOrCreate.mockReturnValue('office_hours_1_0-abc');
    await renderView();
    await userEvent.click(screen.getByText('Kai').closest('[role="button"]')!);
    expect(mockNavigate).toHaveBeenCalledWith(
      'ta-office-hours',
      expect.objectContaining({ topicIndex: 0, exerciseId: 1 })
    );
  });

  it('clicking second persona navigates with topicIndex 1', async () => {
    mockGetOrCreate.mockReturnValue('office_hours_1_1-abc');
    await renderView();
    await userEvent.click(screen.getByText('Aisha').closest('[role="button"]')!);
    expect(mockNavigate).toHaveBeenCalledWith(
      'ta-office-hours',
      expect.objectContaining({ topicIndex: 1, exerciseId: 1 })
    );
  });

  it('passes the convId from getOrCreateConvIdForPersona in navigation state', async () => {
    mockGetOrCreate.mockReturnValue('office_hours_1_0-specific');
    await renderView();
    await userEvent.click(screen.getByText('Kai').closest('[role="button"]')!);
    expect(mockNavigate).toHaveBeenCalledWith(
      'ta-office-hours',
      expect.objectContaining({ convId: 'office_hours_1_0-specific' })
    );
  });

  it('back button navigates to exercise-list for ta_office_hours', async () => {
    await renderView();
    await userEvent.click(screen.getByRole('button', { name: /back/i }));
    expect(mockNavigate).toHaveBeenCalledWith(
      'exercise-list',
      expect.objectContaining({ kind: 'ta_office_hours' })
    );
  });
});

describe('PersonaSelectView — topic progress labels', () => {
  beforeEach(() => {
    mockNavigate.mockReset();
    mockGetOrCreate.mockReset();
  });

  it('defaults each topic to Not Started when topic_states is missing', async () => {
    await renderView();
    expect(screen.getAllByText('Not Started')).toHaveLength(3);
  });

  it('renders the matching badge per topic from topic_states', async () => {
    const exercise = {
      ...EXERCISE,
      topic_states: [
        { topic_uid: 'lists', status: 'in_progress' as const },
        { topic_uid: 'tuples', status: 'finished' as const },
        // 'dicts' missing → defaults to not_started
      ],
    };
    await renderView(exercise);
    expect(screen.getByText('In Progress')).toBeInTheDocument();
    expect(screen.getByText('In Progress')).toHaveClass('badge--in-progress');
    expect(screen.getByText('Finished')).toBeInTheDocument();
    expect(screen.getByText('Finished')).toHaveClass('badge--finished');
    expect(screen.getByText('Not Started')).toBeInTheDocument();
  });
});

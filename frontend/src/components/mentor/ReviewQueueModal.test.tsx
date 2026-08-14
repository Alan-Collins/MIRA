import { describe, it, expect, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import { ReviewQueueModal } from './ReviewQueueModal';
import type { PendingShare } from '../../lib/reviewQueue';

vi.mock('../../lib/reviewQueue', async () => {
  const actual = await vi.importActual<typeof import('../../lib/reviewQueue')>(
    '../../lib/reviewQueue',
  );
  return { ...actual, fetchShareSummary: vi.fn(), fetchShareTranscript: vi.fn() };
});

function share(overrides: Partial<PendingShare> = {}): PendingShare {
  return {
    id: 1,
    exercise_id: 12,
    exercise_title: 'Loop bounds',
    topic_uid: null,
    topic_question: null,
    conv_id: 'pair-1',
    shared_at: '2026-08-14T09:00:00Z',
    has_summary: true,
    ...overrides,
  };
}

describe('ReviewQueueModal', () => {
  it('says a share is still being summarised rather than showing nothing', () => {
    // Without this the row simply omits "View summary" — silently, so the
    // student cannot tell a share with no summary from one they have not
    // expanded, and cannot tell that waiting would change anything.
    render(
      <ReviewQueueModal
        items={[share({ has_summary: false })]}
        onStartReview={() => {}}
        onClose={() => {}}
      />,
    );

    expect(screen.getByText(/still writing up this session/i)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'View summary' })).not.toBeInTheDocument();
  });

  it('offers the summary and no waiting notice once one exists', () => {
    render(
      <ReviewQueueModal
        items={[share({ has_summary: true })]}
        onStartReview={() => {}}
        onClose={() => {}}
      />,
    );

    expect(screen.getByRole('button', { name: 'View summary' })).toBeInTheDocument();
    expect(screen.queryByText(/still writing up this session/i)).not.toBeInTheDocument();
  });

  it('still lets the student start a review of an unsummarised share', () => {
    // The mentor reads the transcript and the exercise detail when there is no
    // summary, so a missing one is a note, not a gate.
    const onStartReview = vi.fn();
    render(
      <ReviewQueueModal
        items={[share({ has_summary: false })]}
        onStartReview={onStartReview}
        onClose={() => {}}
      />,
    );

    expect(screen.getByRole('button', { name: 'Start review' })).toBeEnabled();
  });
});

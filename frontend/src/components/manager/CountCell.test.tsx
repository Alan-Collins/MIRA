import { describe, expect, it, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { CountCell } from './CountCell';

const ROSTER = [
  { user_id: 'alice', username: 'alice', preferred_name: 'Alice', detail: 'mastered', evidence_link: 'mira://evidence?conv_id=c1&user_id=1&tab=transcript' },
  { user_id: 'bob', username: 'bob', preferred_name: null, detail: 'mastered', evidence_link: 'mira://evidence?conv_id=c2&user_id=2&tab=transcript' },
];

describe('CountCell', () => {
  it('opens the students behind the number', async () => {
    const onOpen = vi.fn();
    render(
      <table><tbody><tr>
        <CountCell value={2} roster={ROSTER} title="Mastered — Tuple mutability" onOpen={onOpen} />
      </tr></tbody></table>,
    );

    await userEvent.click(screen.getByRole('button', { name: /2/ }));
    expect(onOpen).toHaveBeenCalledWith('Mastered — Tuple mutability', ROSTER, 'student');
  });

  it('names what it will open, for a screen reader that cannot see the column', () => {
    render(
      <table><tbody><tr>
        <CountCell value={2} roster={ROSTER} title="Mastered — Tuple mutability" onOpen={vi.fn()} />
      </tr></tbody></table>,
    );
    expect(
      screen.getByRole('button', { name: '2 students — Mastered — Tuple mutability' }),
    ).toBeInTheDocument();
  });

  // Zero students is not a drill-down, and a button that opens an empty list is
  // worse than plain text: it invites a click that answers nothing.
  it('renders a plain number when the count is zero', () => {
    render(
      <table><tbody><tr>
        <CountCell value={0} roster={[]} title="Mastered" onOpen={vi.fn()} />
      </tr></tbody></table>,
    );
    expect(screen.queryByRole('button')).toBeNull();
    expect(screen.getByText('0')).toBeInTheDocument();
  });

  // A row whose backend predates the rosters, or a count with no session behind
  // it, must still render its number.
  it('renders a plain number when no roster was supplied', () => {
    render(
      <table><tbody><tr>
        <CountCell value={7} title="Mastered" onOpen={vi.fn()} />
      </tr></tbody></table>,
    );
    expect(screen.queryByRole('button')).toBeNull();
    expect(screen.getByText('7')).toBeInTheDocument();
  });

  // A regression roster holds two sessions per student, so the cell's label has
  // to come from the count rather than the length of what it opens.
  it('labels itself from the count when the roster is not one per student', () => {
    render(
      <table><tbody><tr>
        <CountCell
          value={2}
          roster={[ROSTER[0], ROSTER[0], ROSTER[1], ROSTER[1]]}
          title="Regressed — Loops"
          onOpen={vi.fn()}
          unit="session"
        />
      </tr></tbody></table>,
    );
    expect(screen.getByRole('button', { name: '2 students — Regressed — Loops' })).toBeInTheDocument();
  });

  it('says "1 student" rather than "1 students"', () => {
    render(
      <table><tbody><tr>
        <CountCell value={1} roster={[ROSTER[0]]} title="Mastered" onOpen={vi.fn()} />
      </tr></tbody></table>,
    );
    expect(screen.getByRole('button', { name: '1 student — Mastered' })).toBeInTheDocument();
  });
});

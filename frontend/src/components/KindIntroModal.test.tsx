import { describe, it, expect, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { KindIntroModal } from './KindIntroModal';
import { KIND_INTRO_TAB_LABELS } from '../help/kindIntros';

describe('KindIntroModal', () => {
  it('renders the kind title and one tab per topic', () => {
    render(<KindIntroModal kind="pair_coding" onClose={() => {}} />);

    expect(screen.getByRole('dialog')).toBeInTheDocument();
    for (const label of Object.values(KIND_INTRO_TAB_LABELS)) {
      expect(screen.getByRole('tab', { name: label })).toBeInTheDocument();
    }
  });

  it('opens on the Intro tab', () => {
    render(<KindIntroModal kind="pair_coding" onClose={() => {}} />);

    expect(screen.getByRole('tab', { name: KIND_INTRO_TAB_LABELS.intro })).toHaveAttribute(
      'aria-selected',
      'true',
    );
    expect(screen.getByRole('tabpanel')).toHaveAttribute(
      'aria-labelledby',
      screen.getByRole('tab', { name: KIND_INTRO_TAB_LABELS.intro }).id,
    );
  });

  it('switches panels when another tab is clicked', async () => {
    const user = userEvent.setup();
    render(<KindIntroModal kind="pair_coding" onClose={() => {}} />);

    await user.click(screen.getByRole('tab', { name: KIND_INTRO_TAB_LABELS.around }));

    expect(screen.getByRole('tab', { name: KIND_INTRO_TAB_LABELS.around })).toHaveAttribute(
      'aria-selected',
      'true',
    );
    expect(screen.getByRole('tab', { name: KIND_INTRO_TAB_LABELS.intro })).toHaveAttribute(
      'aria-selected',
      'false',
    );
  });

  it('moves between tabs with the arrow keys', async () => {
    const user = userEvent.setup();
    render(<KindIntroModal kind="pair_coding" onClose={() => {}} />);

    const first = screen.getByRole('tab', { name: KIND_INTRO_TAB_LABELS.intro });
    first.focus();
    await user.keyboard('{ArrowRight}');

    expect(screen.getByRole('tab', { name: KIND_INTRO_TAB_LABELS.why })).toHaveAttribute(
      'aria-selected',
      'true',
    );
  });

  it('wraps from the last tab back to the first', async () => {
    const user = userEvent.setup();
    render(<KindIntroModal kind="pair_coding" onClose={() => {}} />);

    screen.getByRole('tab', { name: KIND_INTRO_TAB_LABELS.intro }).focus();
    await user.keyboard('{ArrowLeft}');

    expect(screen.getByRole('tab', { name: KIND_INTRO_TAB_LABELS.around })).toHaveAttribute(
      'aria-selected',
      'true',
    );
  });

  it('closes on Escape', async () => {
    const onClose = vi.fn();
    const user = userEvent.setup();
    render(<KindIntroModal kind="pair_coding" onClose={onClose} />);

    await user.keyboard('{Escape}');

    expect(onClose).toHaveBeenCalled();
  });

  it('closes via the Close button', async () => {
    const onClose = vi.fn();
    const user = userEvent.setup();
    render(<KindIntroModal kind="pair_coding" onClose={onClose} />);

    await user.click(screen.getByRole('button', { name: 'Close' }));

    expect(onClose).toHaveBeenCalled();
  });

  it('deep-links to the full help page for the kind', async () => {
    const onClose = vi.fn();
    const events: CustomEvent[] = [];
    const listener = (e: Event) => events.push(e as CustomEvent);
    window.addEventListener('mira:navigate', listener);
    const user = userEvent.setup();
    render(<KindIntroModal kind="broken_code" onClose={onClose} />);

    await user.click(screen.getByRole('button', { name: 'Open full help' }));
    window.removeEventListener('mira:navigate', listener);

    expect(events[0].detail).toMatchObject({ route: 'help', state: { section: 'broken-code' } });
    expect(onClose).toHaveBeenCalled();
  });

  it('renders every kind without crashing', () => {
    for (const kind of ['ta_office_hours', 'pair_coding', 'broken_code', 'predict_run', 'ai_assisted_dev'] as const) {
      const { unmount } = render(<KindIntroModal kind={kind} onClose={() => {}} />);
      expect(screen.getByRole('dialog')).toBeInTheDocument();
      unmount();
    }
  });
});

import { describe, it, expect, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { ChangelogBadge } from './ChangelogBadge';

const BADGE = {
  unread_count: 1,
  latest_at: '2026-08-21T14:00:00Z',
  sessions_reset: false,
};

describe('ChangelogBadge', () => {
  it('carries its meaning in text, not colour or an icon alone', () => {
    render(
      <ChangelogBadge badge={BADGE} timeZone="UTC" label="Recursion" onClick={vi.fn()} />,
    );
    expect(screen.getByRole('button')).toHaveTextContent('Updated');
  });

  it('says "Session reset" when the newest entry ended sessions', () => {
    render(
      <ChangelogBadge
        badge={{ ...BADGE, sessions_reset: true }}
        timeZone="UTC"
        label="Recursion"
        onClick={vi.fn()}
      />,
    );
    expect(screen.getByRole('button')).toHaveTextContent('Session reset');
  });

  it('counts topics rather than claiming the whole exercise changed', () => {
    render(
      <ChangelogBadge
        badge={BADGE}
        timeZone="UTC"
        label="Office Hours"
        topicCount={2}
        onClick={vi.fn()}
      />,
    );
    expect(screen.getByRole('button')).toHaveTextContent('2 topics updated');
  });

  it('says "1 topic updated" in the singular', () => {
    render(
      <ChangelogBadge
        badge={BADGE}
        timeZone="UTC"
        label="Office Hours"
        topicCount={1}
        onClick={vi.fn()}
      />,
    );
    expect(screen.getByRole('button')).toHaveTextContent('1 topic updated');
  });

  it('prefers the reset wording over the topic count', () => {
    render(
      <ChangelogBadge
        badge={{ ...BADGE, sessions_reset: true }}
        timeZone="UTC"
        label="Office Hours"
        topicCount={2}
        onClick={vi.fn()}
      />,
    );
    expect(screen.getByRole('button')).toHaveTextContent('Session reset');
  });

  it('gives a screen reader a full phrase, not the bare visible word', () => {
    render(
      <ChangelogBadge badge={BADGE} timeZone="UTC" label="Recursion" onClick={vi.fn()} />,
    );
    const name = screen.getByRole('button').getAttribute('aria-label') ?? '';
    expect(name).toContain('Recursion');
    expect(name).toContain('updated by your manager');
    expect(name).toContain('Opens what changed');
  });

  it('dates the newest change in the course timezone', () => {
    render(
      <ChangelogBadge
        badge={BADGE}
        timeZone="Australia/Sydney"
        label="Recursion"
        onClick={vi.fn()}
      />,
    );
    // 14:00 UTC on 21 Aug is the 22nd in Sydney.
    expect(screen.getByRole('button').getAttribute('aria-label')).toContain('Aug 22');
  });

  it('names the unread count when more than one change is waiting', () => {
    render(
      <ChangelogBadge
        badge={{ ...BADGE, unread_count: 3 }}
        timeZone="UTC"
        label="Recursion"
        onClick={vi.fn()}
      />,
    );
    expect(screen.getByRole('button').getAttribute('aria-label')).toContain(
      '3 changes you have not read',
    );
  });

  it('is a button, so it is reachable by keyboard', async () => {
    const onClick = vi.fn();
    render(
      <ChangelogBadge badge={BADGE} timeZone="UTC" label="Recursion" onClick={onClick} />,
    );
    await userEvent.tab();
    await userEvent.keyboard('{Enter}');
    expect(onClick).toHaveBeenCalled();
  });

  it('does not open the card it sits on', async () => {
    const onCard = vi.fn();
    const onClick = vi.fn();
    render(
      <div onClick={onCard}>
        <ChangelogBadge badge={BADGE} timeZone="UTC" label="Recursion" onClick={onClick} />
      </div>,
    );
    await userEvent.click(screen.getByRole('button'));
    expect(onClick).toHaveBeenCalled();
    expect(onCard).not.toHaveBeenCalled();
  });
});

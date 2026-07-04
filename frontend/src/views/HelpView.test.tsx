import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, screen, fireEvent } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

const { mockNavigate } = vi.hoisted(() => ({ mockNavigate: vi.fn() }));
vi.mock('../lib/navigate', () => ({ navigate: mockNavigate }));

import { HelpView } from './HelpView';

function installMatchMedia(matches: boolean) {
  window.matchMedia = vi.fn().mockReturnValue({
    matches,
    media: '(max-width: 700px)',
    addEventListener: () => {},
    removeEventListener: () => {},
  }) as unknown as typeof window.matchMedia;
}

describe('HelpView', () => {
  const originalMatchMedia = window.matchMedia;
  beforeEach(() => {
    mockNavigate.mockReset();
  });
  afterEach(() => {
    window.matchMedia = originalMatchMedia;
  });

  it('renders the nav groups', () => {
    render(<HelpView />);
    expect(screen.getByText('Getting Started')).toBeInTheDocument();
    expect(screen.getByText('Using Exercises')).toBeInTheDocument();
    expect(screen.getByText('The Learning Tools')).toBeInTheDocument();
    expect(screen.getByText('Reference')).toBeInTheDocument();
  });

  it('defaults to the first topic when no section is given', () => {
    render(<HelpView />);
    expect(screen.getByRole('heading', { name: /welcome to mira/i })).toBeInTheDocument();
  });

  it('deep-links to the topic named by the section prop', () => {
    render(<HelpView section="broken-code" />);
    expect(screen.getByRole('heading', { name: /^broken code$/i })).toBeInTheDocument();
  });

  it('falls back to the first topic for an unknown section', () => {
    render(<HelpView section="not-a-real-topic" />);
    expect(screen.getByRole('heading', { name: /welcome to mira/i })).toBeInTheDocument();
  });

  it('routes to a topic through navigate when a nav item is clicked', async () => {
    render(<HelpView />);
    await userEvent.click(screen.getByRole('button', { name: 'Pair Coding' }));
    expect(mockNavigate).toHaveBeenCalledWith('help', { section: 'pair-coding' });
  });

  it('navigates home from the back button', async () => {
    render(<HelpView />);
    await userEvent.click(screen.getByRole('button', { name: /back/i }));
    expect(mockNavigate).toHaveBeenCalledWith('user-home');
  });

  it('resets the content scroll to the top when the topic changes', () => {
    const { rerender, container } = render(<HelpView section="welcome" />);
    const main = container.querySelector('.help-main') as HTMLElement;
    let scrollTop = 0;
    Object.defineProperty(main, 'scrollTop', {
      get: () => scrollTop,
      set: (v: number) => { scrollTop = v; },
      configurable: true,
    });
    scrollTop = 250;
    rerender(<HelpView section="faq" />);
    expect(scrollTop).toBe(0);
  });

  it('treats an in-content cross-topic link as a topic switch, not a bare anchor', () => {
    // learning-tools-overview links to [What the AI can do](#what-the-ai-can-do),
    // whose target is a real topic id.
    render(<HelpView section="learning-tools-overview" />);
    const link = document.querySelector(
      '.help-content a[href="#what-the-ai-can-do"]',
    ) as HTMLElement;
    expect(link).not.toBeNull();
    fireEvent.click(link);
    expect(mockNavigate).toHaveBeenCalledWith('help', { section: 'what-the-ai-can-do' });
  });

  it('shows the phone section toggle and collapses the sidebar on phones', () => {
    installMatchMedia(true);
    render(<HelpView section="welcome" />);
    expect(document.querySelector('.help-phone-bar')).not.toBeNull();
    expect(document.querySelector('.help-sidebar')).toBeNull();
    expect(document.querySelector('.help-main')).not.toBeNull();
  });

  it('keeps the desktop sidebar and omits the phone toggle on wide viewports', () => {
    installMatchMedia(false);
    render(<HelpView section="welcome" />);
    expect(document.querySelector('.help-phone-bar')).toBeNull();
    expect(document.querySelector('.help-sidebar')).not.toBeNull();
  });
});

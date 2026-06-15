import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

const { mockNavigate } = vi.hoisted(() => ({ mockNavigate: vi.fn() }));
vi.mock('../lib/navigate', () => ({ navigate: mockNavigate }));

import { HelpView } from './HelpView';

describe('HelpView', () => {
  beforeEach(() => {
    mockNavigate.mockReset();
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

  it('switches content when a nav item is clicked', async () => {
    render(<HelpView />);
    await userEvent.click(screen.getByRole('button', { name: 'Pair Coding' }));
    expect(screen.getByRole('heading', { name: /^pair coding$/i })).toBeInTheDocument();
  });

  it('navigates home from the back button', async () => {
    render(<HelpView />);
    await userEvent.click(screen.getByRole('button', { name: /back/i }));
    expect(mockNavigate).toHaveBeenCalledWith('user-home');
  });
});

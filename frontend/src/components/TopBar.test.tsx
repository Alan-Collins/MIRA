import { describe, it, expect, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { TopBar } from './TopBar';

const mockStatus = 'connected' as const;

describe('TopBar — Leave Session button', () => {
  it('renders "Leave Session" (not "Leave Exercise") when onLeave is provided', () => {
    render(
      <TopBar logoLabel="MIRA" status={mockStatus} onLeave={vi.fn()}>
        <span>child</span>
      </TopBar>
    );
    expect(screen.getByRole('button', { name: /leave session/i })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /leave exercise/i })).not.toBeInTheDocument();
  });

  it('calls onLeave directly when onEnd is not provided', async () => {
    const onLeave = vi.fn();
    render(<TopBar logoLabel="MIRA" status={mockStatus} onLeave={onLeave} />);
    await userEvent.click(screen.getByRole('button', { name: /leave session/i }));
    expect(onLeave).toHaveBeenCalledOnce();
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  });

  it('shows modal when onEnd is provided and Leave Session is clicked', async () => {
    const onLeave = vi.fn();
    const onEnd = vi.fn();
    render(
      <TopBar logoLabel="MIRA" status={mockStatus} onLeave={onLeave} onEnd={onEnd} />
    );
    await userEvent.click(screen.getByRole('button', { name: /leave session/i }));
    expect(screen.getByRole('dialog')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /still in progress/i })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /i'm finished/i })).toBeInTheDocument();
    expect(onLeave).not.toHaveBeenCalled();
    expect(onEnd).not.toHaveBeenCalled();
  });

  it('"Still in progress" button calls onLeave and closes modal', async () => {
    const onLeave = vi.fn();
    const onEnd = vi.fn();
    render(
      <TopBar logoLabel="MIRA" status={mockStatus} onLeave={onLeave} onEnd={onEnd} />
    );
    await userEvent.click(screen.getByRole('button', { name: /leave session/i }));
    await userEvent.click(screen.getByRole('button', { name: /still in progress/i }));
    expect(onLeave).toHaveBeenCalledOnce();
    expect(onEnd).not.toHaveBeenCalled();
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  });

  it('"I\'m finished" button calls onEnd and closes modal', async () => {
    const onLeave = vi.fn();
    const onEnd = vi.fn();
    render(
      <TopBar logoLabel="MIRA" status={mockStatus} onLeave={onLeave} onEnd={onEnd} />
    );
    await userEvent.click(screen.getByRole('button', { name: /leave session/i }));
    await userEvent.click(screen.getByRole('button', { name: /i'm finished/i }));
    expect(onEnd).toHaveBeenCalledOnce();
    expect(onLeave).not.toHaveBeenCalled();
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  });

  it('shows a "Continue Exercise" button in the modal', async () => {
    render(
      <TopBar logoLabel="MIRA" status={mockStatus} onLeave={vi.fn()} onEnd={vi.fn()} />
    );
    await userEvent.click(screen.getByRole('button', { name: /leave session/i }));
    expect(screen.getByRole('button', { name: /continue exercise/i })).toBeInTheDocument();
  });

  it('"Continue Exercise" dismisses the modal without leaving or ending', async () => {
    const onLeave = vi.fn();
    const onEnd = vi.fn();
    render(
      <TopBar logoLabel="MIRA" status={mockStatus} onLeave={onLeave} onEnd={onEnd} />
    );
    await userEvent.click(screen.getByRole('button', { name: /leave session/i }));
    await userEvent.click(screen.getByRole('button', { name: /continue exercise/i }));
    expect(onLeave).not.toHaveBeenCalled();
    expect(onEnd).not.toHaveBeenCalled();
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  });
});

describe('TopBar — Return to exercise configuration button', () => {
  it('is absent when onReturnToConfig is not provided', () => {
    render(<TopBar logoLabel="MIRA" status={mockStatus} onLeave={vi.fn()} />);
    expect(
      screen.queryByRole('button', { name: /return to exercise configuration/i }),
    ).not.toBeInTheDocument();
  });

  it('renders and calls onReturnToConfig when provided', async () => {
    const onReturnToConfig = vi.fn();
    render(
      <TopBar logoLabel="MIRA" status={mockStatus} onLeave={vi.fn()} onReturnToConfig={onReturnToConfig} />
    );
    await userEvent.click(
      screen.getByRole('button', { name: /return to exercise configuration/i }),
    );
    expect(onReturnToConfig).toHaveBeenCalledOnce();
  });
});

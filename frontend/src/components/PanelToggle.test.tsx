import { describe, it, expect, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { PanelToggle } from './PanelToggle';

const OPTIONS = [
  { key: 'code', label: 'Code' },
  { key: 'chat', label: 'Chat' },
];

describe('PanelToggle', () => {
  it('renders all options', () => {
    render(<PanelToggle options={OPTIONS} value="code" onChange={() => {}} />);
    expect(screen.getByRole('button', { name: 'Code' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Chat' })).toBeInTheDocument();
  });

  it('marks the active option as selected', () => {
    render(<PanelToggle options={OPTIONS} value="chat" onChange={() => {}} />);
    expect(screen.getByRole('button', { name: 'Chat' })).toHaveAttribute('aria-pressed', 'true');
    expect(screen.getByRole('button', { name: 'Code' })).toHaveAttribute('aria-pressed', 'false');
  });

  it('calls onChange with the option key when a different option is tapped', async () => {
    const onChange = vi.fn();
    render(<PanelToggle options={OPTIONS} value="code" onChange={onChange} />);
    await userEvent.click(screen.getByRole('button', { name: 'Chat' }));
    expect(onChange).toHaveBeenCalledWith('chat');
  });

  it('does not call onChange when the already-active option is tapped', async () => {
    const onChange = vi.fn();
    render(<PanelToggle options={OPTIONS} value="code" onChange={onChange} />);
    await userEvent.click(screen.getByRole('button', { name: 'Code' }));
    expect(onChange).not.toHaveBeenCalled();
  });
});

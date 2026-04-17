import { describe, it, expect } from 'vitest';
import { render, screen } from '@testing-library/react';
import { WsStatus } from './WsStatus';

describe('WsStatus', () => {
  it('renders "connected" label when status is "connected"', () => {
    render(<WsStatus status="connected" />);
    expect(screen.getByText('connected')).toBeInTheDocument();
  });

  it('renders "connecting" label when status is "connecting"', () => {
    render(<WsStatus status="connecting" />);
    expect(screen.getByText('connecting')).toBeInTheDocument();
  });

  it('renders "disconnected" label when status is "disconnected"', () => {
    render(<WsStatus status="disconnected" />);
    expect(screen.getByText('disconnected')).toBeInTheDocument();
  });

  it('applies "connected" class to the dot element', () => {
    const { container } = render(<WsStatus status="connected" />);
    expect(container.querySelector('.ws-dot.connected')).toBeInTheDocument();
  });

  it('applies "connecting" class to the dot element', () => {
    const { container } = render(<WsStatus status="connecting" />);
    expect(container.querySelector('.ws-dot.connecting')).toBeInTheDocument();
  });

  it('applies "disconnected" class to the dot element', () => {
    const { container } = render(<WsStatus status="disconnected" />);
    expect(container.querySelector('.ws-dot.disconnected')).toBeInTheDocument();
  });
});

import { describe, it, expect } from 'vitest';
import { render, screen } from '@testing-library/react';
import { TerminalLine } from './TerminalLine';

describe('TerminalLine', () => {
  it('renders "$ " prompt for stdin stream', () => {
    const { container } = render(<TerminalLine line={{ stream: 'stdin', text: 'ls' }} />);
    expect(container.querySelector('.term-prompt')?.textContent).toBe('$ ');
  });

  it('renders "  " (two-space) prompt for stdout stream', () => {
    const { container } = render(<TerminalLine line={{ stream: 'stdout', text: 'output' }} />);
    expect(container.querySelector('.term-prompt')?.textContent).toBe('  ');
  });

  it('renders NO prompt element for stderr stream', () => {
    const { container } = render(<TerminalLine line={{ stream: 'stderr', text: 'error' }} />);
    expect(container.querySelector('.term-prompt')).toBeNull();
  });

  it('renders NO prompt element for info stream', () => {
    const { container } = render(<TerminalLine line={{ stream: 'info', text: 'info msg' }} />);
    expect(container.querySelector('.term-prompt')).toBeNull();
  });

  it('renders the line text for stdin', () => {
    render(<TerminalLine line={{ stream: 'stdin', text: 'my command' }} />);
    expect(screen.getByText('my command')).toBeInTheDocument();
  });

  it('renders the line text for stdout', () => {
    render(<TerminalLine line={{ stream: 'stdout', text: 'hello world' }} />);
    expect(screen.getByText('hello world')).toBeInTheDocument();
  });

  it('renders the line text for stderr', () => {
    render(<TerminalLine line={{ stream: 'stderr', text: 'an error' }} />);
    expect(screen.getByText('an error')).toBeInTheDocument();
  });

  it('renders the line text for info', () => {
    render(<TerminalLine line={{ stream: 'info', text: 'info text' }} />);
    expect(screen.getByText('info text')).toBeInTheDocument();
  });

  it('applies "stdin" class for stdin stream', () => {
    const { container } = render(<TerminalLine line={{ stream: 'stdin', text: 'x' }} />);
    expect(container.querySelector('.term-line.stdin')).toBeInTheDocument();
  });

  it('applies "stdout" class for stdout stream', () => {
    const { container } = render(<TerminalLine line={{ stream: 'stdout', text: 'x' }} />);
    expect(container.querySelector('.term-line.stdout')).toBeInTheDocument();
  });

  it('applies "stderr" class for stderr stream', () => {
    const { container } = render(<TerminalLine line={{ stream: 'stderr', text: 'x' }} />);
    expect(container.querySelector('.term-line.stderr')).toBeInTheDocument();
  });

  it('applies "info" class for info stream', () => {
    const { container } = render(<TerminalLine line={{ stream: 'info', text: 'x' }} />);
    expect(container.querySelector('.term-line.info')).toBeInTheDocument();
  });
});

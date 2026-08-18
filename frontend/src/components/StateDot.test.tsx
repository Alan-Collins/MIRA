import { describe, it, expect } from 'vitest';
import { render } from '@testing-library/react';
import { StateDot, DOT_PX } from './StateDot';

describe('StateDot', () => {
  it('draws at a diameter that reads at a glance', () => {
    // The dots were 14px and too small to judge at arm's length; 21px is the
    // same geometry half again as large. Every indicator in the app takes its
    // size from here, so this is the one place the number lives.
    expect(DOT_PX).toBe(21);
    const { container } = render(<StateDot variant="self" fill="full" label="x" />);
    const svg = container.querySelector('svg')!;
    expect(svg.getAttribute('width')).toBe('21');
    expect(svg.getAttribute('height')).toBe('21');
    // Geometry is authored in a 16-unit box and scaled, so a size change never
    // means re-authoring the paths.
    expect(svg.getAttribute('viewBox')).toBe('0 0 16 16');
  });

  it('draws the target ring only when asked for it', () => {
    const { container, rerender } = render(<StateDot variant="criteria" fill="full" label="x" />);
    expect(container.querySelector('.progress-dot__target')).not.toBeInTheDocument();
    rerender(<StateDot variant="criteria" fill="full" label="x" target />);
    expect(container.querySelector('.progress-dot__target')).toBeInTheDocument();
  });

  it('renders each fill with its own geometry', () => {
    const { container, rerender } = render(<StateDot variant="self" fill="none" label="x" />);
    expect(container.querySelector('.progress-dot__na')).toBeInTheDocument();
    expect(container.querySelector('.progress-dot__ring')).not.toBeInTheDocument();

    rerender(<StateDot variant="self" fill="empty" label="x" />);
    expect(container.querySelector('.progress-dot__ring')).toBeInTheDocument();
    expect(container.querySelector('.progress-dot__fill')).not.toBeInTheDocument();

    for (const fill of ['half', 'full', 'attention'] as const) {
      rerender(<StateDot variant="self" fill={fill} label="x" />);
      expect(container.querySelector('.progress-dot__ring')).toBeInTheDocument();
      expect(container.querySelector('.progress-dot__fill')).toBeInTheDocument();
    }
  });
});

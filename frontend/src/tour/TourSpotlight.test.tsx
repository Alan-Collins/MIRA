import { describe, it, expect, afterEach } from 'vitest';
import { render } from '@testing-library/react';
import { TourSpotlight } from './TourSpotlight';

/** Give the target a concrete viewport rect (jsdom reports all zeros). */
function stubRect(el: Element, rect: { top: number; left: number; width: number; height: number }) {
  el.getBoundingClientRect = () =>
    ({
      ...rect,
      right: rect.left + rect.width,
      bottom: rect.top + rect.height,
      x: rect.left,
      y: rect.top,
      toJSON: () => ({}),
    }) as DOMRect;
}

const originalHeight = window.innerHeight;
afterEach(() => {
  Object.defineProperty(window, 'innerHeight', { value: originalHeight, configurable: true });
});

describe('TourSpotlight — callout placement', () => {
  it('places the callout below a target with room beneath it', () => {
    Object.defineProperty(window, 'innerHeight', { value: 800, configurable: true });
    const target = document.createElement('button');
    target.setAttribute('data-tour-id', 'thing');
    document.body.appendChild(target);
    stubRect(target, { top: 100, left: 200, width: 120, height: 40 });

    const { container } = render(<TourSpotlight highlight="thing" />);
    const callout = container.querySelector('.tour-callout') as HTMLElement;
    expect(parseFloat(callout.style.top)).toBeGreaterThan(140);
    target.remove();
  });

  // A chip pinned to the bottom of the window (the tour's own Proceed control)
  // leaves no room underneath: the callout must flip above it rather than
  // render off the bottom edge where nobody can read it.
  it('flips the callout above a target pinned to the bottom of the viewport', () => {
    Object.defineProperty(window, 'innerHeight', { value: 800, configurable: true });
    const target = document.createElement('button');
    target.setAttribute('data-tour-id', 'thing');
    document.body.appendChild(target);
    stubRect(target, { top: 760, left: 600, width: 120, height: 34 });

    const { container } = render(<TourSpotlight highlight="thing" />);
    const callout = container.querySelector('.tour-callout') as HTMLElement;
    expect(parseFloat(callout.style.top)).toBeLessThan(760);
    target.remove();
  });
});

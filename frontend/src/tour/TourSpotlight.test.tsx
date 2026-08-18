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

    const { container } = render(<TourSpotlight highlight="thing" label="Click here to continue" />);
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

    const { container } = render(<TourSpotlight highlight="thing" label="Click here to continue" />);
    const callout = container.querySelector('.tour-callout') as HTMLElement;
    expect(parseFloat(callout.style.top)).toBeLessThan(760);
    target.remove();
  });
});

describe('TourSpotlight — callout presence', () => {
  // A step whose click does not advance the tour (the modal's Next does) passes
  // no label: the ring alone marks the element, with no instruction to click it.
  it('renders no callout when given no label', () => {
    const target = document.createElement('button');
    target.setAttribute('data-tour-id', 'thing');
    document.body.appendChild(target);
    stubRect(target, { top: 100, left: 200, width: 120, height: 40 });

    const { container } = render(<TourSpotlight highlight="thing" />);
    expect(container.querySelector('.tour-ring')).not.toBeNull();
    expect(container.querySelector('.tour-callout')).toBeNull();
    target.remove();
  });
});

describe('TourSpotlight — callout points at the ring', () => {
  // The chip is inert (pointer-events: none), so "here" must be readable as the
  // ringed element rather than as the chip itself: the arrow says which way.
  it('points up when the callout sits below the target', () => {
    Object.defineProperty(window, 'innerHeight', { value: 800, configurable: true });
    const target = document.createElement('button');
    target.setAttribute('data-tour-id', 'thing');
    document.body.appendChild(target);
    stubRect(target, { top: 100, left: 200, width: 120, height: 40 });

    const { container } = render(<TourSpotlight highlight="thing" label="Click here to continue" />);
    expect(container.querySelector('.tour-callout')!.textContent).toBe('↑ Click here to continue');
    target.remove();
  });

  it('points down when the callout has flipped above the target', () => {
    Object.defineProperty(window, 'innerHeight', { value: 800, configurable: true });
    const target = document.createElement('button');
    target.setAttribute('data-tour-id', 'thing');
    document.body.appendChild(target);
    stubRect(target, { top: 760, left: 600, width: 120, height: 34 });

    const { container } = render(<TourSpotlight highlight="thing" label="Click here to continue" />);
    expect(container.querySelector('.tour-callout')!.textContent).toBe('↓ Click here to continue');
    target.remove();
  });
});

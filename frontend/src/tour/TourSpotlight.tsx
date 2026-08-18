import { useEffect, useLayoutEffect, useRef, useState } from 'react';

interface Rect {
  top: number;
  left: number;
  width: number;
  height: number;
}

interface TourSpotlightProps {
  /** `data-tour-id` of the element to cut a hole around. Omitted = full blocker. */
  highlight?: string;
  /**
   * Small text shown next to the highlighted element. Omitted on steps where
   * clicking the target does nothing — the ring alone marks it, and a modal's
   * CTA is what advances — so the tour never prompts a click it will ignore.
   */
  label?: string;
}

const PAD = 6; // breathing room around the target for the ring/cutout
const EDGE = 8; // min gap the ring/callout keep from the viewport edge

function measure(el: Element): Rect {
  const r = el.getBoundingClientRect();
  return { top: r.top, left: r.left, width: r.width, height: r.height };
}

function findTarget(highlight: string | undefined): Element | null {
  if (!highlight) return null;
  return document.querySelector(`[data-tour-id="${highlight}"]`);
}

/**
 * The spotlight overlay: four fixed blocker bands leaving a clickable hole over
 * the highlighted target, plus a non-interactive glow ring and a callout. Steps
 * with no `highlight` render one full-viewport blocker (the modal sits above it).
 *
 * Enforcement is belt-and-braces: the blocker bands physically cover everything
 * but the hole, and a capture-phase click/keydown guard blocks activation of any
 * element outside the target or the tour's own UI — so navigation stays linear
 * even where layout-based hit-testing can't be relied on.
 */
export function TourSpotlight({ highlight, label }: TourSpotlightProps) {
  const [target, setTarget] = useState<Element | null>(() => findTarget(highlight));
  const [rect, setRect] = useState<Rect | null>(null);
  const calloutRef = useRef<HTMLDivElement>(null);
  const [calloutWidth, setCalloutWidth] = useState(0);
  const [calloutHeight, setCalloutHeight] = useState(0);

  // Poll for the target: canned fetches resolve a microtask late, so the element
  // the step highlights may mount after this component does.
  useEffect(() => {
    if (!highlight) {
      setTarget(null);
      setRect(null);
      return;
    }
    const found = findTarget(highlight);
    if (found) {
      setTarget(found);
      return;
    }
    const poll = window.setInterval(() => {
      const el = findTarget(highlight);
      if (el) {
        setTarget(el);
        window.clearInterval(poll);
      }
    }, 200);
    return () => window.clearInterval(poll);
  }, [highlight]);

  // Measure and keep the cutout aligned to the (possibly moving) target.
  useEffect(() => {
    if (!target) {
      setRect(null);
      return;
    }
    const update = () => setRect(measure(target));
    // Bring an off-screen target (e.g. an objective card below the fold) into
    // view before measuring; no-op when it is already visible.
    if (typeof (target as HTMLElement).scrollIntoView === 'function') {
      (target as HTMLElement).scrollIntoView({ block: 'nearest', inline: 'nearest' });
    }
    update();
    window.addEventListener('resize', update);
    window.addEventListener('scroll', update, true); // capture: catch nested scrollers
    // A CSS transform (e.g. the phone nav drawer sliding in for a `nav-*` step)
    // moves the target without firing scroll/resize or tripping ResizeObserver,
    // so re-measure once any transition settles to snap the ring onto it.
    document.addEventListener('transitionend', update, true);
    // ResizeObserver is absent in some test environments; degrade to resize/scroll.
    const ro = typeof ResizeObserver !== 'undefined' ? new ResizeObserver(update) : null;
    ro?.observe(target);
    return () => {
      window.removeEventListener('resize', update);
      window.removeEventListener('scroll', update, true);
      document.removeEventListener('transitionend', update, true);
      ro?.disconnect();
    };
  }, [target]);

  // Measure the rendered callout so it can be centred/clamped without wrapping,
  // and so it knows whether it fits below the target.
  useLayoutEffect(() => {
    if (calloutRef.current) {
      setCalloutWidth(calloutRef.current.offsetWidth);
      setCalloutHeight(calloutRef.current.offsetHeight);
    }
  }, [label, rect]);

  // Linearity guard: only the highlighted target (or the tour's own UI) may be
  // clicked or keyboard-activated while a step is showing.
  useEffect(() => {
    function isAllowed(node: EventTarget | null): boolean {
      if (!(node instanceof Element)) return false;
      if (node.closest('[data-tour-ui]')) return true;
      return target != null && (node === target || target.contains(node));
    }
    function onClick(e: MouseEvent) {
      if (!isAllowed(e.target)) {
        e.preventDefault();
        e.stopPropagation();
      }
    }
    function onKeyDown(e: KeyboardEvent) {
      if ((e.key === 'Enter' || e.key === ' ') && !isAllowed(e.target)) {
        e.preventDefault();
        e.stopPropagation();
      }
    }
    document.addEventListener('click', onClick, true);
    document.addEventListener('keydown', onKeyDown, true);
    return () => {
      document.removeEventListener('click', onClick, true);
      document.removeEventListener('keydown', onKeyDown, true);
    };
  }, [target]);

  // No highlight (or target not yet found): one full-viewport blocker.
  if (!highlight || !rect) {
    return <div className="tour-blocker tour-blocker--full" data-tour-ui="" aria-hidden="true" />;
  }

  const holeTop = rect.top - PAD;
  const holeLeft = rect.left - PAD;
  const holeRight = rect.left + rect.width + PAD;
  const holeBottom = rect.top + rect.height + PAD;

  // The cutout bands trace the true target, but the glowing ring and the callout
  // are pinned inside the viewport so they never bleed off the edge — a
  // near-edge target (e.g. a sidebar nav button) would otherwise push both past
  // the left border.
  const viewW = typeof window !== 'undefined' ? window.innerWidth : holeRight;
  const ringLeft = Math.max(holeLeft, EDGE);
  const ringRight = Math.min(holeRight, viewW - EDGE);
  const ringWidth = Math.max(0, ringRight - ringLeft);

  // Centre the callout under the target, then clamp it inside the viewport so a
  // near-edge target (e.g. the top-right "Leave Session" button) can't push the
  // (nowrap) label off-screen. Width is measured post-render; until then it centres
  // on the target and snaps into place on the next frame.
  const targetCenter = ringLeft + ringWidth / 2;
  const calloutLeft = Math.max(
    EDGE,
    Math.min(targetCenter - calloutWidth / 2, viewW - calloutWidth - EDGE),
  );

  // Below the target by default, flipped above when there is no room down there
  // — a target pinned to the bottom of the window (the tour's own Proceed chip)
  // would otherwise push the callout off the edge, unread.
  const viewH = typeof window !== 'undefined' ? window.innerHeight : holeBottom + calloutHeight;
  const belowTop = holeBottom + 8;
  const fitsBelow = belowTop + calloutHeight + EDGE <= viewH;
  const calloutTop = fitsBelow ? belowTop : holeTop - calloutHeight - 8;

  return (
    <div className="tour-spotlight" data-tour-ui="" aria-hidden="true">
      {/* Four bands around the cutout; each swallows clicks that land on it. */}
      <div
        className="tour-blocker"
        style={{ top: 0, left: 0, right: 0, height: Math.max(0, holeTop) }}
      />
      <div
        className="tour-blocker"
        style={{ top: holeBottom, left: 0, right: 0, bottom: 0 }}
      />
      <div
        className="tour-blocker"
        style={{ top: holeTop, left: 0, width: Math.max(0, holeLeft), height: holeBottom - holeTop }}
      />
      <div
        className="tour-blocker"
        style={{ top: holeTop, left: holeRight, right: 0, height: holeBottom - holeTop }}
      />
      {/* Non-interactive glow ring over the target. */}
      <div
        className="tour-ring"
        style={{
          top: holeTop,
          left: ringLeft,
          width: ringWidth,
          height: holeBottom - holeTop,
        }}
      />
      {label && (
        <div
          ref={calloutRef}
          className="tour-callout"
          style={{ top: calloutTop, left: calloutLeft, maxWidth: `calc(100vw - ${2 * EDGE}px)` }}
        >
          {/* The chip is inert (pointer-events: none in tour.css), so the arrow is
              what makes "click here" true: it resolves "here" to the ringed
              element, whichever side of it the chip ended up on. */}
          {fitsBelow ? '↑' : '↓'} {label}
        </div>
      )}
    </div>
  );
}

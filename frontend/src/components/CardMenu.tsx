import { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';

export type CardMenuItem = {
  label: string;
  onClick?: () => void;
  children?: CardMenuItem[];
};

type Props = {
  items: CardMenuItem[];
  ariaLabel?: string;
};

const GAP = 4;
const EDGE = 8;

/**
 * Three-dot menu button with a flyout list of items.
 *
 * The flyout is rendered in a portal on `document.body` and positioned with
 * `position: fixed` against the trigger, so a scrolling or `overflow: hidden`
 * ancestor (a day section in the exercise history, say) cannot clip it. It
 * flips above the trigger when there isn't room below.
 *
 * Click events on the trigger and inside the flyout stop propagation, so the
 * card hosting the menu doesn't fire its own onClick when the menu is used.
 */
export function CardMenu({ items, ariaLabel = 'Open menu' }: Props) {
  const [open, setOpen] = useState(false);
  const [submenu, setSubmenu] = useState<CardMenuItem[] | null>(null);
  const [pos, setPos] = useState<{ top: number; left: number }>({ top: 0, left: 0 });
  const rootRef = useRef<HTMLDivElement>(null);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const flyoutRef = useRef<HTMLUListElement>(null);

  useEffect(() => {
    if (!open) return;
    const handle = (e: MouseEvent) => {
      const target = e.target as Node;
      if (rootRef.current?.contains(target) || flyoutRef.current?.contains(target)) return;
      setOpen(false);
      setSubmenu(null);
    };
    document.addEventListener('mousedown', handle);
    return () => document.removeEventListener('mousedown', handle);
  }, [open]);

  useLayoutEffect(() => {
    if (!open) return;
    const place = () => {
      const trigger = triggerRef.current;
      const flyout = flyoutRef.current;
      if (!trigger || !flyout) return;
      const t = trigger.getBoundingClientRect();
      const f = flyout.getBoundingClientRect();
      const height = f.height || flyout.offsetHeight;
      const width = f.width || flyout.offsetWidth;

      let top = t.bottom + GAP;
      if (top + height > window.innerHeight - EDGE && t.top - GAP - height >= EDGE) {
        top = t.top - GAP - height;
      }
      top = Math.max(EDGE, Math.min(top, Math.max(EDGE, window.innerHeight - EDGE - height)));

      let left = t.right - width;
      left = Math.min(left, window.innerWidth - EDGE - width);
      left = Math.max(EDGE, left);

      setPos({ top, left });
    };
    place();
    window.addEventListener('scroll', place, true);
    window.addEventListener('resize', place);
    return () => {
      window.removeEventListener('scroll', place, true);
      window.removeEventListener('resize', place);
    };
  }, [open, submenu]);

  if (items.length === 0) return null;

  return (
    <div className="card-menu" ref={rootRef} onClick={(e) => e.stopPropagation()}>
      <button
        type="button"
        ref={triggerRef}
        className="card-menu__trigger"
        aria-label={ariaLabel}
        aria-haspopup="menu"
        aria-expanded={open}
        onClick={() => {
          setOpen((v) => !v);
          setSubmenu(null);
        }}
      >
        ⋯
      </button>
      {open &&
        createPortal(
          <ul
            className="card-menu__flyout"
            role="menu"
            ref={flyoutRef}
            style={{ position: 'fixed', top: pos.top, left: pos.left }}
            onClick={(e) => e.stopPropagation()}
          >
            {(submenu ?? items).map((it) => (
              <li key={it.label} role="none">
                <button
                  type="button"
                  role="menuitem"
                  className="card-menu__item"
                  onClick={() => {
                    if (it.children) {
                      setSubmenu(it.children);
                      return;
                    }
                    setOpen(false);
                    setSubmenu(null);
                    it.onClick?.();
                  }}
                >
                  {it.label}
                </button>
              </li>
            ))}
          </ul>,
          document.body,
        )}
    </div>
  );
}

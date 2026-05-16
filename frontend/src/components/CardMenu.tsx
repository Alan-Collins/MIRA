import { useEffect, useRef, useState } from 'react';

export type CardMenuItem = {
  label: string;
  onClick?: () => void;
  children?: CardMenuItem[];
};

type Props = {
  items: CardMenuItem[];
  ariaLabel?: string;
};

/**
 * Three-dot menu button with a flyout list of items.
 *
 * Click events on the trigger and inside the flyout stop propagation, so the
 * card hosting the menu doesn't fire its own onClick when the menu is used.
 */
export function CardMenu({ items, ariaLabel = 'Open menu' }: Props) {
  const [open, setOpen] = useState(false);
  const [submenu, setSubmenu] = useState<CardMenuItem[] | null>(null);
  const rootRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const handle = (e: MouseEvent) => {
      if (rootRef.current && !rootRef.current.contains(e.target as Node)) {
        setOpen(false);
        setSubmenu(null);
      }
    };
    document.addEventListener('mousedown', handle);
    return () => document.removeEventListener('mousedown', handle);
  }, [open]);

  if (items.length === 0) return null;

  return (
    <div className="card-menu" ref={rootRef} onClick={(e) => e.stopPropagation()}>
      <button
        type="button"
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
      {open && (
        <ul className="card-menu__flyout" role="menu">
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
        </ul>
      )}
    </div>
  );
}

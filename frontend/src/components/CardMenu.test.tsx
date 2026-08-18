import { describe, it, expect, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { CardMenu } from './CardMenu';

describe('CardMenu', () => {
  it('renders nothing when items is empty', () => {
    const { container } = render(<CardMenu items={[]} />);
    expect(container).toBeEmptyDOMElement();
  });

  it('shows the flyout when the trigger is clicked', async () => {
    const user = userEvent.setup();
    render(<CardMenu items={[{ label: 'Archive', onClick: vi.fn() }]} />);
    expect(screen.queryByRole('menu')).not.toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /open menu/i }));
    expect(screen.getByRole('menu')).toBeInTheDocument();
    expect(screen.getByRole('menuitem', { name: 'Archive' })).toBeInTheDocument();
  });

  it('calls the item onClick and closes the flyout', async () => {
    const user = userEvent.setup();
    const archive = vi.fn();
    render(<CardMenu items={[{ label: 'Archive', onClick: archive }]} />);
    await user.click(screen.getByRole('button', { name: /open menu/i }));
    await user.click(screen.getByRole('menuitem', { name: 'Archive' }));
    expect(archive).toHaveBeenCalledOnce();
    expect(screen.queryByRole('menu')).not.toBeInTheDocument();
  });

  it('does not bubble clicks to ancestors', async () => {
    const user = userEvent.setup();
    const cardClick = vi.fn();
    render(
      <div onClick={cardClick}>
        <CardMenu items={[{ label: 'Archive', onClick: vi.fn() }]} />
      </div>,
    );
    await user.click(screen.getByRole('button', { name: /open menu/i }));
    await user.click(screen.getByRole('menuitem', { name: 'Archive' }));
    expect(cardClick).not.toHaveBeenCalled();
  });

  it('closes the flyout on outside click', async () => {
    const user = userEvent.setup();
    render(
      <div>
        <button>outside</button>
        <CardMenu items={[{ label: 'Archive', onClick: vi.fn() }]} />
      </div>,
    );
    await user.click(screen.getByRole('button', { name: /open menu/i }));
    expect(screen.getByRole('menu')).toBeInTheDocument();
    await user.click(screen.getByText('outside'));
    expect(screen.queryByRole('menu')).not.toBeInTheDocument();
  });
});

describe('CardMenu flyout placement', () => {
  function stubRect(el: Element, rect: Partial<DOMRect>) {
    vi.spyOn(el, 'getBoundingClientRect').mockReturnValue({
      x: 0, y: 0, top: 0, left: 0, right: 0, bottom: 0, width: 0, height: 0,
      toJSON: () => ({}), ...rect,
    } as DOMRect);
  }

  it('renders the flyout outside the menu root so ancestors cannot clip it', async () => {
    const user = userEvent.setup();
    const { container } = render(
      <div style={{ overflow: 'hidden' }}>
        <CardMenu items={[{ label: 'Archive', onClick: vi.fn() }]} />
      </div>,
    );
    await user.click(screen.getByRole('button', { name: /open menu/i }));
    const menu = screen.getByRole('menu');
    expect(document.body.contains(menu)).toBe(true);
    expect(container.querySelector('.card-menu')?.contains(menu)).toBe(false);
  });

  it('positions the flyout below the trigger when there is room', async () => {
    const user = userEvent.setup();
    render(<CardMenu items={[{ label: 'Archive', onClick: vi.fn() }]} />);
    const trigger = screen.getByRole('button', { name: /open menu/i });
    stubRect(trigger, { top: 100, bottom: 124, left: 300, right: 330, width: 30, height: 24 });
    await user.click(trigger);
    const menu = screen.getByRole('menu') as HTMLElement;
    expect(menu.style.position).toBe('fixed');
    expect(parseFloat(menu.style.top)).toBeGreaterThanOrEqual(124);
  });

  it('flips the flyout above the trigger when it would overflow the viewport bottom', async () => {
    const user = userEvent.setup();
    const bottom = window.innerHeight - 10;
    vi.spyOn(Element.prototype, 'getBoundingClientRect').mockImplementation(function (
      this: Element,
    ) {
      const rect = this.classList.contains('card-menu__flyout')
        ? { top: 0, bottom: 120, left: 0, right: 160, width: 160, height: 120 }
        : { top: bottom - 24, bottom, left: 300, right: 330, width: 30, height: 24 };
      return { x: rect.left, y: rect.top, toJSON: () => ({}), ...rect } as DOMRect;
    });
    render(<CardMenu items={[{ label: 'Archive', onClick: vi.fn() }]} />);
    await user.click(screen.getByRole('button', { name: /open menu/i }));
    const menu = screen.getByRole('menu') as HTMLElement;
    expect(parseFloat(menu.style.top)).toBeLessThanOrEqual(bottom - 24 - 120);
  });
});

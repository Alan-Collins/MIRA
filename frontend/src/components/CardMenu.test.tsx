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

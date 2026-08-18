import { describe, expect, it, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { DebugJsonModal } from './DebugJsonModal';

const PAYLOAD = { state: { current_status: 'partial' }, evidence_events: [] };

describe('DebugJsonModal', () => {
  it('renders the payload as formatted JSON', () => {
    render(<DebugJsonModal title="Objective Debug" payload={PAYLOAD} onClose={vi.fn()} />);
    expect(screen.getByTestId('debug-json').textContent).toBe(JSON.stringify(PAYLOAD, null, 2));
  });

  it('names the row it was opened from', () => {
    render(
      <DebugJsonModal title="Objective Debug" subtitle="12 · nick" payload={PAYLOAD} onClose={vi.fn()} />,
    );
    expect(screen.getByText('12 · nick')).toBeTruthy();
  });

  it('closes on the Close button', async () => {
    const onClose = vi.fn();
    render(<DebugJsonModal title="Objective Debug" payload={PAYLOAD} onClose={onClose} />);
    await userEvent.click(screen.getByRole('button', { name: 'Close' }));
    expect(onClose).toHaveBeenCalled();
  });

  it('closes on Escape', async () => {
    const onClose = vi.fn();
    render(<DebugJsonModal title="Objective Debug" payload={PAYLOAD} onClose={onClose} />);
    await userEvent.keyboard('{Escape}');
    expect(onClose).toHaveBeenCalled();
  });

  it('shows a loading state while the payload is still in flight', () => {
    // The fetch is a round trip; without this the button looks inert on a slow
    // link, which is the complaint the modal exists to answer.
    render(<DebugJsonModal title="Objective Debug" payload={null} loading onClose={vi.fn()} />);
    expect(screen.getByText('Loading…')).toBeTruthy();
    expect(screen.queryByTestId('debug-json')).toBeNull();
  });

  it('reports a failed load instead of an empty dialog', () => {
    render(
      <DebugJsonModal title="Objective Debug" payload={null} error="Request failed" onClose={vi.fn()} />,
    );
    expect(screen.getByText('Request failed')).toBeTruthy();
  });

  it('copies the JSON to the clipboard', async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.assign(navigator, { clipboard: { writeText } });
    render(<DebugJsonModal title="Objective Debug" payload={PAYLOAD} onClose={vi.fn()} />);
    await userEvent.click(screen.getByRole('button', { name: 'Copy JSON' }));
    expect(writeText).toHaveBeenCalledWith(JSON.stringify(PAYLOAD, null, 2));
  });

  it('renders a caller-supplied body in place of the JSON dump', () => {
    // Some debug output is not JSON at all (a malformed raw model response), and
    // some callers offer a rendered view of it; the chrome is still the same.
    render(
      <DebugJsonModal title="Audit debug" payload={PAYLOAD} body={<p>rendered view</p>} onClose={vi.fn()} />,
    );
    expect(screen.getByText('rendered view')).toBeTruthy();
    expect(screen.queryByTestId('debug-json')).toBeNull();
  });

  it('copies caller-supplied text when the body is not the payload', async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.assign(navigator, { clipboard: { writeText } });
    render(
      <DebugJsonModal
        title="Audit debug"
        payload={PAYLOAD}
        body={<p>rendered view</p>}
        copyText="not json at all"
        onClose={vi.fn()}
      />,
    );
    await userEvent.click(screen.getByRole('button', { name: 'Copy JSON' }));
    expect(writeText).toHaveBeenCalledWith('not json at all');
  });

  it('renders extra controls a caller supplies above the dump', () => {
    render(
      <DebugJsonModal title="Objective Debug" payload={PAYLOAD} onClose={vi.fn()}>
        <button>Markdown</button>
      </DebugJsonModal>,
    );
    expect(screen.getByRole('button', { name: 'Markdown' })).toBeTruthy();
  });
});

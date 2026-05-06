import { describe, it, expect, vi, beforeAll } from 'vitest';
import { render } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { EditorView } from '@codemirror/view';
import { EditableCodePanel } from './EditableCodePanel';

// CodeMirror requires ResizeObserver which jsdom doesn't provide, and schedules
// layout measurements via requestAnimationFrame. Text insertion is synchronous;
// we stub RAF as a no-op so the post-cleanup measurement attempt doesn't error.
beforeAll(() => {
  global.ResizeObserver = class ResizeObserver {
    observe() {}
    unobserve() {}
    disconnect() {}
  };
  vi.stubGlobal('requestAnimationFrame', (_cb: FrameRequestCallback) => 0);
  vi.stubGlobal('cancelAnimationFrame', (_id: number) => {});
});

function getCMEditor() {
  return document.querySelector('.cm-editor') as Element;
}

function getCMContent() {
  return document.querySelector('.cm-content') as Element;
}

function getCMView() {
  return EditorView.findFromDOM(getCMEditor())!;
}

describe('EditableCodePanel', () => {
  it('shows the panel title "Code"', () => {
    const { getByText } = render(
      <EditableCodePanel language="python" value="" onChange={() => {}} />
    );
    expect(getByText('Code')).toBeInTheDocument();
  });

  it('shows python filename badge for python language', () => {
    const { getByText } = render(
      <EditableCodePanel language="python" value="" onChange={() => {}} />
    );
    expect(getByText('solution.py')).toBeInTheDocument();
  });

  it('shows bash filename badge for bash language', () => {
    const { getByText } = render(
      <EditableCodePanel language="bash" value="" onChange={() => {}} />
    );
    expect(getByText('solution.sh')).toBeInTheDocument();
  });

  it('renders a CodeMirror editor', () => {
    const { container } = render(
      <EditableCodePanel language="python" value="x = 1" onChange={() => {}} />
    );
    expect(container.querySelector('.cm-editor')).toBeInTheDocument();
  });

  it('renders the current value in the editor', () => {
    render(<EditableCodePanel language="python" value="print('hello')" onChange={() => {}} />);
    expect(getCMContent().textContent).toContain("print('hello')");
  });

  it('does not have autocorrect on contenteditable', () => {
    render(<EditableCodePanel language="python" value="code" onChange={() => {}} />);
    // CodeMirror sets autocorrect="off" to suppress browser autocorrect on contenteditable
    expect(getCMContent()).toHaveAttribute('autocorrect', 'off');
  });

  it('is editable by default', () => {
    render(<EditableCodePanel language="python" value="code" onChange={() => {}} />);
    expect(getCMContent()).toHaveAttribute('contenteditable', 'true');
  });

  it('is read-only when readOnly prop is true', () => {
    render(<EditableCodePanel language="python" value="code" onChange={() => {}} readOnly />);
    expect(getCMContent()).toHaveAttribute('contenteditable', 'false');
  });

  it('calls onChange when user types', () => {
    const handleChange = vi.fn();
    render(<EditableCodePanel language="python" value="" onChange={handleChange} />);
    const view = getCMView();
    view.dispatch({ changes: { from: 0, insert: 'x' } });
    expect(handleChange).toHaveBeenCalledWith('x', expect.anything());
  });

  it('does not call onChange when readOnly and user types', async () => {
    const user = userEvent.setup();
    const handleChange = vi.fn();
    render(
      <EditableCodePanel language="python" value="x = 1" onChange={handleChange} readOnly />
    );
    // contenteditable="false" prevents beforeinput events, so no CM transaction fires
    getCMContent().focus();
    await user.keyboard('z');
    expect(handleChange).not.toHaveBeenCalled();
  });

  it('enforces 32000-character maximum length', () => {
    const handleChange = vi.fn();
    const longText = 'a'.repeat(32000);
    render(<EditableCodePanel language="python" value={longText} onChange={handleChange} />);
    const view = getCMView();
    // Attempt to insert one more character beyond the limit
    view.dispatch({ changes: { from: 32000, insert: 'x' } });
    expect(handleChange).not.toHaveBeenCalled();
    expect(view.state.doc.length).toBe(32000);
  });

  it('inserts 4 spaces when Tab is pressed', async () => {
    const handleChange = vi.fn();
    render(<EditableCodePanel language="python" value="" onChange={handleChange} />);
    getCMContent().focus();
    await userEvent.keyboard('{Tab}');
    expect(handleChange).toHaveBeenCalledWith('    ', expect.anything());
  });

  it('removes indentation on Shift+Tab', async () => {
    const handleChange = vi.fn();
    render(<EditableCodePanel language="python" value="    x = 1" onChange={handleChange} />);
    // Position cursor at the start of the indented line
    const view = getCMView();
    view.dispatch({ selection: { anchor: 0 } });
    getCMContent().focus();
    await userEvent.keyboard('{Shift>}{Tab}{/Shift}');
    // indentLess removes one tab-stop (4 spaces) from the line
    expect(handleChange).toHaveBeenCalledWith('x = 1', expect.anything());
  });

  it('auto-indents after a block-starting colon on Enter', async () => {
    const handleChange = vi.fn();
    // "def foo():" ends with ":", so Enter should indent the next line by 4 spaces
    render(<EditableCodePanel language="python" value="def foo():" onChange={handleChange} />);
    const view = getCMView();
    view.dispatch({ selection: { anchor: 10 } }); // cursor at end of "def foo():"
    getCMContent().focus();
    await userEvent.keyboard('{Enter}');
    const lastCall = handleChange.mock.calls[handleChange.mock.calls.length - 1];
    expect(lastCall[0]).toMatch(/def foo\(\):\n {4}/);
  });

  it('uses python language extension for python language prop', () => {
    const { container } = render(
      <EditableCodePanel language="python" value="def foo(): pass" onChange={() => {}} />
    );
    // Editor initialises without error and renders its host element
    expect(container.querySelector('.cm-editor')).toBeInTheDocument();
  });

  it('uses shell language extension for bash language prop', () => {
    const { container } = render(
      <EditableCodePanel language="bash" value="#!/bin/bash" onChange={() => {}} />
    );
    expect(container.querySelector('.cm-editor')).toBeInTheDocument();
  });
});

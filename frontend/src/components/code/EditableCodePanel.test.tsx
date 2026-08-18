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
  vi.stubGlobal('requestAnimationFrame', () => 0);
  vi.stubGlobal('cancelAnimationFrame', () => {});
});

function getCMEditor() {
  return document.querySelector('.cm-editor') as HTMLElement;
}

function getCMContent() {
  return document.querySelector('.cm-content') as HTMLElement;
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

  it('is read-only via EditorState.readOnly when readOnly prop is true', () => {
    render(<EditableCodePanel language="python" value="code" onChange={() => {}} readOnly />);
    expect(getCMView().state.readOnly).toBe(true);
    expect(getCMContent()).toHaveAttribute('aria-readonly', 'true');
  });

  it('stays focusable (so it can be scrolled) while read-only', () => {
    // EditorState.readOnly blocks edits but keeps the view editable, so the
    // content remains focusable — enabling keyboard scrolling and selection.
    render(<EditableCodePanel language="python" value="code" onChange={() => {}} readOnly />);
    expect(getCMContent()).toHaveAttribute('contenteditable', 'true');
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
    // EditorState.readOnly rejects user input transactions, so no CM change fires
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

  it('renders nav bar when historyLength >= 2', () => {
    const { getByRole, getByText } = render(
      <EditableCodePanel
        language="python"
        value=""
        onChange={() => {}}
        historyIndex={1}
        historyLength={3}
      />
    );
    expect(getByText('2 / 3')).toBeInTheDocument();
    expect(getByRole('button', { name: /back/i })).toBeInTheDocument();
    expect(getByRole('button', { name: /forward/i })).toBeInTheDocument();
  });

  it('does not render nav bar when historyLength < 2', () => {
    const { queryByRole } = render(
      <EditableCodePanel
        language="python"
        value=""
        onChange={() => {}}
        historyIndex={0}
        historyLength={1}
      />
    );
    expect(queryByRole('button', { name: /back/i })).toBeNull();
    expect(queryByRole('button', { name: /forward/i })).toBeNull();
  });

  it('back button is disabled at index 0', () => {
    const { getByRole } = render(
      <EditableCodePanel
        language="python"
        value=""
        onChange={() => {}}
        historyIndex={0}
        historyLength={2}
      />
    );
    expect(getByRole('button', { name: /back/i })).toBeDisabled();
  });

  it('forward button is disabled at last index', () => {
    const { getByRole } = render(
      <EditableCodePanel
        language="python"
        value=""
        onChange={() => {}}
        historyIndex={2}
        historyLength={3}
      />
    );
    expect(getByRole('button', { name: /forward/i })).toBeDisabled();
  });

  it('shows read-only indicator when readOnly is true', () => {
    const { getByText } = render(
      <EditableCodePanel language="python" value="" onChange={() => {}} readOnly />
    );
    expect(getByText('Viewing past code — editing disabled')).toBeInTheDocument();
  });
});

describe('EditableCodePanel — share budget dial', () => {
  it('shows no dial when the panel is not told a budget', () => {
    const { queryByRole } = render(
      <EditableCodePanel language="python" value="x = 1" onChange={() => {}} />
    );
    expect(queryByRole('progressbar')).not.toBeInTheDocument();
  });

  it('shows how much of the share budget the buffer uses', () => {
    const { getByRole } = render(
      <EditableCodePanel
        language="python"
        value={'x'.repeat(1200)}
        onChange={() => {}}
        shareBudget={3000}
      />
    );
    const dial = getByRole('progressbar');
    expect(dial).toHaveAttribute('aria-valuenow', '1200');
    expect(dial).toHaveAttribute('aria-valuemax', '3000');
    expect(dial).toHaveAttribute(
      'aria-valuetext',
      'Code uses 1,200 characters out of a maximum of 3,000',
    );
  });

  it('keeps counting past the budget so the student can see how far over they are', () => {
    const { getByRole } = render(
      <EditableCodePanel
        language="python"
        value={'x'.repeat(3412)}
        onChange={() => {}}
        shareBudget={3000}
      />
    );
    expect(getByRole('progressbar')).toHaveAttribute('aria-valuenow', '3412');
  });
});

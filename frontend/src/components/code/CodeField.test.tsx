import { describe, it, expect, vi, beforeAll } from 'vitest';
import { fireEvent, render, screen } from '@testing-library/react';
import { EditorView } from '@codemirror/view';
import { CodeField } from './CodeField';

// CodeMirror needs ResizeObserver (absent in jsdom) and schedules layout via
// requestAnimationFrame; stub both so mounting/measuring doesn't throw.
beforeAll(() => {
  global.ResizeObserver = class {
    observe() {}
    unobserve() {}
    disconnect() {}
  };
  vi.stubGlobal('requestAnimationFrame', () => 0);
  vi.stubGlobal('cancelAnimationFrame', () => {});
});

function getView() {
  return EditorView.findFromDOM(document.querySelector('.cm-editor') as HTMLElement)!;
}

describe('CodeField', () => {
  it('renders a CodeMirror editor with the current value', () => {
    render(<CodeField language="python" value="x = 1" onChange={() => {}} ariaLabel="Starter code" />);
    expect(document.querySelector('.cm-editor')).toBeInTheDocument();
    expect(document.querySelector('.cm-content')!.textContent).toContain('x = 1');
  });

  it('exposes the ariaLabel so the field is locatable by its accessible name', () => {
    render(<CodeField language="python" value="" onChange={() => {}} ariaLabel="Hidden tests" />);
    expect(screen.getByLabelText('Hidden tests')).toBeInTheDocument();
  });

  it('calls onChange with the new document when edited', () => {
    const handleChange = vi.fn();
    render(<CodeField language="python" value="" onChange={handleChange} ariaLabel="Starter code" />);
    getView().dispatch({ changes: { from: 0, insert: 'print(1)' } });
    expect(handleChange).toHaveBeenCalledWith('print(1)', expect.anything());
  });

  it('renders as an editable contenteditable', () => {
    render(<CodeField language="bash" value="ls" onChange={() => {}} ariaLabel="Sandbox setup script" />);
    expect(document.querySelector('.cm-content')).toHaveAttribute('contenteditable', 'true');
  });

  it('syntax-highlights tokens (keywords get a colored span, not plain text)', () => {
    render(<CodeField language="python" value="def f(): return 1" onChange={() => {}} ariaLabel="Starter code" />);
    // A populated highlight style wraps recognised tokens in colored spans; an
    // empty style would leave the content as bare text nodes.
    const colored = document.querySelector('.cm-content span[class]');
    expect(colored).toBeInTheDocument();
  });

  // The field is resizable by the wrapper's native corner grip. Auto-growth is
  // capped so a long document doesn't run the form off the page — but once the
  // author has sized the field by hand, that cap has to give way, or a drag
  // taller than the cap leaves the editor floating in a taller empty box.
  it('lifts the auto-height cap once the corner grip is dragged', () => {
    render(<CodeField language="bash" value="ls" onChange={() => {}} ariaLabel="Check 1 code" />);
    const field = document.querySelector('.code-field') as HTMLElement;
    field.getBoundingClientRect = () => ({
      left: 0, top: 0, right: 400, bottom: 200, width: 400, height: 200, x: 0, y: 0,
      toJSON: () => ({}),
    });
    expect(field.className).not.toContain('code-field--resized');

    fireEvent.mouseDown(field, { clientX: 396, clientY: 196 });
    expect(field.className).toContain('code-field--resized');
  });

  it('leaves the cap in place for a press anywhere but the grip', () => {
    render(<CodeField language="bash" value="ls" onChange={() => {}} ariaLabel="Check 1 code" />);
    const field = document.querySelector('.code-field') as HTMLElement;
    field.getBoundingClientRect = () => ({
      left: 0, top: 0, right: 400, bottom: 200, width: 400, height: 200, x: 0, y: 0,
      toJSON: () => ({}),
    });

    fireEvent.mouseDown(field, { clientX: 40, clientY: 40 });
    expect(field.className).not.toContain('code-field--resized');
  });

  it('does not mount the autocomplete tooltip container', () => {
    render(<CodeField language="python" value="pri" onChange={() => {}} ariaLabel="Starter code" />);
    // basicSetup.autocompletion:false means no completion plugin, so the editor
    // never creates a .cm-tooltip-autocomplete host.
    expect(document.querySelector('.cm-tooltip-autocomplete')).not.toBeInTheDocument();
  });
});

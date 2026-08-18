import { describe, it, expect } from 'vitest';
import { render } from '@testing-library/react';
import { SourceView } from './SourceView';
import { DiffView } from './DiffView';

const CODE = 'def f(n):\n    return n + 1\n';

describe('SourceView', () => {
  it('renders one numbered row per line', () => {
    const { container } = render(<SourceView content={CODE} language="python" />);
    expect(container.querySelectorAll('tr')).toHaveLength(CODE.split('\n').length);
  });

  it('says so when there is no code', () => {
    const { container } = render(<SourceView content="" language="python" />);
    expect(container.querySelector('.code-empty')).toHaveTextContent('No code loaded.');
  });

  it('leaves its DOM alone when the parent re-renders with the same snippet', () => {
    const { container, rerender } = render(<SourceView content={CODE} language="python" />);
    const bodies = Array.from(container.querySelectorAll('.line-code')).map(td => td.firstChild);

    rerender(<SourceView content={CODE} language="python" />);

    // Re-highlighting and re-writing every line on each render of the parent view
    // is pure waste: in PredictRunView the parent re-renders on every streamed
    // chunk of the coach's reply.
    Array.from(container.querySelectorAll('.line-code')).forEach((td, i) =>
      expect(td.firstChild).toBe(bodies[i]),
    );
  });

  it('does re-render when the snippet changes', () => {
    const { container, rerender } = render(<SourceView content={CODE} language="python" />);

    rerender(<SourceView content={'x = 1\n'} language="python" />);

    expect(container.querySelectorAll('tr')).toHaveLength(2);
    expect(container.textContent).toContain('x = 1');
  });
});

describe('DiffView', () => {
  it('leaves its DOM alone when the parent re-renders with the same content', () => {
    const { container, rerender } = render(
      <DiffView oldContent={CODE} newContent={'x = 1\n'} language="python" />,
    );
    const bodies = Array.from(container.querySelectorAll('.line-code')).map(td => td.firstChild);

    rerender(<DiffView oldContent={CODE} newContent={'x = 1\n'} language="python" />);

    Array.from(container.querySelectorAll('.line-code')).forEach((td, i) =>
      expect(td.firstChild).toBe(bodies[i]),
    );
  });

  it('redraws when a side changes', () => {
    const { container, rerender } = render(
      <DiffView oldContent={CODE} newContent={CODE} language="python" />,
    );

    rerender(<DiffView oldContent={CODE} newContent={'x = 2\n'} language="python" />);

    expect(container.textContent).toContain('x = 2');
  });
});

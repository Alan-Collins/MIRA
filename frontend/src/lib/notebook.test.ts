import { describe, expect, it } from 'vitest';

import { NotebookParseError, ipynbToMarkdown } from './notebook';

describe('ipynbToMarkdown', () => {
  it('passes through markdown cells verbatim', () => {
    const nb = JSON.stringify({
      cells: [
        { cell_type: 'markdown', source: ['# Title\n', '\n', 'Body.'] },
      ],
    });

    expect(ipynbToMarkdown(nb)).toBe('# Title\n\nBody.');
  });

  it('wraps code cells in a python fence', () => {
    const nb = JSON.stringify({
      cells: [
        { cell_type: 'code', source: 'x = 1\n' },
      ],
    });

    expect(ipynbToMarkdown(nb)).toBe('```python\nx = 1\n```');
  });

  it('renders text/plain outputs as text fences after the code', () => {
    const nb = JSON.stringify({
      cells: [
        {
          cell_type: 'code',
          source: 'x',
          outputs: [
            { output_type: 'execute_result', data: { 'text/plain': "'hi'" } },
          ],
        },
      ],
    });

    expect(ipynbToMarkdown(nb)).toBe('```python\nx\n```\n\n```text\n\'hi\'\n```');
  });

  it('renders stream outputs as text fences', () => {
    const nb = JSON.stringify({
      cells: [
        {
          cell_type: 'code',
          source: 'print("hi")',
          outputs: [
            { output_type: 'stream', name: 'stdout', text: ['hi\n'] },
          ],
        },
      ],
    });

    expect(ipynbToMarkdown(nb)).toBe('```python\nprint("hi")\n```\n\n```text\nhi\n```');
  });

  it('strips ANSI escapes from error tracebacks', () => {
    const nb = JSON.stringify({
      cells: [
        {
          cell_type: 'code',
          source: 'oops',
          outputs: [
            {
              output_type: 'error',
              ename: 'TypeError',
              evalue: 'bad',
              traceback: ['\x1b[0;31mTraceback (...)\x1b[0m', 'line 1'],
            },
          ],
        },
      ],
    });

    const out = ipynbToMarkdown(nb);
    expect(out).toContain('TypeError: bad');
    expect(out).toContain('Traceback (...)');
    expect(out).not.toContain('\x1b[');
  });

  it('silently skips image outputs', () => {
    const nb = JSON.stringify({
      cells: [
        {
          cell_type: 'code',
          source: 'plot()',
          outputs: [
            { output_type: 'display_data', data: { 'image/png': 'BASE64...' } },
          ],
        },
      ],
    });

    expect(ipynbToMarkdown(nb)).toBe('```python\nplot()\n```');
  });

  it('uses kernelspec language when present', () => {
    const nb = JSON.stringify({
      metadata: { kernelspec: { language: 'R' } },
      cells: [{ cell_type: 'code', source: 'plot(x)' }],
    });

    expect(ipynbToMarkdown(nb)).toBe('```r\nplot(x)\n```');
  });

  it('throws NotebookParseError on invalid JSON', () => {
    expect(() => ipynbToMarkdown('not json')).toThrow(NotebookParseError);
  });

  it('throws NotebookParseError when cells array is missing', () => {
    expect(() => ipynbToMarkdown('{}')).toThrow(NotebookParseError);
  });
});

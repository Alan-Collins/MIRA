import { describe, it, expect } from 'vitest';
import { renderMarkdown, highlightCode } from './markdown';

describe('renderMarkdown', () => {
  it('converts **bold** to <strong> tags', () => {
    const result = renderMarkdown('**bold**');
    expect(result).toContain('<strong>bold</strong>');
  });

  it('converts _italic_ to <em> tags', () => {
    const result = renderMarkdown('_italic_');
    expect(result).toContain('<em>italic</em>');
  });

  it('wraps text in <p> tags', () => {
    const result = renderMarkdown('hello');
    expect(result).toContain('<p>');
    expect(result).toContain('hello');
  });

  it('ignores a single line break, flowing the lines into one paragraph', () => {
    const result = renderMarkdown('line1\nline2');
    expect(result).not.toContain('<br>');
    expect(result).toBe('<p>line1\nline2</p>\n');
  });

  it('starts a new paragraph on a blank line', () => {
    const result = renderMarkdown('para1\n\npara2');
    expect(result).toContain('<p>para1</p>');
    expect(result).toContain('<p>para2</p>');
  });

  it('still honours an explicit hard break (two trailing spaces)', () => {
    const result = renderMarkdown('line1  \nline2');
    expect(result).toContain('<br>');
  });

  it('still honours an explicit hard break (trailing backslash)', () => {
    const result = renderMarkdown('line1\\\nline2');
    expect(result).toContain('<br>');
  });

  it('lets a list interrupt a paragraph after a single newline', () => {
    const result = renderMarkdown('Workflow:\n- one\n- two');
    expect(result).toContain('<ul>');
    expect(result).toContain('<li>one</li>');
    expect(result).toContain('<li>two</li>');
  });

  it('renders fenced code blocks as <pre><code>', () => {
    const result = renderMarkdown('```\ncode here\n```');
    expect(result).toContain('<pre>');
    expect(result).toContain('<code>');
    expect(result).toContain('code here');
  });

  it('sanitizes a <script> tag (XSS: removes it entirely)', () => {
    const result = renderMarkdown('<script>alert(1)</script>');
    expect(result).not.toContain('<script>');
    expect(result).not.toContain('alert(1)');
  });

  it('sanitizes an onerror attribute on an <img> tag', () => {
    const result = renderMarkdown('<img src="x" onerror="alert(1)">');
    expect(result).not.toContain('onerror');
  });

  it('preserves sanctioned mira evidence links', () => {
    const result = renderMarkdown('[Transcript](mira://evidence?conv_id=1&user_id=2&tab=transcript)');
    expect(result).toContain('href="mira://evidence?conv_id=1&amp;user_id=2&amp;tab=transcript"');
  });

  it('assigns a slugified id to headings so in-page anchors resolve', () => {
    const result = renderMarkdown('## What the AI can do');
    expect(result).toContain('id="what-the-ai-can-do"');
  });

  it('slugs headings that contain inline markdown', () => {
    const result = renderMarkdown('### Some *fancy* Heading!');
    expect(result).toContain('id="some-fancy-heading"');
    expect(result).toContain('<em>fancy</em>');
  });

  it('opens external http(s) links in a new tab with rel protection', () => {
    const result = renderMarkdown('[a study](https://example.org/paper)');
    expect(result).toContain('href="https://example.org/paper"');
    expect(result).toContain('target="_blank"');
    expect(result).toContain('rel="noopener noreferrer"');
  });

  it('leaves in-page anchor links without target or rel', () => {
    const result = renderMarkdown('[jump](#some-heading)');
    expect(result).toContain('href="#some-heading"');
    expect(result).not.toContain('target=');
    expect(result).not.toContain('rel=');
  });

  it('leaves mira:// links without target or rel', () => {
    const result = renderMarkdown('[Transcript](mira://evidence?conv_id=1)');
    expect(result).not.toContain('target=');
    expect(result).not.toContain('rel=');
  });

  it('preserves link titles on external links', () => {
    const result = renderMarkdown('[a study](https://example.org/paper "Smith 2025")');
    expect(result).toContain('title="Smith 2025"');
    expect(result).toContain('target="_blank"');
  });

  it('returns a string (never throws) for empty input', () => {
    expect(() => renderMarkdown('')).not.toThrow();
    expect(typeof renderMarkdown('')).toBe('string');
  });

  it('returns a string (never throws) for whitespace-only input', () => {
    expect(() => renderMarkdown('   ')).not.toThrow();
    expect(typeof renderMarkdown('   ')).toBe('string');
  });
});

describe('highlightCode', () => {
  it('returns highlighted HTML for python without throwing', () => {
    const result = highlightCode('print("hello")', 'python');
    expect(typeof result).toBe('string');
    expect(result.length).toBeGreaterThan(0);
  });

  it('returns highlighted HTML for bash without throwing', () => {
    const result = highlightCode('echo hello', 'bash');
    expect(typeof result).toBe('string');
    expect(result.length).toBeGreaterThan(0);
  });

  it('falls back to HTML-escaped plaintext for unknown language', () => {
    const result = highlightCode('hello world', 'cobol');
    expect(result).toBe('hello world');
  });

  it('escapes < and > in plaintext fallback', () => {
    const result = highlightCode('<div>', 'unknown');
    expect(result).toContain('&lt;');
    expect(result).toContain('&gt;');
    expect(result).not.toContain('<div>');
  });

  it('escapes & in plaintext fallback', () => {
    const result = highlightCode('a & b', 'unknown');
    expect(result).toContain('&amp;');
  });

  it('falls back gracefully for language "none"', () => {
    const result = highlightCode('some code', 'none');
    expect(typeof result).toBe('string');
    expect(result).toContain('some code');
  });

  it('returns a string for empty code input', () => {
    expect(typeof highlightCode('', 'python')).toBe('string');
  });
});

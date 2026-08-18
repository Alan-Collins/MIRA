import { describe, it, expect } from 'vitest';
import {
  MAX_CHAT_CONTENT_CHARS,
  MAX_CHAT_CODE_CHARS,
  MAX_TERMINAL_ATTACHMENT_CHARS,
  clipTerminalOutput,
} from './messageLimits';

describe('message limits', () => {
  it('gives the chat body, code and run output separate budgets', () => {
    expect(MAX_CHAT_CONTENT_CHARS).toBe(2000);
    expect(MAX_CHAT_CODE_CHARS).toBe(3000);
    expect(MAX_TERMINAL_ATTACHMENT_CHARS).toBe(2000);
  });
});

describe('clipTerminalOutput', () => {
  it('leaves output within the limit untouched', () => {
    expect(clipTerminalOutput('all fine')).toBe('all fine');
  });

  it('leaves output exactly at the limit untouched', () => {
    const text = 'z'.repeat(MAX_TERMINAL_ATTACHMENT_CHARS);
    expect(clipTerminalOutput(text)).toBe(text);
  });

  it('keeps both ends of oversized output', () => {
    const clipped = clipTerminalOutput('HEAD' + 'm'.repeat(6000) + 'TAIL');
    expect(clipped.startsWith('HEAD')).toBe(true);
    expect(clipped.endsWith('TAIL')).toBe(true);
  });

  it('never returns more than the limit', () => {
    for (const size of [2001, 3000, 12345, 100000]) {
      expect(clipTerminalOutput('q'.repeat(size)).length).toBeLessThanOrEqual(
        MAX_TERMINAL_ATTACHMENT_CHARS,
      );
    }
  });

  it('states how many characters were omitted, and the count adds up', () => {
    const clipped = clipTerminalOutput('q'.repeat(5000));
    const marker = clipped.match(/\n… \[([\d,]+) characters omitted\] …\n/);
    expect(marker).not.toBeNull();
    const stated = Number(marker![1].replace(/,/g, ''));
    expect(stated + (clipped.length - marker![0].length)).toBe(5000);
  });

  it('honours an explicit limit', () => {
    expect(clipTerminalOutput('q'.repeat(500), 200).length).toBeLessThanOrEqual(200);
  });
});

import { describe, it, expect } from 'vitest';
import { renderHook, act } from '@testing-library/react';
import { useChatHistory } from './useChatHistory';
import { makeHistoryMessage } from '../test/fixtures';

describe('useChatHistory initial state', () => {
  it('starts with an empty entries array', () => {
    const { result } = renderHook(() => useChatHistory({ peerLabel: 'TA' }));
    expect(result.current.entries).toEqual([]);
  });
});

describe('appendUser', () => {
  it('adds a chat entry with kind "chat" and role "user"', () => {
    const { result } = renderHook(() => useChatHistory({ peerLabel: 'TA' }));
    act(() => result.current.appendUser('hello'));
    expect(result.current.entries).toHaveLength(1);
    const entry = result.current.entries[0];
    expect(entry.kind).toBe('chat');
    if (entry.kind === 'chat') {
      expect(entry.role).toBe('user');
      expect(entry.senderName).toBe('You');
    }
  });

  it('uses the provided text verbatim', () => {
    const { result } = renderHook(() => useChatHistory({ peerLabel: 'TA' }));
    act(() => result.current.appendUser('my message'));
    const entry = result.current.entries[0];
    if (entry.kind === 'chat') expect(entry.text).toBe('my message');
  });

  it('appends successive messages in order', () => {
    const { result } = renderHook(() => useChatHistory({ peerLabel: 'TA' }));
    act(() => {
      result.current.appendUser('first');
      result.current.appendUser('second');
    });
    expect(result.current.entries).toHaveLength(2);
    const [a, b] = result.current.entries;
    if (a.kind === 'chat' && b.kind === 'chat') {
      expect(a.text).toBe('first');
      expect(b.text).toBe('second');
    }
  });

  it('generates a ts ISO string parseable by Date', () => {
    const { result } = renderHook(() => useChatHistory({ peerLabel: 'TA' }));
    act(() => result.current.appendUser('hello'));
    const entry = result.current.entries[0];
    if (entry.kind === 'chat') {
      expect(isNaN(new Date(entry.ts).getTime())).toBe(false);
    }
  });
});

describe('appendPeer', () => {
  it('adds a chat entry with kind "chat" and role "peer"', () => {
    const { result } = renderHook(() => useChatHistory({ peerLabel: 'TA' }));
    act(() => result.current.appendPeer('TA', 'hi there'));
    const entry = result.current.entries[0];
    expect(entry.kind).toBe('chat');
    if (entry.kind === 'chat') {
      expect(entry.role).toBe('peer');
      expect(entry.senderName).toBe('TA');
    }
  });

  it('uses the provided timestamp when given', () => {
    const { result } = renderHook(() => useChatHistory({ peerLabel: 'TA' }));
    const ts = '2024-06-01T10:00:00.000Z';
    act(() => result.current.appendPeer('TA', 'hi', ts));
    const entry = result.current.entries[0];
    if (entry.kind === 'chat') expect(entry.ts).toBe(ts);
  });

  it('falls back to current time when ts is null', () => {
    const { result } = renderHook(() => useChatHistory({ peerLabel: 'TA' }));
    act(() => result.current.appendPeer('TA', 'hi', null));
    const entry = result.current.entries[0];
    if (entry.kind === 'chat') {
      expect(isNaN(new Date(entry.ts).getTime())).toBe(false);
    }
  });

  it('falls back to current time when ts is undefined', () => {
    const { result } = renderHook(() => useChatHistory({ peerLabel: 'TA' }));
    act(() => result.current.appendPeer('TA', 'hi'));
    const entry = result.current.entries[0];
    if (entry.kind === 'chat') {
      expect(isNaN(new Date(entry.ts).getTime())).toBe(false);
    }
  });

  it('ignores an empty message (e.g. a tool call with no preamble text)', () => {
    const { result } = renderHook(() => useChatHistory({ peerLabel: 'TA' }));
    act(() => result.current.appendPeer('TA', ''));
    expect(result.current.entries).toHaveLength(0);
  });

  it('ignores a whitespace-only message', () => {
    const { result } = renderHook(() => useChatHistory({ peerLabel: 'TA' }));
    act(() => result.current.appendPeer('TA', '   \n  '));
    expect(result.current.entries).toHaveLength(0);
  });
});

describe('appendSystem', () => {
  it('adds an entry with kind "system"', () => {
    const { result } = renderHook(() => useChatHistory({ peerLabel: 'TA' }));
    act(() => result.current.appendSystem('notice'));
    expect(result.current.entries[0].kind).toBe('system');
  });

  it('stores the text content', () => {
    const { result } = renderHook(() => useChatHistory({ peerLabel: 'TA' }));
    act(() => result.current.appendSystem('some notice'));
    const entry = result.current.entries[0];
    if (entry.kind === 'system') expect(entry.text).toBe('some notice');
  });
});

describe('seedFromHistory', () => {
  it('replaces all existing entries with the mapped history', () => {
    const { result } = renderHook(() => useChatHistory({ peerLabel: 'TA' }));
    act(() => result.current.appendUser('before'));
    act(() => result.current.seedFromHistory([makeHistoryMessage({ role: 'user', content: 'seeded' })]));
    expect(result.current.entries).toHaveLength(1);
    if (result.current.entries[0].kind === 'chat') {
      expect(result.current.entries[0].text).toBe('seeded');
    }
  });

  it('maps role "user" messages to senderName "You"', () => {
    const { result } = renderHook(() => useChatHistory({ peerLabel: 'TA' }));
    act(() => result.current.seedFromHistory([makeHistoryMessage({ role: 'user' })]));
    const entry = result.current.entries[0];
    if (entry.kind === 'chat') expect(entry.senderName).toBe('You');
  });

  it('maps role "assistant" messages to peerLabel', () => {
    const { result } = renderHook(() => useChatHistory({ peerLabel: 'Professor' }));
    act(() => result.current.seedFromHistory([makeHistoryMessage({ role: 'assistant' })]));
    const entry = result.current.entries[0];
    if (entry.kind === 'chat') expect(entry.senderName).toBe('Professor');
  });

  it('preserves ts from the history message', () => {
    const { result } = renderHook(() => useChatHistory({ peerLabel: 'TA' }));
    const ts = '2024-01-15T09:00:00.000Z';
    act(() => result.current.seedFromHistory([makeHistoryMessage({ ts })]));
    const entry = result.current.entries[0];
    if (entry.kind === 'chat') expect(entry.ts).toBe(ts);
  });

  it('clears existing entries when called with empty array', () => {
    const { result } = renderHook(() => useChatHistory({ peerLabel: 'TA' }));
    act(() => result.current.appendUser('hello'));
    act(() => result.current.seedFromHistory([]));
    expect(result.current.entries).toHaveLength(0);
  });

  it('produces stable IDs across repeated calls with the same history', () => {
    const { result } = renderHook(() => useChatHistory({ peerLabel: 'TA' }));
    const msgs = [makeHistoryMessage({ role: 'user', ts: '2024-01-01T00:00:00.000Z' })];
    act(() => result.current.seedFromHistory(msgs));
    const firstId = result.current.entries[0].id;
    act(() => result.current.seedFromHistory(msgs));
    expect(result.current.entries[0].id).toBe(firstId);
  });

  it('maps a popup_marker row to a marker entry carrying the popup conv id', () => {
    const { result } = renderHook(() => useChatHistory({ peerLabel: 'Mentor' }));
    act(() => result.current.seedFromHistory([
      makeHistoryMessage({ role: 'popup_marker', content: 'mentor-pop-5', ts: 't1' }),
    ]));
    const entry = result.current.entries[0];
    expect(entry.kind).toBe('marker');
    if (entry.kind === 'marker') expect(entry.popupConvId).toBe('mentor-pop-5');
  });
});

describe('appendMarker', () => {
  it('adds one marker entry and dedupes by popup conv id', () => {
    const { result } = renderHook(() => useChatHistory({ peerLabel: 'Mentor' }));
    act(() => result.current.appendMarker('mentor-pop-7', 't1'));
    act(() => result.current.appendMarker('mentor-pop-7', 't2'));
    const markers = result.current.entries.filter((e) => e.kind === 'marker');
    expect(markers).toHaveLength(1);
  });
});

describe('peer streaming (appendPeerDelta / endPeerStream / resetPeerStream)', () => {
  it('appendPeerDelta creates a streaming peer entry', () => {
    const { result } = renderHook(() => useChatHistory({ peerLabel: 'TA' }));
    act(() => result.current.appendPeerDelta('Mentor', 'Hel'));
    expect(result.current.entries).toHaveLength(1);
    const entry = result.current.entries[0];
    expect(entry.kind).toBe('chat');
    if (entry.kind === 'chat') {
      expect(entry.role).toBe('peer');
      expect(entry.senderName).toBe('Mentor');
      expect(entry.text).toBe('Hel');
    }
  });

  it('successive deltas accumulate into a single growing entry', () => {
    const { result } = renderHook(() => useChatHistory({ peerLabel: 'TA' }));
    act(() => {
      result.current.appendPeerDelta('Mentor', 'Hel');
      result.current.appendPeerDelta('Mentor', 'lo');
      result.current.appendPeerDelta('Mentor', ' there');
    });
    expect(result.current.entries).toHaveLength(1);
    const entry = result.current.entries[0];
    if (entry.kind === 'chat') expect(entry.text).toBe('Hello there');
  });

  it('keeps a stable entry id while deltas accumulate', () => {
    const { result } = renderHook(() => useChatHistory({ peerLabel: 'TA' }));
    act(() => result.current.appendPeerDelta('Mentor', 'a'));
    const id = result.current.entries[0].id;
    act(() => result.current.appendPeerDelta('Mentor', 'b'));
    expect(result.current.entries[0].id).toBe(id);
  });

  it('deltas after a completed peer message start a new bubble', () => {
    const { result } = renderHook(() => useChatHistory({ peerLabel: 'TA' }));
    act(() => result.current.appendPeer('Mentor', 'done message'));
    act(() => result.current.appendPeerDelta('Mentor', 'new'));
    expect(result.current.entries).toHaveLength(2);
    const last = result.current.entries[1];
    if (last.kind === 'chat') expect(last.text).toBe('new');
  });

  it('endPeerStream finalizes the bubble and applies the server ts', () => {
    const { result } = renderHook(() => useChatHistory({ peerLabel: 'TA' }));
    act(() => {
      result.current.appendPeerDelta('Mentor', 'Hi');
    });
    act(() => result.current.endPeerStream('2026-06-12T10:00:00+00:00'));
    const entry = result.current.entries[0];
    if (entry.kind === 'chat') expect(entry.ts).toBe('2026-06-12T10:00:00+00:00');
    // A later delta must not be appended to the finalized bubble.
    act(() => result.current.appendPeerDelta('Mentor', 'next reply'));
    expect(result.current.entries).toHaveLength(2);
  });

  it('endPeerStream without an active stream is a no-op', () => {
    const { result } = renderHook(() => useChatHistory({ peerLabel: 'TA' }));
    act(() => result.current.appendPeer('Mentor', 'plain'));
    act(() => result.current.endPeerStream('2026-06-12T10:00:00+00:00'));
    expect(result.current.entries).toHaveLength(1);
    const entry = result.current.entries[0];
    if (entry.kind === 'chat') expect(entry.ts).not.toBe('2026-06-12T10:00:00+00:00');
  });

  it('resetPeerStream removes the pending bubble', () => {
    const { result } = renderHook(() => useChatHistory({ peerLabel: 'TA' }));
    act(() => result.current.appendUser('question'));
    act(() => result.current.appendPeerDelta('Mentor', 'Let me check'));
    act(() => result.current.resetPeerStream());
    expect(result.current.entries).toHaveLength(1);
    expect(result.current.entries[0].kind).toBe('chat');
    if (result.current.entries[0].kind === 'chat') {
      expect(result.current.entries[0].role).toBe('user');
    }
  });

  it('resetPeerStream without an active stream is a no-op', () => {
    const { result } = renderHook(() => useChatHistory({ peerLabel: 'TA' }));
    act(() => result.current.appendPeer('Mentor', 'plain'));
    act(() => result.current.resetPeerStream());
    expect(result.current.entries).toHaveLength(1);
  });

  it('streaming resumes cleanly after a reset', () => {
    const { result } = renderHook(() => useChatHistory({ peerLabel: 'TA' }));
    act(() => result.current.appendPeerDelta('Mentor', 'preamble'));
    act(() => result.current.resetPeerStream());
    act(() => {
      result.current.appendPeerDelta('Mentor', 'real');
      result.current.appendPeerDelta('Mentor', ' reply');
    });
    expect(result.current.entries).toHaveLength(1);
    const entry = result.current.entries[0];
    if (entry.kind === 'chat') expect(entry.text).toBe('real reply');
  });
});

describe('clear', () => {
  it('resets entries to empty array', () => {
    const { result } = renderHook(() => useChatHistory({ peerLabel: 'TA' }));
    act(() => {
      result.current.appendUser('hello');
      result.current.appendSystem('notice');
    });
    act(() => result.current.clear());
    expect(result.current.entries).toHaveLength(0);
  });
});

describe('peerLabel option', () => {
  it('uses peerLabel in seedFromHistory mapping for assistant messages', () => {
    const { result } = renderHook(() => useChatHistory({ peerLabel: 'Tutor' }));
    act(() => result.current.seedFromHistory([makeHistoryMessage({ role: 'assistant', content: 'hi' })]));
    const entry = result.current.entries[0];
    if (entry.kind === 'chat') expect(entry.senderName).toBe('Tutor');
  });
});

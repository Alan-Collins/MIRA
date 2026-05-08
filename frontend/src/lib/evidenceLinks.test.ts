import { describe, expect, it } from 'vitest';
import { parseEvidenceLinkHref } from './evidenceLinks';

describe('parseEvidenceLinkHref', () => {
  it('parses a valid evidence link', () => {
    expect(
      parseEvidenceLinkHref(
        'mira://evidence?conv_id=manager-assistant-123&user_id=42&tab=summary',
      ),
    ).toEqual({
      convId: 'manager-assistant-123',
      userId: '42',
      tab: 'summary',
    });
  });

  it('rejects non-mira schemes', () => {
    expect(
      parseEvidenceLinkHref('https://example.com?conv_id=1&user_id=2&tab=transcript'),
    ).toBeNull();
  });

  it('rejects invalid tabs', () => {
    expect(
      parseEvidenceLinkHref('mira://evidence?conv_id=1&user_id=2&tab=session_summary'),
    ).toBeNull();
  });

  it('rejects missing required params', () => {
    expect(parseEvidenceLinkHref('mira://evidence?conv_id=1&tab=profile')).toBeNull();
  });

  it('rejects duplicate or unexpected params', () => {
    expect(
      parseEvidenceLinkHref('mira://evidence?conv_id=1&user_id=2&tab=profile&tab=summary'),
    ).toBeNull();
    expect(
      parseEvidenceLinkHref('mira://evidence?conv_id=1&user_id=2&tab=profile&x=1'),
    ).toBeNull();
  });
});

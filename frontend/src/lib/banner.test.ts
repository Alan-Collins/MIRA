import { afterEach, describe, expect, it } from 'vitest';
import { dismissBanner, shouldShowBanner } from './banner';

afterEach(() => {
  localStorage.clear();
});

describe('shouldShowBanner', () => {
  it('hides when there is no banner', () => {
    expect(shouldShowBanner(null)).toBe(false);
  });

  it('hides when the text is empty or whitespace', () => {
    expect(shouldShowBanner({ text: '', updated_at: 'v1' })).toBe(false);
    expect(shouldShowBanner({ text: '   ', updated_at: 'v1' })).toBe(false);
  });

  it('shows when there is text and no prior dismissal', () => {
    expect(shouldShowBanner({ text: 'Heads up', updated_at: 'v1' })).toBe(true);
  });

  it('hides after dismissing the same version', () => {
    const banner = { text: 'Heads up', updated_at: 'v1' };
    dismissBanner(banner);
    expect(shouldShowBanner(banner)).toBe(false);
  });

  it('re-shows when the version changes after a dismissal', () => {
    dismissBanner({ text: 'Heads up', updated_at: 'v1' });
    expect(shouldShowBanner({ text: 'New text', updated_at: 'v2' })).toBe(true);
  });
});

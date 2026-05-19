import { describe, it, expect } from 'vitest';
import { slugify } from './slugify';

describe('slugify', () => {
  it('lowercases and dashes whitespace', () => {
    expect(slugify('CS1 Spring')).toBe('cs1-spring');
  });

  it('collapses runs of non-alphanumerics into a single dash', () => {
    expect(slugify('Week 1 -- Intro!! to_Python')).toBe('week-1-intro-to-python');
  });

  it('trims leading and trailing dashes', () => {
    expect(slugify('   spaces around   ')).toBe('spaces-around');
    expect(slugify('!!!hello!!!')).toBe('hello');
  });

  it('strips diacritics', () => {
    expect(slugify('Naïve résumé')).toBe('naive-resume');
  });

  it('returns empty string for non-alphanumeric-only input', () => {
    expect(slugify('!!!')).toBe('');
    expect(slugify('')).toBe('');
  });
});

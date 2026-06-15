import { describe, it, expect } from 'vitest';
import {
  HELP_TOPICS,
  WIRED_HELP_TOPICS,
  getHelpTopic,
  helpGroups,
} from './registry';

describe('help registry', () => {
  it('every topic has a non-empty title and body', () => {
    for (const topic of HELP_TOPICS) {
      expect(topic.title.trim().length, `title for ${topic.id}`).toBeGreaterThan(0);
      expect(topic.body.trim().length, `body for ${topic.id}`).toBeGreaterThan(0);
    }
  });

  it('topic ids are unique', () => {
    const ids = HELP_TOPICS.map((t) => t.id);
    expect(new Set(ids).size).toBe(ids.length);
  });

  it('every wired (deep-linked) topic id exists in the registry', () => {
    for (const id of WIRED_HELP_TOPICS) {
      expect(getHelpTopic(id), `wired topic ${id} missing from registry`).toBeDefined();
    }
  });

  it('groups every topic and preserves first-appearance order', () => {
    const groups = helpGroups();
    const totalTopics = groups.reduce((n, g) => n + g.topics.length, 0);
    expect(totalTopics).toBe(HELP_TOPICS.length);
    expect(groups.every((g) => g.topics.length > 0)).toBe(true);
    expect(groups.map((g) => g.group)).toEqual([
      'Getting Started',
      'Using Exercises',
      'The Learning Tools',
      'Reference',
    ]);
  });

  it('getHelpTopic returns undefined for an unknown id', () => {
    // @ts-expect-error intentionally passing an invalid id
    expect(getHelpTopic('does-not-exist')).toBeUndefined();
  });
});

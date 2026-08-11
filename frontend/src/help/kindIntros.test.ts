import { describe, it, expect } from 'vitest';
import {
  KIND_INTROS,
  KIND_INTRO_TAB_IDS,
  KIND_INTRO_TAB_LABELS,
  getKindIntro,
  kindIntroBody,
} from './kindIntros';
import { HELP_TOPICS } from './registry';

const KINDS = ['ta_office_hours', 'pair_coding', 'broken_code', 'predict_run', 'ai_assisted_dev'] as const;

describe('KIND_INTROS', () => {
  it('covers every exercise kind', () => {
    expect(Object.keys(KIND_INTROS).sort()).toEqual([...KINDS].sort());
  });

  it('gives every kind all four tabs in a stable order', () => {
    for (const kind of KINDS) {
      expect(KIND_INTROS[kind].tabs.map((t) => t.id)).toEqual([...KIND_INTRO_TAB_IDS]);
    }
  });

  it('labels every tab', () => {
    for (const id of KIND_INTRO_TAB_IDS) {
      expect(KIND_INTRO_TAB_LABELS[id]).toBeTruthy();
    }
  });

  it('has non-empty body text for every tab', () => {
    for (const kind of KINDS) {
      for (const tab of KIND_INTROS[kind].tabs) {
        expect(tab.body.trim().length).toBeGreaterThan(0);
      }
    }
  });

  it('points every kind at a help topic that exists', () => {
    for (const kind of KINDS) {
      const topicId = KIND_INTROS[kind].helpTopicId;
      expect(HELP_TOPICS.some((t) => t.id === topicId)).toBe(true);
    }
  });

  it('titles every kind', () => {
    for (const kind of KINDS) {
      expect(KIND_INTROS[kind].title.trim().length).toBeGreaterThan(0);
    }
  });
});

describe('getKindIntro', () => {
  it('resolves a known kind', () => {
    expect(getKindIntro('broken_code')?.kind).toBe('broken_code');
  });

  it('returns undefined for an unknown kind', () => {
    expect(getKindIntro('not_a_kind' as never)).toBeUndefined();
  });
});

describe('kindIntroBody', () => {
  it('returns the Intro tab body, which the help page opens with', () => {
    expect(kindIntroBody('pair_coding')).toBe(
      KIND_INTROS.pair_coding.tabs.find((t) => t.id === 'intro')!.body,
    );
  });
});

describe('help topics for exercise kinds', () => {
  it('open with the same Intro text the modal shows, so the two cannot drift', () => {
    for (const kind of KINDS) {
      const topic = HELP_TOPICS.find((t) => t.id === KIND_INTROS[kind].helpTopicId)!;
      expect(topic.body).toContain(kindIntroBody(kind).trim());
    }
  });

  it('put the Intro text before the long-form sections', () => {
    for (const kind of KINDS) {
      const topic = HELP_TOPICS.find((t) => t.id === KIND_INTROS[kind].helpTopicId)!;
      const introAt = topic.body.indexOf(kindIntroBody(kind).trim());
      const firstSectionAt = topic.body.indexOf('\n## ');
      expect(introAt).toBeGreaterThanOrEqual(0);
      expect(introAt).toBeLessThan(firstSectionAt);
    }
  });

  it('give each kind page exactly one top-level heading', () => {
    for (const kind of KINDS) {
      const topic = HELP_TOPICS.find((t) => t.id === KIND_INTROS[kind].helpTopicId)!;
      const h1s = topic.body.split('\n').filter((l) => l.startsWith('# '));
      expect(h1s).toHaveLength(1);
    }
  });
});

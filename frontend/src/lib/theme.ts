const STORAGE_KEY = 'mira:theme';

export const DEFAULT_THEME = 'carbon' as const;

export type ThemeId =
  | 'carbon'
  | 'slate'
  | 'ember'
  | 'obsidian'
  | 'daylight'
  | 'parchment'
  | 'studio'
  | 'chalk';

export type Theme = {
  id: ThemeId;
  name: string;
  mode: 'light' | 'dark';
  tags: string[];
  swatch: { bg: string; surface: string; accent: string; text: string };
};

export const THEMES: Theme[] = [
  {
    id: 'carbon',
    name: 'Carbon',
    mode: 'dark',
    tags: [],
    swatch: { bg: '#0d1117', surface: '#161b22', accent: '#388bfd', text: '#e6edf3' },
  },
  {
    id: 'slate',
    name: 'Slate',
    mode: 'dark',
    tags: [],
    swatch: { bg: '#1e2030', surface: '#24273a', accent: '#8aadf4', text: '#cad3f5' },
  },
  {
    id: 'ember',
    name: 'Ember',
    mode: 'dark',
    tags: ['warm'],
    swatch: { bg: '#130e08', surface: '#1e1610', accent: '#c44a28', text: '#f0e0cc' },
  },
  {
    id: 'obsidian',
    name: 'Obsidian',
    mode: 'dark',
    tags: ['high contrast'],
    swatch: { bg: '#000000', surface: '#0d0d0d', accent: '#00d9ff', text: '#ffffff' },
  },
  {
    id: 'daylight',
    name: 'Daylight',
    mode: 'light',
    tags: [],
    swatch: { bg: '#f6f8fa', surface: '#ffffff', accent: '#0969da', text: '#1f2328' },
  },
  {
    id: 'parchment',
    name: 'Parchment',
    mode: 'light',
    tags: ['warm'],
    swatch: { bg: '#fdf6ef', surface: '#ffffff', accent: '#c16922', text: '#2c1a0e' },
  },
  {
    id: 'studio',
    name: 'Studio',
    mode: 'light',
    tags: ['minimal'],
    swatch: { bg: '#ffffff', surface: '#ffffff', accent: '#6366f1', text: '#111111' },
  },
  {
    id: 'chalk',
    name: 'Chalk',
    mode: 'light',
    tags: ['high contrast'],
    swatch: { bg: '#ffffff', surface: '#f0f0f0', accent: '#0044cc', text: '#000000' },
  },
];

export function getSavedTheme(): ThemeId {
  const saved = localStorage.getItem(STORAGE_KEY);
  return (saved && THEMES.some((t) => t.id === saved) ? saved : DEFAULT_THEME) as ThemeId;
}

export function initTheme(): void {
  const id = getSavedTheme();
  if (id !== DEFAULT_THEME) {
    document.documentElement.dataset.theme = id;
  }
}

export function applyTheme(id: ThemeId): void {
  if (id === DEFAULT_THEME) {
    delete document.documentElement.dataset.theme;
  } else {
    document.documentElement.dataset.theme = id;
  }
  localStorage.setItem(STORAGE_KEY, id);
}

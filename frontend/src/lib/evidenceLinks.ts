export type EvidenceTab = 'transcript' | 'summary' | 'profile';

export interface EvidenceLinkTarget {
  convId: string;
  userId: string;
  tab: EvidenceTab;
  quote?: string;
}

const VALID_TABS = new Set<EvidenceTab>(['transcript', 'summary', 'profile']);
const REQUIRED_KEYS = new Set(['conv_id', 'user_id', 'tab']);
const OPTIONAL_KEYS = new Set(['quote']);

export function parseEvidenceLinkHref(href: string): EvidenceLinkTarget | null {
  let url: URL;
  try {
    url = new URL(href);
  } catch {
    return null;
  }

  if (url.protocol !== 'mira:' || url.hostname !== 'evidence') {
    return null;
  }
  if (url.pathname && url.pathname !== '/') {
    return null;
  }

  const keys = new Set<string>();
  for (const [key] of url.searchParams.entries()) {
    if (keys.has(key) || (!REQUIRED_KEYS.has(key) && !OPTIONAL_KEYS.has(key))) {
      return null;
    }
    keys.add(key);
  }
  for (const key of REQUIRED_KEYS) {
    if (!keys.has(key)) {
      return null;
    }
  }
  for (const key of OPTIONAL_KEYS) {
    if (url.searchParams.getAll(key).length > 1) {
      return null;
    }
  }
  if (keys.size < REQUIRED_KEYS.size) {
    return null;
  }

  const convId = url.searchParams.get('conv_id')?.trim();
  const userId = url.searchParams.get('user_id')?.trim();
  const tab = url.searchParams.get('tab')?.trim();

  if (!convId || !userId || !tab || !VALID_TABS.has(tab as EvidenceTab)) {
    return null;
  }

  const quote = url.searchParams.get('quote')?.trim();

  return { convId, userId, tab: tab as EvidenceTab, ...(quote ? { quote } : {}) };
}

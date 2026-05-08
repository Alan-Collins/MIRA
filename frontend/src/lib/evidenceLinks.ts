export type EvidenceTab = 'transcript' | 'summary' | 'profile';

export interface EvidenceLinkTarget {
  convId: string;
  userId: string;
  tab: EvidenceTab;
}

const VALID_TABS = new Set<EvidenceTab>(['transcript', 'summary', 'profile']);
const EXPECTED_KEYS = new Set(['conv_id', 'user_id', 'tab']);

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
    if (keys.has(key) || !EXPECTED_KEYS.has(key)) {
      return null;
    }
    keys.add(key);
  }
  if (keys.size !== EXPECTED_KEYS.size) {
    return null;
  }

  const convId = url.searchParams.get('conv_id')?.trim();
  const userId = url.searchParams.get('user_id')?.trim();
  const tab = url.searchParams.get('tab')?.trim();

  if (!convId || !userId || !tab || !VALID_TABS.has(tab as EvidenceTab)) {
    return null;
  }

  return { convId, userId, tab: tab as EvidenceTab };
}

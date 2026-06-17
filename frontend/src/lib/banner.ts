// Client-side dismissal tracking for the manager-set student banner.
//
// The banner's `updated_at` from the server acts as its version. We store the
// version a student last dismissed in localStorage; the banner shows whenever
// there is text and the current version differs from the dismissed one. A
// manager editing the banner produces a new version, so it re-shows for everyone.

const DISMISSED_KEY = 'mira:banner-dismissed-version';

export type Banner = { text: string; updated_at: string };

export function shouldShowBanner(banner: Banner | null): boolean {
  if (!banner || !banner.text || !banner.text.trim()) return false;
  return localStorage.getItem(DISMISSED_KEY) !== banner.updated_at;
}

export function dismissBanner(banner: Banner): void {
  localStorage.setItem(DISMISSED_KEY, banner.updated_at);
}

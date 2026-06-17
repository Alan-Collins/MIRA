import { useEffect, useState } from 'react';
import { authedFetch } from '../lib/auth';
import { type Banner, dismissBanner, shouldShowBanner } from '../lib/banner';

/**
 * Warning banner set by a manager and shown on the student home page until the
 * student dismisses it (the x). Dismissal is tracked client-side per banner
 * version, so a manager editing the banner re-shows it for everyone.
 */
export function StudentBanner() {
  const [banner, setBanner] = useState<Banner | null>(null);
  const [dismissed, setDismissed] = useState(false);

  useEffect(() => {
    authedFetch('/banner')
      .then((r) => r.json())
      .then((data: Banner) => setBanner(data))
      .catch(() => {
        // No banner on error; fail silently.
      });
  }, []);

  if (dismissed || !shouldShowBanner(banner)) return null;

  function handleDismiss() {
    if (banner) dismissBanner(banner);
    setDismissed(true);
  }

  return (
    <div className="student-banner" role="alert">
      <span className="student-banner__text">{banner!.text}</span>
      <button
        type="button"
        className="student-banner__close"
        aria-label="Dismiss banner"
        onClick={handleDismiss}
      >
        ×
      </button>
    </div>
  );
}

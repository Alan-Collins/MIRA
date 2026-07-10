import type { ReactElement } from 'react';

// Placeholder for the animated mentor-chat tour session. The real
// implementation (conversation sidebar + solo chat panel + scripted playback,
// design §2/§4) lands in session 07. Minimal and self-contained: no fetches, no
// WebSocket, preserving the zero-network guarantee (design §7).
export function TourMentorView(): ReactElement {
  return (
    <div data-testid="tour-mentor-view" className="tour-placeholder">
      Mentor tour (coming soon)
    </div>
  );
}

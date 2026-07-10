import type { ReactElement } from 'react';

// Placeholder for the animated pair-coding tour session. The real
// implementation (three-panel recomposition + scripted playback, design §2/§4)
// lands in session 06. It stays intentionally minimal and self-contained: no
// fetches, no WebSocket, so the zero-network guarantee (design §7) holds even
// while it is a stub.
export function TourPairCodingView(): ReactElement {
  return (
    <div data-testid="tour-pair-coding-view" className="tour-placeholder">
      Pair-coding tour (coming soon)
    </div>
  );
}

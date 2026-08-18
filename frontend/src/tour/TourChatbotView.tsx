import { useEffect, type ReactElement } from 'react';
import { MessageList } from '../components/chat/MessageList';
import { useChatHistory } from '../hooks/useChatHistory';
import { useTour } from './TourController';
import { useTourScript } from './useTourScript';
import { isStepAfter } from './steps';
import { WHY_MIRA_SCRIPT, WHY_MIRA_ASSISTANT_NAME } from './whyMiraScript';

/**
 * The Why-use-MIRA prologue's "generic chatbot" scene: a chat-only view styled
 * to read as an AI chatbot *outside* MIRA (no exercise panels, no MIRA chrome,
 * no playback transport). It drives `WHY_MIRA_SCRIPT` through the shared tour
 * player — the student's question, a thinking beat, then the complete answer
 * landing at once. It mounts no WebSocket and makes no fetches, so the tour's
 * zero-network guarantee holds.
 *
 * Playback holds until the tour reaches the `why-chatbot` step (the claim modal
 * shows over this route first), then starts itself: with no visible controls, a
 * self-running conversation is what keeps the chatbot illusion intact. It never
 * advances the tour itself — the answer stays uncovered until the visitor clicks
 * the controller's Proceed chip — and the transcript holds its scroll position
 * so the landing answer doesn't yank the view off the prompt above it.
 */
export function TourChatbotView(): ReactElement {
  const { stepId, runId } = useTour();
  const { entries, appendUser, appendPeerDelta, endPeerStream, appendSystem, clear } =
    useChatHistory({ peerLabel: WHY_MIRA_ASSISTANT_NAME });

  const active = stepId === 'why-chatbot';

  const player = useTourScript(
    WHY_MIRA_SCRIPT,
    { appendUser, appendPeerDelta, endPeerStream, appendSystem, reset: clear },
    // Every other step on this route (the two reflection modals, and the floating welcome modal
    // the prologue chains into) sits over the finished scene, so a rewind restores the answer
    // rather than emptying the transcript the modal is talking about.
    { start: active, settled: isStepAfter(stepId, 'why-chatbot'), runId },
  );

  // Auto-play whenever the step is live and the script hasn't finished. play()
  // is idempotent (a pending tick is never double-scheduled), so re-running on
  // every render is safe and self-heals a cleared timer.
  useEffect(() => {
    if (active && !player.done) player.play();
  });

  return (
    <div className="chatbot-view">
      <header className="chatbot-header">
        <span className="chatbot-wordmark">◆ Assistant</span>
        <span className="chatbot-tagline">a typical AI chatbot</span>
      </header>
      <div className="chatbot-transcript">
        <MessageList entries={entries} holdScroll />
      </div>
      {/* Decorative only: the scripted scene never accepts input. */}
      <div className="chatbot-input-bar" aria-hidden="true">
        <span className="chatbot-input-hint">Message Assistant…</span>
      </div>
    </div>
  );
}

export default TourChatbotView;

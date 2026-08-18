import { useState, type ReactElement } from 'react';
import { TopBar } from '../components/TopBar';
import { ChatPanel } from '../components/chat/ChatPanel';
import { PanelToggle } from '../components/PanelToggle';
import { ConversationSidebar } from '../components/mentor/ConversationSidebar';
import { useChatHistory } from '../hooks/useChatHistory';
import { useIsPhone } from '../hooks/useIsPhone';
import { navigate } from '../lib/navigate';
import { useTour } from './TourController';
import { useTourScript } from './useTourScript';
import { TourPlaybackBar } from './TourPlaybackBar';
import { isStepAfter } from './steps';
import { MENTOR_SCRIPT } from './scripts';
import { TOUR_CONVERSATIONS } from './demoData';

// The active (relevant) canned conversation — "Comparing DNA sequences", the one whose exercise the
// mentor is about to review. Selecting it renders the chat pane rather than the splash.
const ACTIVE_CONV_ID = 'tour-conv-4';

const noop = () => {};

/**
 * The animated mentor-chat tour session (design §2 strategy 2, §4 beats). It recomposes the *real*
 * presentational parts of `MentorStandaloneView` — the `ConversationSidebar` (canned history, no-op
 * callbacks) and a solo `ChatPanel` with its input hidden — and drives one chat transcript from
 * `MENTOR_SCRIPT` via `useTourScript`. It mounts **no** WebSocket and makes **no** fetches, so the
 * tour's zero-network guarantee (design §7) holds.
 *
 * The script closes the loop the pair-coding exercise opened: the mentor looks up the session (a
 * real `list_student_exercises` tool-notice pill), diagnoses the ambiguous-base (`N`) misconception
 * Socratically, then builds a targeted practice exercise (a real `create_exercise` pill) and posts
 * a clickable `#/exercise/<id>` link — decorative/inert in the tour. On completion (naturally or via
 * Skip) it calls `advance()` to move the tour on to the "leave the mentor" highlight step.
 */
export function TourMentorView(): ReactElement {
  const { advance, stepId, runId } = useTour();
  const history = useChatHistory({ peerLabel: 'Mentor' });
  const { entries, appendUser, appendPeerDelta, endPeerStream, appendSystem, clear } = history;

  const player = useTourScript(MENTOR_SCRIPT, {
    appendUser,
    appendPeerDelta,
    endPeerStream,
    // Tour system messages are all tool-use pills: mark them pending so the typing indicator
    // stays visible between the pill and the AI's reply.
    appendSystem: (text) => appendSystem(text, undefined, true),
    reset: clear,
    onDone: advance,
    // The script plays on the `mentor-playback` step and is shown complete on the one after it
    // (`leave-mentor`, reachable by stepping back from the finale). Gating on the step rather than
    // on mount is what stops a stepped-back visitor re-watching the whole conversation and being
    // handed forward again by its completion.
  }, {
    start: stepId === 'mentor-playback',
    settled: isStepAfter(stepId, 'mentor-playback'),
    autoPlay: true,
    runId,
  });

  // On phones the conversation list and the chat stack into one panel switched by
  // a top toggle (as in the real MentorStandaloneView). Default to the chat, where
  // the scripted playback runs; the toggle is tour-UI so the guard permits it.
  const isPhone = useIsPhone();
  const [activePanel, setActivePanel] = useState<'history' | 'chat'>('chat');
  const bodyPhoneClass = !isPhone
    ? ''
    : activePanel === 'history'
      ? ' phone-show-history'
      : ' phone-show-chat';

  return (
    <div className="mentor-standalone-view">
      <TopBar logoLabel="MIRA Mentor" onLeave={() => navigate('user-home')} />
      {isPhone && (
        <div className="phone-panel-bar" data-tour-ui="">
          <PanelToggle
            options={[
              { key: 'history', label: 'History' },
              { key: 'chat', label: 'Chat' },
            ]}
            value={activePanel}
            onChange={setActivePanel}
          />
        </div>
      )}
      <div className={`mentor-standalone-body${bodyPhoneClass}`}>
        <ConversationSidebar
          conversations={TOUR_CONVERSATIONS}
          activeConvId={ACTIVE_CONV_ID}
          onSelect={noop}
          onNew={noop}
          onRename={noop}
        />
        <div className="mentor-standalone-chat">
          {/* `tour-chat` collapses the input row (tour.css); onSend and onExerciseLaunch are inert
              no-ops — the latter intercepts the practice link so it never navigates. */}
          <ChatPanel
            convId={ACTIVE_CONV_ID}
            entries={entries}
            onSend={noop}
            onExerciseLaunch={noop}
            className="tour-chat"
            solo
            stickToBottom
          />
        </div>
      </div>
      <TourPlaybackBar player={player} />
    </div>
  );
}

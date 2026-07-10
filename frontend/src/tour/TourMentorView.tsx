import { type ReactElement } from 'react';
import { TopBar } from '../components/TopBar';
import { ChatPanel } from '../components/chat/ChatPanel';
import { ConversationSidebar } from '../components/mentor/ConversationSidebar';
import { useChatHistory } from '../hooks/useChatHistory';
import { navigate } from '../lib/navigate';
import { useTour } from './TourController';
import { useTourScript, type TourScriptController } from './useTourScript';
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
  const { advance } = useTour();
  const history = useChatHistory({ peerLabel: 'Mentor' });
  const { entries, appendUser, appendPeerDelta, endPeerStream, appendSystem } = history;

  const player = useTourScript(MENTOR_SCRIPT, {
    appendUser,
    appendPeerDelta,
    endPeerStream,
    appendSystem,
    onDone: advance,
  });

  return (
    <div className="mentor-standalone-view">
      <TopBar logoLabel="MIRA Mentor" onLeave={() => navigate('user-home')} />
      <div className="mentor-standalone-body">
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

/** Floating Pause / Skip-to-end control for the scripted playback. Clickable by construction — the
 *  surrounding view is otherwise inert, so this is the only interactive surface during a playback
 *  step. Disappears once the script has finished. */
function TourPlaybackBar({ player }: { player: TourScriptController }): ReactElement | null {
  if (player.done) return null;
  return (
    <div className="tour-playback-bar" data-tour-ui="">
      <button
        type="button"
        className="btn-secondary"
        onClick={() => (player.playing ? player.pause() : player.resume())}
      >
        {player.playing ? 'Pause' : 'Resume'}
      </button>
      <button type="button" className="btn-secondary" onClick={player.skipToEnd}>
        Skip to end
      </button>
    </div>
  );
}

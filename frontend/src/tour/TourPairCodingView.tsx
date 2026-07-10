import { useState, type ReactElement } from 'react';
import { TopBar } from '../components/TopBar';
import { EditableCodePanel } from '../components/code/EditableCodePanel';
import { TerminalPanel } from '../components/terminal/TerminalPanel';
import { ChatPanel } from '../components/chat/ChatPanel';
import { useChatHistory } from '../hooks/useChatHistory';
import type { TerminalLine } from '../lib/protocol';
import { navigate } from '../lib/navigate';
import { useTour } from './TourController';
import { useTourScript, type TourScriptController } from './useTourScript';
import { PAIR_CODING_SCRIPT, PAIR_STARTER_CODE } from './scripts';

/**
 * The animated pair-coding tour session (design §2 strategy 2, §4 beats). It recomposes the *real*
 * presentational panels of `PairCodingView` — read-only editor, terminal, solo chat with its input
 * hidden — and drives them from `PAIR_CODING_SCRIPT` via `useTourScript`. It mounts **no**
 * WebSocket and makes **no** fetches, so the tour's zero-network guarantee (design §7) holds.
 *
 * The script plays the DNA mismatch-counting exercise where the student nails the basic loop but
 * leaves the ambiguous-base (`N`) case unresolved — seeding the misconception the mentor chat later
 * resolves. On completion (naturally or via Skip) it calls `advance()` to move the tour on to the
 * "leave the exercise" highlight step.
 */
export function TourPairCodingView(): ReactElement {
  const { advance } = useTour();
  const history = useChatHistory({ peerLabel: 'Pair Coder' });
  const [code, setCode] = useState(PAIR_STARTER_CODE);
  const [termLines, setTermLines] = useState<TerminalLine[]>([]);

  const { entries, appendUser, appendPeerDelta, endPeerStream, appendSystem } = history;

  const player = useTourScript(PAIR_CODING_SCRIPT, {
    appendUser,
    appendPeerDelta,
    endPeerStream,
    appendSystem,
    setCode,
    setTermLines,
    onDone: advance,
  });

  return (
    <>
      <TopBar
        logoLabel="MIRA"
        logoSuffix="- Mentored Interactive Roleplay Assistant"
        onLeave={() => navigate('user-home')}
      />
      <div className="main">
        <div className="left-col" style={{ width: '52%' }}>
          {/* Read-only: the driver never lets the student type here mid-playback, and the animated
              script owns the buffer. onChange is inert. */}
          <EditableCodePanel language="python" value={code} onChange={() => {}} readOnly />
          <TerminalPanel lines={termLines} lastRunAt={null} style={{ height: 180 }} />
        </div>
        {/* `tour-chat` hides the input row (tour.css); onSend is a no-op safety net. */}
        <ChatPanel convId="" entries={entries} onSend={() => {}} className="tour-chat" />
      </div>
      <TourPlaybackBar player={player} />
    </>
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

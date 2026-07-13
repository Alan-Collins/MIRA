import { useCallback, useEffect, useState, type ReactElement } from 'react';
import { TopBar } from '../components/TopBar';
import { EditableCodePanel } from '../components/code/EditableCodePanel';
import { TerminalPanel } from '../components/terminal/TerminalPanel';
import { ChatPanel } from '../components/chat/ChatPanel';
import { PanelToggle } from '../components/PanelToggle';
import { useChatHistory } from '../hooks/useChatHistory';
import { useIsPhone } from '../hooks/useIsPhone';
import type { TerminalLine } from '../lib/protocol';
import { navigate } from '../lib/navigate';
import { useTour } from './TourController';
import { useTourScript } from './useTourScript';
import { TourPlaybackBar } from './TourPlaybackBar';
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
  const { advance, stepId } = useTour();
  const history = useChatHistory({ peerLabel: 'Pair Coder' });
  const [code, setCode] = useState(PAIR_STARTER_CODE);
  const [termLines, setTermLines] = useState<TerminalLine[]>([]);

  const { entries, appendUser, appendPeerDelta, endPeerStream, appendSystem, clear } = history;

  // Return every panel to its pristine state so a step-back can rebuild the beats from scratch.
  const reset = useCallback(() => {
    clear();
    setCode(PAIR_STARTER_CODE);
    setTermLines([]);
  }, [clear]);

  // The view mounts as soon as the tour reaches this route, but the earlier
  // steps (exercise brief + the three interface-highlight modals) all share it.
  // Hold the scripted conversation until the dedicated playback step so it never
  // runs behind those still-open modals.
  const active = stepId === 'exercise-playback';

  // On phones the three panels stack into one, switched by a top toggle (as in
  // the real PairCodingView). Auto-select the panel the current step describes so
  // its highlight ring always lands on a visible panel; the visitor can still
  // switch freely via the toggle (which is tour-UI, so the guard permits it).
  const isPhone = useIsPhone();
  const [activePanel, setActivePanel] = useState<'chat' | 'code' | 'terminal'>('chat');
  useEffect(() => {
    if (stepId === 'pair-ui-code') setActivePanel('code');
    else if (stepId === 'pair-ui-terminal') setActivePanel('terminal');
    else if (stepId === 'pair-ui-chat' || stepId === 'exercise-playback') setActivePanel('chat');
  }, [stepId]);

  const phoneHide = (panel: 'chat' | 'code' | 'terminal') =>
    isPhone && activePanel !== panel ? ' tour-hidden' : '';

  const player = useTourScript(
    PAIR_CODING_SCRIPT,
    {
      appendUser,
      appendPeerDelta,
      endPeerStream,
      // Tour system messages are all tool-use pills: mark them pending so the typing indicator
      // stays visible between the pill and the AI's reply.
      appendSystem: (text) => appendSystem(text, undefined, true),
      setCode,
      setTermLines,
      reset,
      onDone: advance,
    },
    { start: active },
  );

  return (
    <>
      <TopBar
        logoLabel="MIRA"
        logoSuffix="- Mentored Interactive Roleplay Assistant"
        onLeave={() => navigate('user-home')}
      />
      {isPhone && (
        <div className="phone-panel-bar" data-tour-ui="">
          <PanelToggle
            options={[
              { key: 'chat', label: 'Chat' },
              { key: 'code', label: 'Code' },
              { key: 'terminal', label: 'Terminal' },
            ]}
            value={activePanel}
            onChange={setActivePanel}
          />
        </div>
      )}
      <div className="main">
        <div
          className={`left-col${isPhone && activePanel === 'chat' ? ' hidden' : ''}`}
          style={{ width: '52%' }}
        >
          {/* Read-only: the driver never lets the student type here mid-playback, and the animated
              script owns the buffer. onChange is inert. The `tour-anchor` wrappers give the
              interface-highlight steps a stable `data-tour-id` to spotlight without disturbing the
              panels' own flex layout. `tour-hidden` collapses the off-panel wrappers on phones. */}
          <div className={`tour-anchor tour-anchor--grow${phoneHide('code')}`} data-tour-id="pair-code">
            <EditableCodePanel language="python" value={code} onChange={() => {}} readOnly />
          </div>
          <div
            className={`tour-anchor${isPhone && activePanel === 'terminal' ? ' tour-anchor--grow' : ''}${phoneHide('terminal')}`}
            data-tour-id="pair-terminal"
          >
            <TerminalPanel
              lines={termLines}
              lastRunAt={null}
              style={{ height: isPhone && activePanel === 'terminal' ? '100%' : 180 }}
            />
          </div>
        </div>
        {/* `tour-chat` hides the input row (tour.css); onSend is a no-op safety net. */}
        <div className={`tour-anchor tour-anchor--grow${phoneHide('chat')}`} data-tour-id="pair-chat">
          <ChatPanel convId="" entries={entries} onSend={() => {}} className="tour-chat" stickToBottom />
        </div>
      </div>
      {active && <TourPlaybackBar player={player} />}
    </>
  );
}

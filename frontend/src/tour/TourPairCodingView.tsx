import { useCallback, useEffect, useRef, useState, type ReactElement } from 'react';
import { TopBar } from '../components/TopBar';
import { EditableCodePanel } from '../components/code/EditableCodePanel';
import { DiffView } from '../components/code/DiffView';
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
import { isStepAfter } from './steps';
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
  const { advance, stepId, runId } = useTour();
  const history = useChatHistory({ peerLabel: 'Pair Coder' });
  const [code, setCode] = useState(PAIR_STARTER_CODE);
  const [termLines, setTermLines] = useState<TerminalLine[]>([]);

  // The diff comparator: the code as it stood *before* the current edit began. It advances to the
  // latest completed version each time a new edit starts (see the `setCode` sink), so the diff
  // shows only what this edit changed — not everything since the empty starter. Refs mirror the two
  // values so the script's sink closures read fresh state without re-subscribing the player.
  const [codeBase, setCodeBase] = useState(PAIR_STARTER_CODE);
  const codeRef = useRef(PAIR_STARTER_CODE);
  // Whether the previous scripted sink call was itself a code edit. A run of consecutive `setCode`
  // ticks is the line-by-line typing of one edit; the first `setCode` after any *other* sink
  // activity marks the start of a new edit, the moment to freeze the previous code as the baseline.
  const lastSinkWasCodeRef = useRef(false);

  const { entries, appendUser, appendPeerDelta, endPeerStream, appendSystem, clear } = history;

  // Return every panel to its pristine state so a step-back can rebuild the beats from scratch.
  const reset = useCallback(() => {
    clear();
    setCode(PAIR_STARTER_CODE);
    codeRef.current = PAIR_STARTER_CODE;
    setCodeBase(PAIR_STARTER_CODE);
    lastSinkWasCodeRef.current = false;
    setTermLines([]);
  }, [clear]);

  // The view mounts as soon as the tour reaches this route, but the earlier
  // steps (exercise brief + the three interface-highlight modals) all share it.
  // Hold the scripted conversation until the dedicated playback step so it never
  // runs behind those still-open modals.
  const active = stepId === 'exercise-playback';
  // The tour can come *back* to the step after the playback (the "leave the exercise" highlight),
  // remounting this view. Mount it as the visitor left it — solution written, tests run, chat
  // complete — rather than as a pristine exercise the step's copy no longer describes.
  const settled = isStepAfter(stepId, 'exercise-playback');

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

  // The code panel defaults to a live editor view (the typing animation reads
  // best there); the visitor can flip to a diff of the current edit against the
  // previous version (`codeBase`). Falls back to source whenever there is nothing
  // to diff (e.g. stepping playback back to the beginning) so an empty diff is
  // never shown.
  const [codeMode, setCodeMode] = useState<'source' | 'diff'>('source');
  const hasDiff = code !== codeBase;
  // When the code matches the baseline there is no diff to show — fall back to
  // source during render (React's recommended alternative to a setState effect).
  if (!hasDiff && codeMode !== 'source') setCodeMode('source');

  // On phones a beat only touches one panel; the desktop layout shows all three at
  // once, but here we follow the action so "step forward" always reveals what just
  // changed (a code edit, terminal output, or a new chat turn) rather than leaving
  // the visitor on a panel where nothing appears to happen.
  const focusPanel = (panel: 'chat' | 'code' | 'terminal') => {
    if (isPhone) setActivePanel(panel);
  };

  const player = useTourScript(
    PAIR_CODING_SCRIPT,
    {
      appendUser: (text) => {
        lastSinkWasCodeRef.current = false;
        focusPanel('chat');
        appendUser(text);
      },
      appendPeerDelta: (sender, delta) => {
        lastSinkWasCodeRef.current = false;
        focusPanel('chat');
        appendPeerDelta(sender, delta);
      },
      endPeerStream: (ts) => {
        lastSinkWasCodeRef.current = false;
        endPeerStream(ts);
      },
      // Tour system messages are all tool-use pills: mark them pending so the typing indicator
      // stays visible between the pill and the AI's reply.
      appendSystem: (text) => {
        lastSinkWasCodeRef.current = false;
        focusPanel('chat');
        appendSystem(text, undefined, true);
      },
      setCode: (next) => {
        focusPanel('code');
        // First edit-tick after any non-code activity: freeze the current code as the diff
        // baseline so this edit diffs against the previous completed version, not the starter.
        if (!lastSinkWasCodeRef.current) setCodeBase(codeRef.current);
        lastSinkWasCodeRef.current = true;
        codeRef.current = next;
        setCode(next);
      },
      setTermLines: (updater) => {
        lastSinkWasCodeRef.current = false;
        focusPanel('terminal');
        setTermLines(updater);
      },
      reset,
      onDone: advance,
    },
    { start: active, settled, autoPlay: true, runId },
  );

  const codeToggle = hasDiff ? (
    <div className="mode-toggle" data-tour-ui="">
      <button
        type="button"
        className={`mode-btn ${codeMode === 'source' ? 'active' : ''}`}
        onClick={() => setCodeMode('source')}
      >
        Source
      </button>
      <button
        type="button"
        className={`mode-btn ${codeMode === 'diff' ? 'active' : ''}`}
        onClick={() => setCodeMode('diff')}
      >
        Diff
      </button>
    </div>
  ) : null;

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
            {codeMode === 'source' ? (
              <EditableCodePanel
                language="python"
                value={code}
                onChange={() => {}}
                readOnly
                headerActions={codeToggle}
              />
            ) : (
              <div className="code-panel">
                <div className="panel-header">
                  <span className="panel-title">Code</span>
                  {codeToggle}
                </div>
                <div className="readonly-notice">Changes from the previous version</div>
                <div className="code-scroll">
                  <DiffView oldContent={codeBase} newContent={code} language="python" />
                </div>
              </div>
            )}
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

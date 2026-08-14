import { useCallback, useEffect, useRef, useState } from 'react';
import type { Language, ServerMessage, TerminalLine as TerminalLineData } from '../lib/protocol';
import { useWebSocket } from '../hooks/useWebSocket';
import { getUsername } from '../lib/auth';
import { getOrCreatePlaygroundConvId } from '../lib/convId';
import { navigate } from '../lib/navigate';
import { TopBar } from '../components/TopBar';
import { EditableCodePanel } from '../components/code/EditableCodePanel';
import { TerminalPanel } from '../components/terminal/TerminalPanel';
import { ResizeHandle } from '../components/ResizeHandle';
import { Tooltip } from '../components/Tooltip';
import { fetchSelectableImages, type RunnerImageSummary } from '../lib/runnerImages';
import { PlaygroundSandboxPanel } from '../components/PlaygroundSandboxPanel';
import { useRunGate } from '../hooks/useRunGate';

const WS_URL = import.meta.env.VITE_WS_URL ?? `${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/ws`;

// Languages the Docker runner can interpret (see execution/docker_runner.py).
const RUNNABLE_LANGUAGES: { value: Language; label: string }[] = [
  { value: 'python', label: 'Python' },
  { value: 'bash', label: 'Bash' },
];

/**
 * Manager-only code playground: a pair-coding-style editor + terminal with no
 * chat and no LLM. Managers use it to confirm the Docker execution environment
 * works and to experiment freely. Code runs in the same sandboxed container as
 * every other code execution in MIRA.
 *
 * With no exercise to inherit from, the image is chosen here — which makes this
 * the fastest way to sanity-check a freshly built image. The backend validates
 * the slug against the image table, so nothing arbitrary can reach Docker.
 *
 * The right-hand pane supplies the other two things an exercise would have
 * brought: the sandbox setup script and the mounted data files, so an exercise
 * built on either can be worked out here rather than by saving one and running
 * a test session. The script rides along with each run (there is nothing to
 * save); the files live server-side, since they are bytes to mount.
 */
export function CodePlaygroundView() {
  const [convId, setConvId] = useState('');
  const [images, setImages] = useState<RunnerImageSummary[]>([]);
  const [imageSlug, setImageSlug] = useState('');
  const [codeValue, setCodeValue] = useState('');
  const [codeLanguage, setCodeLanguage] = useState<Language>('python');
  const [termLines, setTermLines] = useState<TerminalLineData[]>([]);
  const [lastRunAt, setLastRunAt] = useState<string | null>(null);

  // The setup script is client-owned, like the editor buffer beside it: nothing
  // in the playground round-trips to the server until a run, and the one
  // server-side per-user store MIRA has (user_ui_state) caps values at 200
  // characters by design.
  const [beforeScript, setBeforeScript] = useState(
    () => localStorage.getItem('mira_playground_before_script') ?? ''
  );
  // Blank means "the deployment default", as on the exercise form — so the
  // playground can also show what a run costs *at* the default.
  const [memLimitMb, setMemLimitMb] = useState(
    () => localStorage.getItem('mira_playground_mem_limit_mb') ?? ''
  );
  const [timeoutS, setTimeoutS] = useState(
    () => localStorage.getItem('mira_playground_timeout_s') ?? ''
  );

  const [termHeight, setTermHeight] = useState(() =>
    Number(localStorage.getItem('mira_playground_term_px')) || 220
  );
  const startTermHeightRef = useRef(termHeight);

  const [sideWidth, setSideWidth] = useState(() =>
    Number(localStorage.getItem('mira_playground_side_px')) || 340
  );
  const startSideWidthRef = useRef(sideWidth);

  const handleVerticalResize = (delta: number) => {
    const newH = Math.max(80, Math.min(window.innerHeight * 0.6, startTermHeightRef.current - delta));
    setTermHeight(newH);
    localStorage.setItem('mira_playground_term_px', String(newH));
  };

  const handleHorizontalResize = (delta: number) => {
    const newW = Math.max(240, Math.min(window.innerWidth * 0.6, startSideWidthRef.current - delta));
    setSideWidth(newW);
    localStorage.setItem('mira_playground_side_px', String(newW));
  };

  const updateBeforeScript = (value: string) => {
    setBeforeScript(value);
    localStorage.setItem('mira_playground_before_script', value);
  };

  const updateMemLimit = (value: string) => {
    setMemLimitMb(value);
    localStorage.setItem('mira_playground_mem_limit_mb', value);
  };

  const updateTimeout = (value: string) => {
    setTimeoutS(value);
    localStorage.setItem('mira_playground_timeout_s', value);
  };

  // Resolve (or reuse) this manager's playground conversation on mount.
  useEffect(() => {
    let cancelled = false;
    getOrCreatePlaygroundConvId().then((id) => {
      if (!cancelled) setConvId(id);
    });
    return () => { cancelled = true; };
  }, []);

  // Which sandbox images this deployment can run in. Best-effort: the
  // playground's job is to prove the sandbox works, so a failed fetch leaves the
  // picker empty rather than blocking the Run button.
  useEffect(() => {
    let cancelled = false;
    fetchSelectableImages()
      .then((list) => { if (!cancelled) setImages(list); })
      .catch(() => { /* picker stays on the default image */ });
    return () => { cancelled = true; };
  }, []);

  // Running is not a message to the persona; the Run button gates on the
  // run already in flight rather than on the conversation's rate limit.
  const { runInFlight, noteRunStarted, noteRunFinished } = useRunGate();

  const handleServerMessage = useCallback((msg: ServerMessage) => {
    switch (msg.type) {
      case 'terminal_output':
        noteRunFinished();
        setTermLines((prev) => [...prev, ...msg.lines]);
        setLastRunAt(new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }));
        break;
      case 'terminal_clear':
        setTermLines([]);
        setLastRunAt(null);
        break;
      // A run that fails (a broken image, a busy runner) or is throttled answers
      // with a notice and no terminal output. The playground shows neither, but
      // the Run button still has to come back.
      case 'system':
      case 'rate_limited':
        noteRunFinished();
        break;
      // The server echoes a code_update after each run; the editor already holds
      // the code the manager typed, so it is intentionally ignored here.
    }
  }, [noteRunFinished]);

  const { status, send, onOpen } = useWebSocket(WS_URL, handleServerMessage);

  const convIdRef = useRef(convId);
  useEffect(() => { convIdRef.current = convId; });
  useEffect(() => {
    if (!convId) return;
    return onOpen(() => send({
      type: 'join',
      conv_id: convIdRef.current,
      is_popup: false,
      user_id: getUsername(),
    }));
  }, [onOpen, convId, send]);

  const handleRunCode = () => {
    if (!convId || !codeValue.trim() || runInFlight) return;
    noteRunStarted();
    send({
      type: 'run_code',
      conv_id: convId,
      code: {
        language: codeLanguage,
        content: codeValue,
        args: '',
        // Omitted for the default image so the backend's own default applies.
        ...(imageSlug ? { image_slug: imageSlug } : {}),
        // Likewise omitted when blank: no setup step at all beats an empty one,
        // which the runner would still stage and source.
        ...(beforeScript.trim() ? { before_script: beforeScript } : {}),
        // Same convention again: blank leaves the deployment default in force.
        ...(Number(memLimitMb) ? { mem_limit_mb: Number(memLimitMb) } : {}),
        ...(Number(timeoutS) ? { timeout_s: Number(timeoutS) } : {}),
      },
    });
  };

  return (
    <div className="playground-view">
      <TopBar
        logoLabel="MIRA"
        logoSuffix="- Code Playground"
        status={status}
        onLeave={() => navigate('manager-home')}
      >
        <label className="playground-lang">
          <span>Language</span>
          <select
            aria-label="Language"
            value={codeLanguage}
            onChange={(e) => setCodeLanguage(e.target.value as Language)}
          >
            {RUNNABLE_LANGUAGES.map((l) => (
              <option key={l.value} value={l.value}>{l.label}</option>
            ))}
          </select>
        </label>
        {images.length > 1 && (
          <label className="playground-lang">
            <span>Image</span>
            <select
              aria-label="Runner image"
              value={imageSlug}
              onChange={(e) => setImageSlug(e.target.value)}
            >
              <option value="">Default</option>
              {images
                .filter((image) => !image.is_builtin)
                .map((image) => (
                  <option key={image.id} value={image.slug}>{image.title}</option>
                ))}
            </select>
          </label>
        )}
        <Tooltip text="Run the code in a sandboxed container." placement="below">
          <button className="btn-primary" onClick={handleRunCode} disabled={!convId || runInFlight}>Run</button>
        </Tooltip>
        <div style={{ flex: 1 }} />
      </TopBar>
      <div className="playground-main">
        <div className="playground-workspace">
          <EditableCodePanel
            language={codeLanguage}
            value={codeValue}
            onChange={setCodeValue}
          />
          <ResizeHandle
            direction="vertical"
            onDragStart={() => { startTermHeightRef.current = termHeight; }}
            onResize={handleVerticalResize}
          />
          <TerminalPanel
            lines={termLines}
            lastRunAt={lastRunAt}
            onClear={() => { setTermLines([]); setLastRunAt(null); }}
            style={{ height: termHeight }}
          />
        </div>
        <ResizeHandle
          direction="horizontal"
          onDragStart={() => { startSideWidthRef.current = sideWidth; }}
          onResize={handleHorizontalResize}
        />
        <div className="playground-side" style={{ width: sideWidth }}>
          <PlaygroundSandboxPanel
            beforeScript={beforeScript}
            onBeforeScriptChange={updateBeforeScript}
            memLimitMb={memLimitMb}
            onMemLimitChange={updateMemLimit}
            timeoutS={timeoutS}
            onTimeoutChange={updateTimeout}
          />
        </div>
      </div>
    </div>
  );
}

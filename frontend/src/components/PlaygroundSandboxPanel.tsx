import { useCallback, useEffect, useRef, useState } from 'react';
import { CodeField } from './code/CodeField';
import { HelpIcon } from './HelpIcon';
import { formatBytes } from './exerciseDataFiles';
import {
  deletePlaygroundFile,
  fetchPlaygroundFiles,
  loadPlaygroundFromExercise,
  uploadPlaygroundFile,
  type PlaygroundFile,
} from '../lib/playgroundFiles';
import { authedFetch, getToken } from '../lib/auth';

/** Kinds a setup script or data files can come from, in the exercise form's order. */
const EXERCISE_KINDS: { kind: string; label: string }[] = [
  { kind: 'ta_office_hours', label: 'TA Office Hours' },
  { kind: 'pair_coding', label: 'Pair Coding' },
  { kind: 'broken_code', label: 'Broken Code' },
  { kind: 'predict_run', label: 'Predict & Run' },
  { kind: 'ai_assisted_dev', label: 'AI-Assisted Dev' },
];

interface ExerciseOption {
  id: number;
  title: string;
}

/**
 * The playground's right-hand pane: the sandbox setup script and the files
 * mounted into the working directory — the two things an exercise supplies that
 * the playground otherwise cannot, and the reason experimenting with a
 * file-backed exercise here used to be impossible.
 *
 * The script is the *editor's* text, sent with each run rather than saved
 * first, exactly as the exercise form's own diagnostics do. The files are
 * server-side (they are bytes to mount), so every change round-trips.
 */
export function PlaygroundSandboxPanel({
  beforeScript,
  onBeforeScriptChange,
  memLimitMb,
  onMemLimitChange,
  timeoutS,
  onTimeoutChange,
}: {
  beforeScript: string;
  onBeforeScriptChange: (value: string) => void;
  /** Blank means "the deployment default" — the same convention as the exercise form. */
  memLimitMb: string;
  onMemLimitChange: (value: string) => void;
  timeoutS: string;
  onTimeoutChange: (value: string) => void;
}) {
  const [files, setFiles] = useState<PlaygroundFile[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const uploadRef = useRef<HTMLInputElement>(null);

  const [pasting, setPasting] = useState(false);
  const [pasteName, setPasteName] = useState('');
  const [pasteBody, setPasteBody] = useState('');

  const [loading, setLoading] = useState(false);
  const [kind, setKind] = useState(EXERCISE_KINDS[1].kind);
  const [exercises, setExercises] = useState<ExerciseOption[]>([]);
  const [exerciseId, setExerciseId] = useState('');

  const reload = useCallback(async () => {
    try {
      setFiles(await fetchPlaygroundFiles());
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not load the mounted files.');
    }
  }, []);

  useEffect(() => { void reload(); }, [reload]);

  // The exercise list is only fetched once the picker is open — the playground's
  // main job needs none of it, and a manager opens this rarely.
  useEffect(() => {
    if (!loading) return;
    let cancelled = false;
    authedFetch(`/exercises?kind=${kind}`, { headers: { Authorization: `Bearer ${getToken()}` } })
      .then((resp) => (resp.ok ? resp.json() : []))
      .then((list) => {
        if (cancelled) return;
        const options = Array.isArray(list) ? list : [];
        setExercises(options);
        setExerciseId(options.length ? String(options[0].id) : '');
      })
      .catch(() => { if (!cancelled) setExercises([]); });
    return () => { cancelled = true; };
  }, [loading, kind]);

  async function withBusy(work: () => Promise<void>) {
    setBusy(true);
    setError(null);
    try {
      await work();
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Something went wrong.');
    } finally {
      setBusy(false);
    }
  }

  async function onUpload(chosen: FileList | null) {
    if (!chosen?.length) return;
    await withBusy(async () => {
      for (const file of Array.from(chosen)) await uploadPlaygroundFile(file);
      await reload();
    });
    // Clear the input so re-picking the same file after an edit still fires.
    if (uploadRef.current) uploadRef.current.value = '';
  }

  async function onCreate() {
    const name = pasteName.trim();
    if (!name) return;
    await withBusy(async () => {
      await uploadPlaygroundFile(new File([pasteBody], name, { type: 'text/plain' }));
      await reload();
      setPasting(false);
      setPasteName('');
      setPasteBody('');
    });
  }

  async function onRemove(filename: string) {
    await withBusy(async () => {
      await deletePlaygroundFile(filename);
      await reload();
    });
  }

  async function onLoadExercise() {
    if (!exerciseId) return;
    // The exercise's script replaces what is in the editor, so say so first.
    if (beforeScript.trim() && !window.confirm('Replace the setup script with this exercise’s?')) {
      return;
    }
    await withBusy(async () => {
      const loaded = await loadPlaygroundFromExercise(Number(exerciseId));
      onBeforeScriptChange(loaded.before_script);
      setFiles(loaded.files);
      setLoading(false);
    });
  }

  return (
    <aside className="playground-sandbox">
      <section className="playground-sandbox__section">
        <h3>
          Sandbox setup script{' '}
          <HelpIcon text="Optional. Runs with bash inside the sandbox before your code on every run, in the same container and the same working directory — so files it creates are there for your code to read, and variables it exports are visible to it. This is the exercise form's 'Sandbox setup script' field: what works here can be pasted straight into an exercise. If it fails, the error is printed in the terminal instead of your code's output." />
        </h3>
        <CodeField
          language="bash"
          value={beforeScript}
          ariaLabel="Sandbox setup script"
          onChange={onBeforeScriptChange}
          placeholder="e.g. mkdir -p data && echo seed > data/in.txt"
        />
      </section>

      <section className="playground-sandbox__section">
        <h3>
          Mounted files{' '}
          <HelpIcon text="Copied into the sandbox working directory on every run, exactly as an exercise's data files are — so your code opens them by bare name. They are yours alone and persist between playground sessions until you remove them." />
        </h3>
        {files.length === 0 ? (
          <p className="playground-sandbox__empty">No files mounted.</p>
        ) : (
          <ul className="playground-sandbox__files">
            {files.map((file) => (
              <li key={file.filename}>
                <code>{file.filename}</code>
                <span className="playground-sandbox__size">{formatBytes(file.size_bytes)}</span>
                <button
                  type="button"
                  className="btn-icon"
                  aria-label={`Remove ${file.filename}`}
                  disabled={busy}
                  onClick={() => void onRemove(file.filename)}
                >
                  ×
                </button>
              </li>
            ))}
          </ul>
        )}

        <label className="playground-sandbox__upload">
          <span>Upload a file</span>
          <input
            ref={uploadRef}
            type="file"
            multiple
            aria-label="Upload a file"
            disabled={busy}
            onChange={(e) => void onUpload(e.target.files)}
          />
        </label>

        <div className="playground-sandbox__actions">
          <button type="button" className="btn-secondary" disabled={busy} onClick={() => setPasting((p) => !p)}>
            New file
          </button>
          <button type="button" className="btn-secondary" disabled={busy} onClick={() => setLoading((l) => !l)}>
            Load from exercise
          </button>
        </div>

        {pasting && (
          <div className="playground-sandbox__form">
            <label>
              <span>File name</span>
              <input
                type="text"
                value={pasteName}
                placeholder="input.txt"
                onChange={(e) => setPasteName(e.target.value)}
              />
            </label>
            <label>
              <span>File contents</span>
              <textarea
                rows={5}
                value={pasteBody}
                onChange={(e) => setPasteBody(e.target.value)}
              />
            </label>
            <button type="button" className="btn-primary" disabled={busy || !pasteName.trim()} onClick={() => void onCreate()}>
              Create
            </button>
          </div>
        )}

        {loading && (
          <div className="playground-sandbox__form">
            <label>
              <span>Kind</span>
              <select value={kind} onChange={(e) => setKind(e.target.value)}>
                {EXERCISE_KINDS.map((k) => (
                  <option key={k.kind} value={k.kind}>{k.label}</option>
                ))}
              </select>
            </label>
            <label>
              <span>Exercise</span>
              <select value={exerciseId} onChange={(e) => setExerciseId(e.target.value)}>
                {exercises.length === 0 && <option value="">No exercises of this kind</option>}
                {exercises.map((ex) => (
                  <option key={ex.id} value={ex.id}>{ex.title}</option>
                ))}
              </select>
            </label>
            <button type="button" className="btn-primary" disabled={busy || !exerciseId} onClick={() => void onLoadExercise()}>
              Load
            </button>
          </div>
        )}

        {error && <p className="playground-sandbox__error">{error}</p>}
      </section>

      <section className="playground-sandbox__section">
        <h3>
          Sandbox limits{' '}
          <HelpIcon text="The memory cap and timeout this run gets, matching the fields on an exercise. Leave blank for the deployment defaults (64 MB, 12 s). Every run prints what it actually used against these, so raising the memory limit until a script stops dying tells you what the exercise should be set to." />
        </h3>
        <div className="playground-sandbox__limits">
          <label>
            <span>Memory limit (MB)</span>
            <input
              type="number" min={64} max={4096}
              value={memLimitMb}
              placeholder="default (64)"
              onChange={(e) => onMemLimitChange(e.target.value)}
            />
          </label>
          <label>
            <span>Timeout (s)</span>
            <input
              type="number" min={1} max={120}
              value={timeoutS}
              placeholder="default (12)"
              onChange={(e) => onTimeoutChange(e.target.value)}
            />
          </label>
        </div>
      </section>
    </aside>
  );
}

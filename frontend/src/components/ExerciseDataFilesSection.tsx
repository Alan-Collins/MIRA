import { useCallback, useEffect, useRef, useState } from 'react';
import { getToken } from '../lib/auth';
import { HelpIcon } from './HelpIcon';
import { formatBytes, MAX_TOTAL_BYTES, type ExerciseDataFile } from './exerciseDataFiles';

/**
 * Manager-only data-file manager for an exercise. Lists the exercise's uploaded
 * files, uploads new ones (streamed as multipart), and deletes them. A copy of
 * each file is mounted into the sandbox's working directory on every run, so
 * students can `open("filename")` directly.
 *
 * `exerciseId` is null while a brand-new exercise is being authored, since an
 * upload needs a row to attach to. Rather than making the manager save a stub
 * exercise and reopen it — which meant writing the setup script and checks
 * against files that were not there yet — the first upload calls
 * `resolveExerciseId` to get one, and the save adopts whatever it holds.
 */
export function ExerciseDataFilesSection({
  exerciseId,
  resolveExerciseId,
  onFilesChanged,
}: {
  exerciseId: number | null;
  /** Mints an id for an exercise that has none yet (a test-draft row). Called at
   *  most once, on the first upload, so merely opening the form creates nothing.
   *  Returns null when one could not be made. */
  resolveExerciseId?: () => Promise<number | null>;
  /** Called after an upload or delete so the derived working-directory listing
   *  beside this section can reload. */
  onFilesChanged?: () => void;
}) {
  const [files, setFiles] = useState<ExerciseDataFile[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);

  // Tracks the id minted by `resolveExerciseId` so a second upload, the reload
  // after the first, and deletes all address the same row.
  const [draftId, setDraftId] = useState<number | null>(null);
  const effectiveId = exerciseId ?? draftId;

  const load = useCallback(async (id: number | null) => {
    // Nothing to list before an id exists, and asking would 404.
    if (id === null) return;
    try {
      const resp = await fetch(`/exercises/${id}/files`, {
        headers: { Authorization: `Bearer ${getToken()}` },
      });
      if (!resp.ok) throw new Error(`Failed to load files (${resp.status})`);
      setFiles(await resp.json());
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to load files');
    }
  }, []);

  useEffect(() => {
    void (async () => {
      await load(effectiveId);
    })();
  }, [load, effectiveId]);

  const total = files.reduce((sum, f) => sum + f.size_bytes, 0);

  async function onUpload(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file) return;
    setBusy(true);
    setError(null);
    try {
      // Deferred to here, not done on mount: opening a form and closing it again
      // must not leave a draft row behind.
      const id = effectiveId ?? (await resolveExerciseId?.()) ?? null;
      if (id === null) {
        throw new Error('Could not attach the file to this exercise yet. Save it and try again.');
      }
      if (id !== effectiveId) setDraftId(id);
      const body = new FormData();
      body.append('file', file);
      // No Content-Type header: the browser sets the multipart boundary itself.
      const resp = await fetch(`/exercises/${id}/files`, {
        method: 'POST',
        headers: { Authorization: `Bearer ${getToken()}` },
        body,
      });
      if (!resp.ok) {
        const detail = await resp.json().catch(() => null);
        throw new Error(detail?.detail || `Upload failed (${resp.status})`);
      }
      await load(id);
      onFilesChanged?.();
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Upload failed');
    } finally {
      setBusy(false);
      if (inputRef.current) inputRef.current.value = '';
    }
  }

  async function onDelete(id: number) {
    setBusy(true);
    setError(null);
    try {
      const resp = await fetch(`/exercises/${effectiveId}/files/${id}`, {
        method: 'DELETE',
        headers: { Authorization: `Bearer ${getToken()}` },
      });
      if (!resp.ok && resp.status !== 204) throw new Error(`Delete failed (${resp.status})`);
      await load(effectiveId);
      onFilesChanged?.();
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Delete failed');
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="data-files-section">
      <span className="label-header">
        Data files
        <HelpIcon text="Optional files mounted into the sandbox on every run of this exercise. They are copied into the working directory, so student code can open them by name (e.g. open('data.csv')). Changes a student makes are discarded after each run. Up to 50 MB total per exercise. You can attach files before the exercise has ever been saved; they are held against a draft and become the exercise's own when you save, so the diagnostics ('Run hidden tests', 'Test run this snippet', 'Test exercise') see them straight away. Cancelling discards them." />
      </span>
      {files.length === 0 ? (
        <p className="data-files-empty">No data files attached.</p>
      ) : (
        <ul className="data-files-list" aria-label="Attached data files">
          {files.map((f) => (
            <li key={f.id}>
              <span className="data-file-name">{f.filename}</span>
              <span className="data-file-size">{formatBytes(f.size_bytes)}</span>
              <button
                type="button"
                className="btn-secondary btn-sm"
                onClick={() => void onDelete(f.id)}
                disabled={busy}
                aria-label={`Delete ${f.filename}`}
              >Delete</button>
            </li>
          ))}
        </ul>
      )}
      <p className="data-files-total">{formatBytes(total)} of {formatBytes(MAX_TOTAL_BYTES)} used</p>
      <input
        ref={inputRef}
        type="file"
        aria-label="Upload data file"
        onChange={onUpload}
        disabled={busy}
      />
      {error && <p className="error-message">{error}</p>}
    </div>
  );
}

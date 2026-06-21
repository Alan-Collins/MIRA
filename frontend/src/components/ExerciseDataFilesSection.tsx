import { useCallback, useEffect, useRef, useState } from 'react';
import { getToken } from '../lib/auth';
import { HelpIcon } from './HelpIcon';

export type ExerciseDataFile = {
  id: number;
  filename: string;
  size_bytes: number;
};

// Keep in sync with backend config.max_exercise_files_bytes (default 50 MB).
const MAX_TOTAL_BYTES = 50 * 1024 * 1024;

export function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

/**
 * Manager-only data-file manager for a saved exercise. Lists the exercise's
 * uploaded files, uploads new ones (streamed as multipart), and deletes them.
 * A copy of each file is mounted into the sandbox's working directory on every
 * run, so students can `open("filename")` directly.
 */
export function ExerciseDataFilesSection({ exerciseId }: { exerciseId: number }) {
  const [files, setFiles] = useState<ExerciseDataFile[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);

  const load = useCallback(async () => {
    try {
      const resp = await fetch(`/exercises/${exerciseId}/files`, {
        headers: { Authorization: `Bearer ${getToken()}` },
      });
      if (!resp.ok) throw new Error(`Failed to load files (${resp.status})`);
      setFiles(await resp.json());
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to load files');
    }
  }, [exerciseId]);

  useEffect(() => {
    void load();
  }, [load]);

  const total = files.reduce((sum, f) => sum + f.size_bytes, 0);

  async function onUpload(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file) return;
    setBusy(true);
    setError(null);
    try {
      const body = new FormData();
      body.append('file', file);
      // No Content-Type header: the browser sets the multipart boundary itself.
      const resp = await fetch(`/exercises/${exerciseId}/files`, {
        method: 'POST',
        headers: { Authorization: `Bearer ${getToken()}` },
        body,
      });
      if (!resp.ok) {
        const detail = await resp.json().catch(() => null);
        throw new Error(detail?.detail || `Upload failed (${resp.status})`);
      }
      await load();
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
      const resp = await fetch(`/exercises/${exerciseId}/files/${id}`, {
        method: 'DELETE',
        headers: { Authorization: `Bearer ${getToken()}` },
      });
      if (!resp.ok && resp.status !== 204) throw new Error(`Delete failed (${resp.status})`);
      await load();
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
        <HelpIcon text="Optional files mounted into the sandbox on every run of this exercise. They are copied into the working directory, so student code can open them by name (e.g. open('data.csv')). Changes a student makes are discarded after each run. Up to 50 MB total per exercise." />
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

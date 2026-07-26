import { useCallback, useEffect, useState } from 'react';
import { getToken } from '../lib/auth';
import { HelpIcon } from './HelpIcon';
import { formatBytes, type SandboxFile, type SandboxListing } from './exerciseDataFiles';

/**
 * Manager-side view of the exercise's sandbox working directory — exactly the
 * list a student sees in their Files panel, so an author can verify it instead
 * of documenting files by hand in the starter code.
 *
 * Entries come from two places: uploaded data files and whatever `before_script`
 * creates. The generated half is only knowable by running the setup script, so
 * the backend caches a derived listing and this section reads it, offering a
 * manual re-probe and a one-line purpose note per file.
 */
export function SandboxFilesSection({
  exerciseId,
  reloadToken = 0,
}: {
  exerciseId: number;
  /** Bump to force a reload — e.g. after a data file is uploaded or deleted. */
  reloadToken?: number;
}) {
  const [listing, setListing] = useState<SandboxListing | null>(null);
  const [notes, setNotes] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const apply = useCallback((data: SandboxListing) => {
    setListing(data);
    setNotes(
      Object.fromEntries((data.files ?? []).map((f: SandboxFile) => [f.name, f.note ?? ''])),
    );
  }, []);

  const load = useCallback(async () => {
    try {
      const resp = await fetch(`/exercises/${exerciseId}/sandbox-files`, {
        headers: { Authorization: `Bearer ${getToken()}` },
      });
      if (!resp.ok) throw new Error(`Failed to load the file listing (${resp.status})`);
      apply(await resp.json());
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to load the file listing');
    }
  }, [exerciseId, apply]);

  useEffect(() => {
    void load();
  }, [load, reloadToken]);

  async function onRefresh() {
    setBusy(true);
    setError(null);
    try {
      const resp = await fetch(`/exercises/${exerciseId}/sandbox-files/refresh`, {
        method: 'POST',
        headers: { Authorization: `Bearer ${getToken()}` },
      });
      if (!resp.ok) throw new Error(`Refresh failed (${resp.status})`);
      apply(await resp.json());
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Refresh failed');
    } finally {
      setBusy(false);
    }
  }

  async function saveNotes(next: Record<string, string>) {
    setError(null);
    try {
      const resp = await fetch(`/exercises/${exerciseId}/sandbox-files/notes`, {
        method: 'PUT',
        headers: {
          Authorization: `Bearer ${getToken()}`,
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({ notes: next }),
      });
      if (!resp.ok) throw new Error(`Saving notes failed (${resp.status})`);
      apply(await resp.json());
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Saving notes failed');
    }
  }

  function onNoteBlur(file: SandboxFile) {
    // Only write when this field actually changed — a stray focus pass should
    // not cost a request.
    if ((notes[file.name] ?? '') === (file.note ?? '')) return;
    void saveNotes(notes);
  }

  const files = listing?.files ?? [];

  return (
    <div className="sandbox-files-section">
      <span className="label-header">
        Working directory
        <HelpIcon text="What the student finds in the sandbox working directory when this exercise runs: the data files you uploaded, plus anything the sandbox setup script creates there. Students see this same list in a Files panel beside the terminal, and the AI persona is told about it too — so you no longer need to describe the files in the starter code or the description. Derived by running your setup script, and refreshed whenever you save the exercise or change its files; use Refresh if a script's output changes on its own." />
      </span>
      {listing?.status === 'unknown' ? (
        <p className="alert alert--warning" role="alert">
          The working directory could not be determined — the sandbox setup script may be
          failing, or the code runner may be unavailable. Students see no Files panel until
          this resolves. Check the script with &quot;Run hidden tests&quot;, then Refresh.
        </p>
      ) : files.length === 0 ? (
        <p className="data-files-empty">Nothing in the working directory yet.</p>
      ) : (
        <ul className="sandbox-files-list" aria-label="Sandbox working directory">
          {files.map((f) => (
            <li key={f.name}>
              <span className="sandbox-file-name">{f.is_dir ? `${f.name}/` : f.name}</span>
              <span className="sandbox-file-size">
                {f.is_dir ? 'folder' : formatBytes(f.size_bytes)}
              </span>
              <span className="sandbox-file-origin">
                {f.uploaded ? 'uploaded' : 'from setup script'}
              </span>
              {f.is_dir ? (
                // A directory takes no note, but the grid still needs its cell
                // so the note fields below stay in their column.
                <span />
              ) : (
                <input
                  type="text"
                  className="sandbox-file-note"
                  aria-label={`Note for ${f.name}`}
                  placeholder="What is this file for? (shown to students)"
                  maxLength={200}
                  value={notes[f.name] ?? ''}
                  onChange={(e) =>
                    setNotes((prev) => ({ ...prev, [f.name]: e.target.value }))
                  }
                  onBlur={() => onNoteBlur(f)}
                />
              )}
            </li>
          ))}
        </ul>
      )}
      <button
        type="button"
        className="btn-secondary btn-sm"
        onClick={() => void onRefresh()}
        disabled={busy}
      >
        Refresh
      </button>
      {error && <p className="error-message">{error}</p>}
    </div>
  );
}

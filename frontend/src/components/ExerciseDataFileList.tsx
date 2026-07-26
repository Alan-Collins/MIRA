import { useEffect, useState } from 'react';
import { getToken } from '../lib/auth';
import { formatBytes, type SandboxFile, type SandboxListing } from './exerciseDataFiles';

/**
 * The student-facing Files panel: what is already in the working directory when
 * this exercise's code runs — the manager's uploaded data files *and* anything
 * the exercise's setup script created there.
 *
 * It sits under the terminal as a persistent, collapsible panel rather than
 * living in the description modal, because students need to glance at filenames
 * repeatedly while writing code; a modal would make that a two-click round trip
 * every time. Renders nothing at all when the exercise has no files, or when the
 * backend could not establish the listing — claiming "no files" would be worse
 * than saying nothing.
 */
export function ExerciseDataFileList({ exerciseId }: { exerciseId: number | null | undefined }) {
  const [files, setFiles] = useState<SandboxFile[]>([]);
  const [open, setOpen] = useState(true);

  useEffect(() => {
    if (exerciseId == null) return;
    let cancelled = false;
    void (async () => {
      try {
        const resp = await fetch(`/exercises/${exerciseId}/sandbox-files`, {
          headers: { Authorization: `Bearer ${getToken()}` },
        });
        if (!resp.ok || cancelled) return;
        const data: SandboxListing = await resp.json();
        // "unknown" means the probe could not run (a failing setup script, no
        // runner). Better to show nothing than a list we can't stand behind.
        if (data?.status !== 'ok' || !Array.isArray(data.files)) return;
        setFiles(data.files);
      } catch {
        // Non-critical: a failed fetch just hides the panel.
      }
    })();
    return () => { cancelled = true; };
  }, [exerciseId]);

  if (exerciseId == null || files.length === 0) return null;

  // Prefer a top-level file for the open() example: a nested path ("archive/x.csv")
  // reads as though a path is required, which is the opposite of the point.
  const example =
    files.find((f) => !f.is_dir && !f.name.includes('/'))?.name ??
    files.find((f) => !f.is_dir)?.name ??
    'data.txt';

  return (
    <div className="data-file-list" aria-label="Exercise files">
      <div className="panel-header data-file-list__header">
        <button
          type="button"
          className="data-file-list__toggle"
          aria-expanded={open}
          onClick={() => setOpen((v) => !v)}
        >
          <span className="data-file-list__caret" aria-hidden="true">{open ? '▾' : '▸'}</span>
          <span className="panel-title">Files ({files.length})</span>
        </button>
      </div>
      {open && (
        <div className="data-file-list__body">
          <p className="data-file-list__hint">
            In the working directory when your code runs — open them by name, e.g.{' '}
            <code>open(&quot;{example}&quot;)</code>
          </p>
          <ul>
            {files.map((f) => (
              <li key={f.name}>
                <code className="data-file-list__name">{f.is_dir ? `${f.name}/` : f.name}</code>
                <span className="data-file-list__size">
                  {f.is_dir ? 'folder' : formatBytes(f.size_bytes)}
                </span>
                {/* Always rendered, even when empty: the rows share one grid, so a
                    missing cell would pull the next row's note out of column. */}
                <span className="data-file-list__note">{f.note}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}

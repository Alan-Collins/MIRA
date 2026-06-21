import { useEffect, useState } from 'react';
import { getToken } from '../lib/auth';
import { formatBytes, type ExerciseDataFile } from './ExerciseDataFilesSection';

/**
 * Read-only list of an exercise's data files for students. These files are
 * mounted into the sandbox working directory on every run, so students can
 * `open("filename")` directly. Renders nothing when the exercise has no files.
 */
export function ExerciseDataFileList({ exerciseId }: { exerciseId: number | null | undefined }) {
  const [files, setFiles] = useState<ExerciseDataFile[]>([]);

  useEffect(() => {
    if (exerciseId == null) {
      setFiles([]);
      return;
    }
    let cancelled = false;
    void (async () => {
      try {
        const resp = await fetch(`/exercises/${exerciseId}/files`, {
          headers: { Authorization: `Bearer ${getToken()}` },
        });
        if (resp.ok && !cancelled) {
          const data = await resp.json();
          setFiles(Array.isArray(data) ? data : []);
        }
      } catch {
        // Non-critical: a failed fetch just hides the list.
      }
    })();
    return () => { cancelled = true; };
  }, [exerciseId]);

  if (files.length === 0) return null;

  return (
    <div className="data-file-list" aria-label="Exercise data files">
      <span className="data-file-list__label">Data files</span>
      <ul>
        {files.map((f) => (
          <li key={f.id}>
            <code>{f.filename}</code>
            <span className="data-file-list__size">{formatBytes(f.size_bytes)}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

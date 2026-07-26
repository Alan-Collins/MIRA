export type ExerciseDataFile = {
  id: number;
  filename: string;
  size_bytes: number;
};

/**
 * One entry in an exercise's sandbox working directory. Mirrors
 * `SandboxFileResponse` in `backend/src/mira/exercise/routes.py`.
 */
export type SandboxFile = {
  name: string;
  size_bytes: number;
  is_dir: boolean;
  /** True for a manager-uploaded data file; false when the setup script made it. */
  uploaded: boolean;
  /** Manager-authored one-liner on what the file is for; '' when unset. */
  note: string;
};

export type SandboxListing = {
  /** 'ok' when the listing is trustworthy; 'unknown' when it could not be derived. */
  status: 'ok' | 'unknown';
  files: SandboxFile[];
  computed_at: string;
};

// Keep in sync with backend config.max_exercise_files_bytes (default 50 MB).
export const MAX_TOTAL_BYTES = 50 * 1024 * 1024;

export function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

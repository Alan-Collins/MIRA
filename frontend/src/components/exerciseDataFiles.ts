export type ExerciseDataFile = {
  id: number;
  filename: string;
  size_bytes: number;
};

// Keep in sync with backend config.max_exercise_files_bytes (default 50 MB).
export const MAX_TOTAL_BYTES = 50 * 1024 * 1024;

export function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

import { authedFetch, getToken } from './auth';

/** One file staged in the manager's playground scratch area. */
export interface PlaygroundFile {
  filename: string;
  size_bytes: number;
}

export interface LoadedFromExercise {
  before_script: string;
  files: PlaygroundFile[];
}

function auth(): Record<string, string> {
  return { Authorization: `Bearer ${getToken()}` };
}

/** Pull the API's `detail` message out of a failed response, with a fallback. */
async function errorDetail(resp: Response, fallback: string): Promise<string> {
  try {
    const body = await resp.json();
    if (typeof body?.detail === 'string') return body.detail;
  } catch {
    // Non-JSON error body — the fallback beats surfacing raw HTML.
  }
  return fallback;
}

export async function fetchPlaygroundFiles(): Promise<PlaygroundFile[]> {
  const resp = await authedFetch('/manager/playground/files', { headers: auth() });
  if (!resp.ok) throw new Error(await errorDetail(resp, 'Could not load the mounted files.'));
  const body = await resp.json().catch(() => []);
  return Array.isArray(body) ? body : [];
}

export async function uploadPlaygroundFile(file: File): Promise<PlaygroundFile> {
  const form = new FormData();
  form.append('file', file);
  // No Content-Type header: the browser has to set the multipart boundary.
  const resp = await authedFetch('/manager/playground/files', {
    method: 'POST',
    headers: auth(),
    body: form,
  });
  if (!resp.ok) throw new Error(await errorDetail(resp, `Could not upload ${file.name}.`));
  return resp.json();
}

export async function deletePlaygroundFile(filename: string): Promise<void> {
  const resp = await authedFetch(
    `/manager/playground/files/${encodeURIComponent(filename)}`,
    { method: 'DELETE', headers: auth() },
  );
  if (!resp.ok) throw new Error(await errorDetail(resp, `Could not remove ${filename}.`));
}

/** Copy an exercise's data files here and return its setup script. */
export async function loadPlaygroundFromExercise(exerciseId: number): Promise<LoadedFromExercise> {
  const resp = await authedFetch(`/manager/playground/load-from-exercise/${exerciseId}`, {
    method: 'POST',
    headers: auth(),
  });
  if (!resp.ok) throw new Error(await errorDetail(resp, 'Could not load that exercise.'));
  return resp.json();
}

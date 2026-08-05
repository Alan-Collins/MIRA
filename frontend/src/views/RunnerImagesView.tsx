import { useCallback, useEffect, useRef, useState } from 'react';
import { authedFetch } from '../lib/auth';
import {
  authHeaders,
  errorDetail,
  fetchRunnerImages,
  formatSize,
  STATUS_LABELS,
  type RunnerImageDetail,
  type RunnerImageSummary,
} from '../lib/runnerImages';
import { DockerfileEditor } from '../components/code/DockerfileEditor';

const STARTER_DOCKERFILE = `FROM python:3.12-slim

# Bash is required — MIRA runs every sandbox through it, and slim images omit it.
RUN apt-get update \\
 && apt-get install -y --no-install-recommends bash \\
 && rm -rf /var/lib/apt/lists/*

RUN pip install --no-cache-dir pandas
`;

// How often the build log is polled. A build runs for minutes, so a one-second
// tick reads as live while costing one small request per second.
const POLL_MS = 1000;

type Draft = {
  title: string;
  description: string;
  packages: string;
  dockerfile: string;
  memLimit: string;
};

const EMPTY_DRAFT: Draft = {
  title: '',
  description: '',
  packages: '',
  dockerfile: STARTER_DOCKERFILE,
  memLimit: '',
};

function statusClass(status: string): string {
  if (status === 'ready') return 'image-status ok';
  if (status === 'building') return 'image-status pending';
  if (status === 'draft') return 'image-status muted';
  return 'image-status bad';
}

export function RunnerImagesView() {
  const [images, setImages] = useState<RunnerImageSummary[]>([]);
  const [buildsAllowed, setBuildsAllowed] = useState(true);
  const [maxImages, setMaxImages] = useState(10);
  const [selected, setSelected] = useState<RunnerImageDetail | null>(null);
  const [creating, setCreating] = useState(false);
  const [draft, setDraft] = useState<Draft>(EMPTY_DRAFT);
  const [log, setLog] = useState('');
  const [building, setBuilding] = useState(false);
  const [confirmingDelete, setConfirmingDelete] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');

  const logRef = useRef<HTMLDivElement>(null);
  const pollRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const offsetRef = useRef(0);

  const stopPolling = useCallback(() => {
    if (pollRef.current !== null) {
      clearTimeout(pollRef.current);
      pollRef.current = null;
    }
  }, []);

  useEffect(() => stopPolling, [stopPolling]);

  useEffect(() => {
    const el = logRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [log]);

  const loadList = useCallback(async () => {
    try {
      const body = await fetchRunnerImages();
      setImages(body.images);
      setBuildsAllowed(body.builds_allowed);
      setMaxImages(body.max_images);
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : 'Could not load runner images.');
    }
  }, []);

  useEffect(() => { void loadList(); }, [loadList]);

  async function openImage(id: number) {
    stopPolling();
    setError('');
    setNotice('');
    setCreating(false);
    setConfirmingDelete(false);
    const resp = await authedFetch(`/manager/runner-images/${id}`, { headers: authHeaders() });
    if (!resp.ok) {
      setError(await errorDetail(resp, 'Could not load that image.'));
      return;
    }
    const detail: RunnerImageDetail = await resp.json();
    setSelected(detail);
    setDraft({
      title: detail.title,
      description: detail.description,
      packages: detail.packages.join(', '),
      dockerfile: detail.dockerfile,
      memLimit: detail.default_mem_limit_mb ? String(detail.default_mem_limit_mb) : '',
    });
    setLog(detail.build_log);
    offsetRef.current = detail.build_log.length;
    setBuilding(detail.status === 'building');
    if (detail.status === 'building') schedulePoll(id);
  }

  function startCreating() {
    stopPolling();
    setSelected(null);
    setCreating(true);
    setDraft(EMPTY_DRAFT);
    setLog('');
    setError('');
    setNotice('');
    setConfirmingDelete(false);
  }

  function parsedPackages(): string[] {
    return draft.packages.split(',').map((p) => p.trim()).filter(Boolean);
  }

  function memLimitValue(): number | null {
    const parsed = Number.parseInt(draft.memLimit, 10);
    return Number.isFinite(parsed) && parsed > 0 ? parsed : null;
  }

  async function handleUpload(file: File | undefined) {
    if (!file) return;
    setError('');
    const form = new FormData();
    form.append('file', file);
    const resp = await authedFetch('/manager/runner-images/parse', {
      method: 'POST',
      headers: { Authorization: authHeaders().Authorization },
      body: form,
    });
    if (!resp.ok) {
      setError(await errorDetail(resp, 'Could not read that file.'));
      return;
    }
    const body: { dockerfile: string; packages: string[] } = await resp.json();
    // Upload seeds the editor; the text here is what gets stored and built.
    setDraft((d) => ({
      ...d,
      dockerfile: body.dockerfile,
      // Parsed packages are a suggestion — only fill an empty field so a
      // manager's own list is never silently overwritten.
      packages: d.packages.trim() ? d.packages : body.packages.join(', '),
    }));
    setNotice('Dockerfile loaded into the editor. Review it, then create or save.');
  }

  async function handleCreate() {
    setError('');
    const resp = await authedFetch('/manager/runner-images', {
      method: 'POST',
      headers: authHeaders(),
      body: JSON.stringify({
        title: draft.title,
        description: draft.description,
        packages: parsedPackages(),
        dockerfile: draft.dockerfile,
        default_mem_limit_mb: memLimitValue(),
      }),
    });
    if (!resp.ok) {
      setError(await errorDetail(resp, 'Could not create the image.'));
      return;
    }
    const detail: RunnerImageDetail = await resp.json();
    await loadList();
    setCreating(false);
    setSelected(detail);
    setLog('');
    setNotice('Image created. Build it to make it selectable.');
  }

  async function handleSave() {
    if (!selected) return;
    setError('');
    const resp = await authedFetch(`/manager/runner-images/${selected.id}`, {
      method: 'PATCH',
      headers: authHeaders(),
      body: JSON.stringify({
        title: draft.title,
        description: draft.description,
        packages: parsedPackages(),
        dockerfile: draft.dockerfile,
        default_mem_limit_mb: memLimitValue(),
      }),
    });
    if (!resp.ok) {
      setError(await errorDetail(resp, 'Could not save the image.'));
      return;
    }
    const detail: RunnerImageDetail = await resp.json();
    setSelected(detail);
    await loadList();
    setNotice(
      detail.status === 'draft'
        ? 'Saved. The Dockerfile changed, so rebuild before this image is used again.'
        : 'Saved.'
    );
  }

  function schedulePoll(imageId: number) {
    stopPolling();
    pollRef.current = setTimeout(() => void pollLog(imageId), POLL_MS);
  }

  async function pollLog(imageId: number) {
    const resp = await authedFetch(
      `/manager/runner-images/${imageId}/build-log?since=${offsetRef.current}`,
      { headers: authHeaders() }
    );
    if (!resp.ok) {
      setBuilding(false);
      setError(await errorDetail(resp, 'Lost contact with the build.'));
      return;
    }
    const body = await resp.json();
    if (body.chunk) setLog((prev) => prev + body.chunk);
    offsetRef.current = body.offset;
    if (body.building) {
      schedulePoll(imageId);
      return;
    }
    // Terminal state: stop polling and refresh so the list and the header
    // status reflect the outcome.
    setBuilding(false);
    stopPolling();
    await loadList();
    setSelected((prev) => (prev ? { ...prev, status: body.status } : prev));
    setNotice(
      body.status === 'ready'
        ? 'Build succeeded. This image is now selectable.'
        : ''
    );
  }

  async function handleBuild() {
    if (!selected) return;
    setError('');
    setNotice('');
    setLog('');
    offsetRef.current = 0;
    const resp = await authedFetch(`/manager/runner-images/${selected.id}/build`, {
      method: 'POST',
      headers: authHeaders(),
    });
    if (!resp.ok) {
      setError(await errorDetail(resp, 'Could not start the build.'));
      return;
    }
    setBuilding(true);
    setSelected({ ...selected, status: 'building' });
    await pollLog(selected.id);
  }

  async function handleDelete() {
    if (!selected) return;
    setError('');
    const resp = await authedFetch(`/manager/runner-images/${selected.id}`, {
      method: 'DELETE',
      headers: authHeaders(),
    });
    if (!resp.ok) {
      setError(await errorDetail(resp, 'Could not delete the image.'));
      setConfirmingDelete(false);
      return;
    }
    setSelected(null);
    setConfirmingDelete(false);
    setLog('');
    await loadList();
  }

  const editable = creating || (selected !== null && !selected.is_builtin);
  const showEditor = creating || selected !== null;

  return (
    <div className="runner-images-view">
      <header className="view-header">
        <div>
          <h1>Runner Images</h1>
          <p className="view-subtitle">
            Sandbox environments exercises can run in. MIRA builds each from its Dockerfile
            and verifies it can run Python and Bash before making it selectable.
          </p>
        </div>
        <button className="btn-primary" onClick={startCreating} disabled={!buildsAllowed}>
          New image
        </button>
      </header>

      {!buildsAllowed && (
        <div className="alert alert-info">
          In-app image builds are disabled on this deployment (<code>MIRA_ALLOW_IMAGE_BUILDS</code>).
          Existing images still work; new ones must be built outside MIRA.
        </div>
      )}
      {error && <div className="alert alert-error" role="alert">{error}</div>}
      {notice && <div className="alert alert-info">{notice}</div>}

      <div className="runner-images-layout">
        <ul className="image-list">
          {images.map((image) => (
            <li key={image.id}>
              <button
                className={`image-row${selected?.id === image.id ? ' selected' : ''}`}
                onClick={() => void openImage(image.id)}
              >
                <span className="image-title">{image.title}</span>
                <span className={statusClass(image.status)}>{STATUS_LABELS[image.status]}</span>
                <span className="image-meta">
                  {image.is_builtin ? 'Built in' : image.tag}
                  {image.size_bytes ? ` · ${formatSize(image.size_bytes)}` : ''}
                </span>
                {image.packages.length > 0 && (
                  <span className="image-packages">{image.packages.join(', ')}</span>
                )}
              </button>
            </li>
          ))}
          <li className="image-count">
            {images.length - 1} of {maxImages} custom images
          </li>
        </ul>

        {showEditor && (
          <div className="image-detail">
            <div className="image-fields">
              <label>
                <span>Name</span>
                <input
                  value={draft.title}
                  disabled={!editable}
                  onChange={(e) => setDraft((d) => ({ ...d, title: e.target.value }))}
                />
              </label>
              <label>
                <span>What this environment provides</span>
                <input
                  value={draft.description}
                  disabled={!editable}
                  placeholder="Python 3.12 with the pandas stack"
                  onChange={(e) => setDraft((d) => ({ ...d, description: e.target.value }))}
                />
                <small>
                  This sentence and the package list below are what the AI mentor is told about
                  the sandbox — the Dockerfile is never shown to it.
                </small>
              </label>
              <label>
                <span>Packages</span>
                <input
                  value={draft.packages}
                  disabled={!editable}
                  placeholder="pandas, numpy, matplotlib"
                  onChange={(e) => setDraft((d) => ({ ...d, packages: e.target.value }))}
                />
                <small>Comma separated. Each one is import-checked during the build.</small>
              </label>
              <label>
                <span>Memory limit (MB)</span>
                <input
                  type="number"
                  min={64}
                  max={8192}
                  value={draft.memLimit}
                  disabled={!editable}
                  placeholder="64"
                  onChange={(e) => setDraft((d) => ({ ...d, memLimit: e.target.value }))}
                />
                <small>
                  The 64 MB default is not enough for a scientific Python stack — pandas alone
                  needs roughly 512 MB.
                </small>
              </label>
              {editable && (
                <label className="upload-field">
                  <span>Upload Dockerfile</span>
                  {/* Deliberately unfiltered: a Dockerfile is conventionally
                      named `Dockerfile` with no extension, and macOS greys out
                      extensionless files against any `accept` list. The server
                      validates the contents anyway. */}
                  <input
                    type="file"
                    onChange={(e) => void handleUpload(e.target.files?.[0])}
                  />
                  <small>Seeds the editor below; the text there is what gets built.</small>
                </label>
              )}
            </div>

            <div className="image-panels">
              <section className="image-panel">
                <div className="panel-header">
                  <span className="panel-title">Dockerfile</span>
                </div>
                <div className="dockerfile-editor">
                  <DockerfileEditor
                    value={draft.dockerfile}
                    readOnly={!editable}
                    onChange={(next) => setDraft((d) => ({ ...d, dockerfile: next }))}
                  />
                </div>
              </section>

              <section className="image-panel">
                <div className="panel-header">
                  <span className="panel-title">Build log</span>
                  {building && <span className="term-status">building…</span>}
                </div>
                <div className="build-log" ref={logRef}>
                  {log ? (
                    <pre>{log}</pre>
                  ) : (
                    <div className="term-empty">
                      No build output yet — build this image to see the log here.
                    </div>
                  )}
                </div>
              </section>
            </div>

            <div className="image-actions">
              {creating && (
                <>
                  <button className="btn-primary" onClick={() => void handleCreate()}>Create</button>
                  <button className="btn-secondary" onClick={() => setCreating(false)}>Cancel</button>
                </>
              )}
              {!creating && selected && !selected.is_builtin && (
                <>
                  <button className="btn-secondary" onClick={() => void handleSave()} disabled={building}>
                    Save
                  </button>
                  <button
                    className="btn-primary"
                    onClick={() => void handleBuild()}
                    disabled={building || !buildsAllowed}
                  >
                    {selected.status === 'ready' ? 'Rebuild' : 'Build'}
                  </button>
                  {confirmingDelete ? (
                    <>
                      <button className="btn-danger" onClick={() => void handleDelete()}>Confirm delete</button>
                      <button className="btn-secondary" onClick={() => setConfirmingDelete(false)}>Cancel</button>
                    </>
                  ) : (
                    <button className="btn-danger" onClick={() => setConfirmingDelete(true)} disabled={building}>
                      Delete
                    </button>
                  )}
                </>
              )}
              {!creating && selected?.is_builtin && (
                <p className="image-builtin-note">
                  The built-in image ships with MIRA and is built outside the app, so it cannot
                  be edited or rebuilt here.
                </p>
              )}
            </div>
          </div>
        )}
      </div>
    </div>
  );
}

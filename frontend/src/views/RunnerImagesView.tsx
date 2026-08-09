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
import { HelpIcon } from '../components/HelpIcon';
import { ResizeHandle } from '../components/ResizeHandle';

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

// The Dockerfile and build-log panels are a fixed, user-chosen height rather
// than however tall the content wants to be. A viewport-sized editor pushed
// Create off the bottom of the page, so the panels stay short enough to leave
// the actions visible and scroll internally; the handle below them is how a
// manager trades page room for editor room.
const PANEL_HEIGHT_KEY = 'mira.runnerImages.panelHeight';
const DEFAULT_PANEL_HEIGHT = 320;
const MIN_PANEL_HEIGHT = 140;
const MAX_PANEL_HEIGHT = 1200;

const HELP = {
  description:
    'Written for the AI mentor rather than the student: this sentence and the ' +
    'package list are all it is told about the sandbox — the Dockerfile itself is ' +
    'never shown to it. Name the tools and libraries a student can rely on here.',
  packages:
    'Comma-separated Python import names, e.g. pandas, numpy. The build imports ' +
    'each one to prove it is really in the image, so a name that cannot be ' +
    'imported fails the build. The list is also what the AI mentor is told the ' +
    'sandbox provides. Command-line tools installed with apt (jq, samtools, …) ' +
    'are not Python imports — describe those in the field above instead.',
  memory:
    'The memory ceiling for every run in this image, in MB; a run that exceeds it ' +
    'is killed. An exercise can raise it but never lower it, so this is the floor ' +
    'for anything using the image. The build log reports the baseline the image ' +
    'costs just to import its packages — set this above that, with room for the ' +
    'data a student will load. Leave blank to use the deployment default of 64 MB.',
  platform:
    'The CPU architecture to build for. Leave on Automatic unless the tools you ' +
    'are installing only exist for one — a bioinformatics binary published only ' +
    'for x86_64, say, on an Apple Silicon server. MIRA passes this to the build ' +
    'and then checks the finished image really is that architecture, because a ' +
    'mismatch produces binaries that look fine and fail the moment a student ' +
    'runs them. A non-native image works but runs under emulation, so it is ' +
    'slower.',
  toolChecks:
    'One command per line that must succeed inside the finished image, e.g. ' +
    '`blastn -version`. The package list above is Python-only and proved by ' +
    'importing, which says nothing about a command-line tool — this is how those ' +
    'get verified. Any non-zero exit fails the build, so the breakage surfaces ' +
    'here rather than in a student session. Give the whole command: version ' +
    'flags are not uniform (`-version`, `--version`, `-V`).',
  upload:
    'Reads a Dockerfile from your machine into the editor below. Nothing is stored ' +
    'until you create or save, and the editor text — not the file — is what gets built.',
  files:
    'Files placed in the build context, so the Dockerfile can COPY them — a setup ' +
    'script, a config, small reference data. Refer to one by its bare name, e.g. ' +
    '`COPY setup.sh /usr/local/bin/`; a script needs its own `RUN chmod +x` line to ' +
    'become executable. Every byte is baked into an image layer, so keep them small. ' +
    'Attaching or removing a file means the image has to be rebuilt.',
};

/** Attachments are scripts and small data, so bytes and KB are the useful units. */
function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function clampPanelHeight(px: number): number {
  return Math.min(MAX_PANEL_HEIGHT, Math.max(MIN_PANEL_HEIGHT, Math.round(px)));
}

function storedPanelHeight(): number {
  const raw = Number.parseInt(localStorage.getItem(PANEL_HEIGHT_KEY) ?? '', 10);
  return Number.isFinite(raw) ? clampPanelHeight(raw) : DEFAULT_PANEL_HEIGHT;
}

type Draft = {
  title: string;
  description: string;
  packages: string;
  dockerfile: string;
  memLimit: string;
  platform: string;
  toolChecks: string;
};

const EMPTY_DRAFT: Draft = {
  title: '',
  description: '',
  packages: '',
  dockerfile: STARTER_DOCKERFILE,
  memLimit: '',
  platform: '',
  toolChecks: '',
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
  const [panelHeight, setPanelHeight] = useState(storedPanelHeight);

  const logRef = useRef<HTMLDivElement>(null);
  const pollRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const offsetRef = useRef(0);
  // Bumped whenever polling stops, so a request already in flight when the
  // manager cancels (or opens another image) is discarded on arrival instead of
  // appending stale output and re-arming the loop it was told to leave.
  const pollGenRef = useRef(0);
  // The handle reports its offset from where the drag began, so the height it
  // started from has to be captured then rather than read per move.
  const dragStartHeightRef = useRef(panelHeight);

  useEffect(() => {
    localStorage.setItem(PANEL_HEIGHT_KEY, String(panelHeight));
  }, [panelHeight]);

  const stopPolling = useCallback(() => {
    pollGenRef.current += 1;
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
      platform: detail.platform ?? '',
      toolChecks: (detail.tool_checks ?? []).join('\n'),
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

  function parsedToolChecks(): string[] {
    return draft.toolChecks.split('\n').map((c) => c.trim()).filter(Boolean);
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

  /**
   * Attach or remove a build-context file.
   *
   * Both endpoints answer with the whole refreshed image, which matters because
   * either one can flip a built image back to `draft` — the files are build
   * inputs, so changing them stales the tag. Taking the server's row rather than
   * patching the local one keeps that status honest.
   */
  async function applyFileChange(resp: Response, fallback: string) {
    if (!resp.ok) {
      setError(await errorDetail(resp, fallback));
      return;
    }
    const detail: RunnerImageDetail = await resp.json();
    setSelected(detail);
    await loadList();
  }

  async function handleAttachFile(file: File | undefined) {
    if (!selected || !file) return;
    setError('');
    setNotice('');
    const form = new FormData();
    form.append('file', file);
    await applyFileChange(
      await authedFetch(`/manager/runner-images/${selected.id}/files`, {
        method: 'POST',
        headers: { Authorization: authHeaders().Authorization },
        body: form,
      }),
      'Could not attach that file.'
    );
  }

  async function handleRemoveFile(filename: string) {
    if (!selected) return;
    setError('');
    setNotice('');
    await applyFileChange(
      await authedFetch(
        `/manager/runner-images/${selected.id}/files/${encodeURIComponent(filename)}`,
        { method: 'DELETE', headers: authHeaders() }
      ),
      'Could not remove that file.'
    );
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
        platform: draft.platform,
        tool_checks: parsedToolChecks(),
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
        platform: draft.platform,
        tool_checks: parsedToolChecks(),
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
    const gen = pollGenRef.current;
    pollRef.current = setTimeout(() => void pollLog(imageId, gen), POLL_MS);
  }

  async function pollLog(imageId: number, gen = pollGenRef.current) {
    const resp = await authedFetch(
      `/manager/runner-images/${imageId}/build-log?since=${offsetRef.current}`,
      { headers: authHeaders() }
    );
    if (gen !== pollGenRef.current) return;  // superseded while in flight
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

  async function handleCancelBuild() {
    if (!selected) return;
    setError('');
    setNotice('');
    const resp = await authedFetch(`/manager/runner-images/${selected.id}/cancel`, {
      method: 'POST',
      headers: authHeaders(),
    });
    if (!resp.ok) {
      setError(await errorDetail(resp, 'Could not cancel the build.'));
      return;
    }
    // The server settles the row before it answers, so the panel is updated
    // from this response rather than left polling for a state already decided.
    const detail: RunnerImageDetail = await resp.json();
    stopPolling();
    setBuilding(false);
    setSelected(detail);
    setLog(detail.build_log);
    offsetRef.current = detail.build_log.length;
    await loadList();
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
            {/* Help lives behind the ? in each field rather than in a line of
                prose under it: four stacked captions doubled the height of the
                form for text that is only wanted once. */}
            <div className="image-fields">
              <div className="image-field">
                <label htmlFor="image-name">Name</label>
                <div className="field-input">
                  <input
                    id="image-name"
                    value={draft.title}
                    disabled={!editable}
                    onChange={(e) => setDraft((d) => ({ ...d, title: e.target.value }))}
                  />
                </div>
              </div>
              <div className="image-field image-field--description">
                <label htmlFor="image-description">What this environment provides</label>
                <div className="field-input">
                  <input
                    id="image-description"
                    value={draft.description}
                    disabled={!editable}
                    placeholder="Python 3.12 with the pandas stack"
                    onChange={(e) => setDraft((d) => ({ ...d, description: e.target.value }))}
                  />
                  <HelpIcon text={HELP.description} />
                </div>
              </div>
              <div className="image-field image-field--packages">
                <label htmlFor="image-packages">Python packages</label>
                <div className="field-input">
                  <input
                    id="image-packages"
                    value={draft.packages}
                    disabled={!editable}
                    placeholder="pandas, numpy, matplotlib"
                    onChange={(e) => setDraft((d) => ({ ...d, packages: e.target.value }))}
                  />
                  <HelpIcon text={HELP.packages} />
                </div>
              </div>
              <div className="image-field image-field--memory">
                <label htmlFor="image-memory">Memory limit (MB)</label>
                <div className="field-input">
                  <input
                    id="image-memory"
                    type="number"
                    min={64}
                    max={8192}
                    value={draft.memLimit}
                    disabled={!editable}
                    placeholder="64"
                    onChange={(e) => setDraft((d) => ({ ...d, memLimit: e.target.value }))}
                  />
                  <HelpIcon text={HELP.memory} />
                </div>
              </div>
              <div className="image-field image-field--platform">
                <label htmlFor="image-platform">Architecture</label>
                <div className="field-input">
                  <select
                    id="image-platform"
                    value={draft.platform}
                    disabled={!editable}
                    onChange={(e) => setDraft((d) => ({ ...d, platform: e.target.value }))}
                  >
                    <option value="">Automatic (this machine)</option>
                    <option value="linux/amd64">linux/amd64 (x86_64)</option>
                    <option value="linux/arm64">linux/arm64 (Apple Silicon, Graviton)</option>
                  </select>
                  <HelpIcon text={HELP.platform} />
                </div>
              </div>
              <div className="image-field image-field--tool-checks">
                <label htmlFor="image-tool-checks">Tool checks</label>
                <div className="field-input">
                  <textarea
                    id="image-tool-checks"
                    rows={3}
                    value={draft.toolChecks}
                    disabled={!editable}
                    placeholder={'blastn -version\nsamtools --version'}
                    onChange={(e) => setDraft((d) => ({ ...d, toolChecks: e.target.value }))}
                  />
                  <HelpIcon text={HELP.toolChecks} />
                </div>
              </div>
              {editable && (
                <div className="image-field upload-field">
                  {/* A file input has no room for a ? inside it, so this one
                      sits beside the label instead. */}
                  <span className="field-label-row">
                    <label htmlFor="image-dockerfile-upload">Upload Dockerfile</label>
                    <HelpIcon text={HELP.upload} />
                  </span>
                  {/* Deliberately unfiltered: a Dockerfile is conventionally
                      named `Dockerfile` with no extension, and macOS greys out
                      extensionless files against any `accept` list. The server
                      validates the contents anyway. */}
                  <input
                    id="image-dockerfile-upload"
                    type="file"
                    onChange={(e) => void handleUpload(e.target.files?.[0])}
                  />
                </div>
              )}
            </div>

            {/* Files attach to a *saved* image, so this section is inert while
                creating. The Dockerfile may already name a COPY — that is
                checked at build time, once the attachments are known. */}
            {editable && (
              <section className="image-files">
                <div className="panel-header">
                  <span className="panel-title">Build context files</span>
                  <HelpIcon text={HELP.files} />
                </div>
                {creating ? (
                  <p className="image-files-empty">
                    Create the image first — files attach to a saved image. You can
                    write the <code>COPY</code> lines now and attach the files after.
                  </p>
                ) : (
                  <>
                    {selected && (selected.files?.length ?? 0) > 0 ? (
                      <ul className="image-file-list">
                        {selected.files?.map((f) => (
                          <li key={f.filename}>
                            <span className="image-file-name">{f.filename}</span>
                            <span className="image-file-size">{formatBytes(f.size_bytes)}</span>
                            <button
                              className="btn-link-danger"
                              aria-label={`Remove ${f.filename}`}
                              disabled={building}
                              onClick={() => void handleRemoveFile(f.filename)}
                            >
                              Remove
                            </button>
                          </li>
                        ))}
                      </ul>
                    ) : (
                      <p className="image-files-empty">
                        Nothing attached. The build context holds only the Dockerfile.
                      </p>
                    )}
                    <label className="image-file-add">
                      <span>Attach a file</span>
                      <input
                        type="file"
                        disabled={building}
                        onChange={(e) => {
                          void handleAttachFile(e.target.files?.[0]);
                          e.target.value = ''; // so the same name can be re-uploaded
                        }}
                      />
                    </label>
                  </>
                )}
              </section>
            )}

            <div className="image-panels">
              <section className="image-panel">
                <div className="panel-header">
                  <span className="panel-title">Dockerfile</span>
                </div>
                <div className="dockerfile-editor" style={{ height: `${panelHeight}px` }}>
                  <DockerfileEditor
                    value={draft.dockerfile}
                    readOnly={!editable}
                    maxHeight={`${panelHeight}px`}
                    onChange={(next) => setDraft((d) => ({ ...d, dockerfile: next }))}
                  />
                </div>
              </section>

              <section className="image-panel">
                <div className="panel-header">
                  <span className="panel-title">Build log</span>
                  {building && <span className="term-status">building…</span>}
                </div>
                <div
                  className="build-log"
                  ref={logRef}
                  style={{ height: `${panelHeight}px` }}
                >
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

            <ResizeHandle
              direction="vertical"
              onDragStart={() => { dragStartHeightRef.current = panelHeight; }}
              onResize={(delta) =>
                setPanelHeight(clampPanelHeight(dragStartHeightRef.current + delta))
              }
            />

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
                  {building && (
                    <button className="btn-secondary" onClick={() => void handleCancelBuild()}>
                      Cancel build
                    </button>
                  )}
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

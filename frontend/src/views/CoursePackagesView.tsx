import { useEffect, useState } from 'react';
import { getToken, authedFetch } from '../lib/auth';
import { downloadBlob, fileToBase64 } from '../lib/packageTransfer';
import { ExercisePackageImport } from '../components/manager/ExercisePackageImport';

type CourseRun = {
  id: number;
  run_uid: string;
  slug: string;
  title: string;
};

type PackagePreview = {
  valid: boolean;
  target_slug?: string;
  errors?: Array<{ path: string; message: string }>;
  creates: Array<{ kind: string; slug: string; reason?: string }>;
  conflicts: Array<{ kind: string; slug: string; reason?: string }>;
  skips: Array<{ kind: string; slug: string; reason?: string }>;
  parse_tree?: {
    modules: Array<{ slug: string; selected: boolean }>;
    counts: Record<string, number>;
  };
};

type PackageImportResult = PackagePreview & {
  created?: Array<{ kind: string; slug: string }>;
};

const EMPTY_PACKAGE_FORM = {
  target_slug: '',
  target_title: '',
  date_shift_days: 0,
};

function authHeaders(): Record<string, string> {
  return { 'Content-Type': 'application/json', Authorization: `Bearer ${getToken()}` };
}

// A package is posted as base64 inside a JSON body, so a course of any size
// arrives as a multi-megabyte request — the first thing a reverse proxy in front
// of a remote deployment refuses, and it answers with its own HTML error page
// rather than JSON. Read the status before the body: parsing first turned every
// such rejection into an unhandled promise rejection, so the click did nothing
// visible and the request never reached the backend to be logged.
async function readBody(resp: { text?: () => Promise<string> }): Promise<string> {
  try {
    return resp.text ? await resp.text() : '';
  } catch {
    return '';
  }
}

// `detail` is FastAPI's error field: a string for a plain rejection, a list of
// {path, message} for the structured validation/conflict answers. A proxy's HTML
// page parses to neither, which is the case that has to stay quiet rather than throw.
function errorDetail(body: string): unknown {
  try {
    return JSON.parse(body)?.detail ?? null;
  } catch {
    return null;
  }
}

function failureMessage(status: number, body: string): string {
  if (status === 413) {
    return (
      'Rejected (413): the package is too large for the server to accept. It was ' +
      'refused before reaching MIRA, so raise the upload body limit on the proxy in ' +
      'front of it (nginx: client_max_body_size).'
    );
  }
  const detail = errorDetail(body);
  return typeof detail === 'string' ? `Failed (${status}): ${detail}` : `Failed (${status})`;
}

function FieldId({ label, value }: { label: string; value: string | number | null }) {
  return <span className="course-id">{label}: {value ?? 'none'}</span>;
}

export function CoursePackagesView() {
  const [courses, setCourses] = useState<CourseRun[]>([]);
  const [includeMentorExercises, setIncludeMentorExercises] = useState(false);
  const [packageBase64, setPackageBase64] = useState('');
  const [packageFileName, setPackageFileName] = useState('');
  const [packageForm, setPackageForm] = useState(EMPTY_PACKAGE_FORM);
  const [selectedImportModules, setSelectedImportModules] = useState<Record<string, boolean>>({});
  const [packagePreview, setPackagePreview] = useState<PackagePreview | null>(null);
  const [packageResult, setPackageResult] = useState<PackageImportResult | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    loadCourses();
  }, []);

  async function loadCourses() {
    setError(null);
    try {
      const resp = await authedFetch('/courses', { headers: authHeaders() });
      if (!resp.ok) throw new Error(`Failed to load courses (${resp.status})`);
      setCourses(await resp.json());
    } catch (e) {
      setError((e as Error).message);
    }
  }

  async function exportPackage(slug: string) {
    const query = includeMentorExercises ? '?include_mentor_exercises=true' : '';
    const resp = await authedFetch(`/courses/${slug}/package${query}`, {
      headers: { Authorization: `Bearer ${getToken()}` },
    });
    if (!resp.ok) {
      setError(`Export package failed (${resp.status})`);
      return;
    }
    downloadBlob(await resp.blob(), `${slug}-course-package.zip`);
  }

  async function handlePackageFile(file: File | undefined) {
    if (!file) return;
    setError(null);
    setPackageFileName(file.name);
    setPackagePreview(null);
    setPackageResult(null);
    setSelectedImportModules({});
    try {
      setPackageBase64(await fileToBase64(file));
    } catch (e) {
      // Preview is gated on the encoded bytes, so a read that fails here leaves
      // a named file and a button that silently does nothing when clicked.
      setPackageBase64('');
      setError(`Could not read ${file.name}: ${(e as Error).message}`);
    }
  }

  function packagePayload() {
    const selected_modules = Object.entries(selectedImportModules)
      .filter(([, selected]) => selected)
      .map(([slug]) => slug);
    return {
      package_base64: packageBase64,
      mode: 'fresh_run',
      target_slug: packageForm.target_slug || null,
      target_title: packageForm.target_title || null,
      date_shift_days: Number(packageForm.date_shift_days || 0),
      selected_modules: selected_modules.length > 0 ? selected_modules : null,
    };
  }

  async function previewPackageImport() {
    if (!packageBase64) return;
    setError(null);
    let data: PackagePreview;
    try {
      const resp = await authedFetch('/courses/packages/preview', {
        method: 'POST',
        headers: authHeaders(),
        body: JSON.stringify(packagePayload()),
      });
      if (!resp.ok) {
        setError(`Import preview ${failureMessage(resp.status, await readBody(resp))}`);
        return;
      }
      data = await resp.json();
    } catch (e) {
      setError(`Import preview failed: ${(e as Error).message}`);
      return;
    }
    setPackagePreview(data);
    if (data.parse_tree?.modules && Object.keys(selectedImportModules).length === 0) {
      setSelectedImportModules(
        Object.fromEntries(data.parse_tree.modules.map((m: { slug: string }) => [m.slug, true])),
      );
    }
  }

  async function executePackageImport() {
    if (!packageBase64) return;
    setError(null);
    try {
      const resp = await authedFetch('/courses/packages/import', {
        method: 'POST',
        headers: authHeaders(),
        body: JSON.stringify(packagePayload()),
      });
      if (!resp.ok) {
        // 422/409 answer with a structured list naming each offending record;
        // anything else (including a proxy's HTML) collapses to one message.
        const body = await readBody(resp);
        const detail = errorDetail(body);
        setPackageResult({
          valid: false,
          creates: [],
          conflicts: [],
          skips: [],
          errors: Array.isArray(detail)
            ? detail
            : [{ path: 'package', message: `Import ${failureMessage(resp.status, body)}` }],
        });
        return;
      }
      setPackageResult(await resp.json());
    } catch (e) {
      setError(`Import failed: ${(e as Error).message}`);
      return;
    }
    await loadCourses();
  }

  return (
    <div className="course-config-view">
      <header>
        <h1>Course Import / Export</h1>
      </header>
      <main>
        {error && <p className="error-message">{error}</p>}

        <section className="course-panel course-debug-panel">
          <h2>Export an existing course</h2>
          <label className="checkbox-label">
            <input
              type="checkbox"
              checked={includeMentorExercises}
              onChange={(e) => setIncludeMentorExercises(e.target.checked)}
            />
            Include mentor-authored exercises
          </label>
          <p className="text-muted">
            Exercises the mentor built for individual students travel as course
            exercises and arrive as drafts. Off by default: a package is the course,
            and these belong to one student each.
          </p>
          {courses.length === 0 ? (
            <p className="empty-state">No course runs available to export.</p>
          ) : (
            <div className="record-list" aria-label="Export course runs">
              {courses.map((course) => (
                <div key={course.slug} className="record-row">
                  <strong>{course.title}</strong>
                  <FieldId label="slug" value={course.slug} />
                  <FieldId label="run_uid" value={course.run_uid} />
                  <button
                    type="button"
                    className="btn-secondary btn-sm"
                    onClick={() => exportPackage(course.slug)}
                    aria-label={`Export course ${course.title}`}
                  >
                    Export package
                  </button>
                </div>
              ))}
            </div>
          )}
        </section>

        <section className="course-panel course-debug-panel">
          <h2>Import a course package</h2>
          <div className="debug-toolbar">
            <label>
              Package file
              <input
                type="file"
                accept=".zip,application/zip"
                onChange={(e) => handlePackageFile(e.target.files?.[0])}
              />
            </label>
          </div>
          {packageFileName && <p className="empty-state">Selected package: {packageFileName}</p>}
          <div className="debug-toolbar">
            <label>
              Target slug
              <input
                value={packageForm.target_slug}
                onChange={(e) => setPackageForm((f) => ({ ...f, target_slug: e.target.value }))}
              />
            </label>
            <label>
              Target title
              <input
                value={packageForm.target_title}
                onChange={(e) => setPackageForm((f) => ({ ...f, target_title: e.target.value }))}
              />
            </label>
            <label>
              Date shift days
              <input
                type="number"
                value={packageForm.date_shift_days}
                onChange={(e) =>
                  setPackageForm((f) => ({ ...f, date_shift_days: Number(e.target.value) }))
                }
              />
            </label>
            <button
              type="button"
              className="btn-secondary"
              disabled={!packageBase64}
              onClick={previewPackageImport}
            >
              Preview import
            </button>
            <button
              type="button"
              className="btn-primary"
              disabled={!packagePreview?.valid || (packagePreview.conflicts?.length ?? 0) > 0}
              onClick={executePackageImport}
            >
              Execute import
            </button>
          </div>
          {packagePreview?.parse_tree?.modules && (
            <div className="record-list" aria-label="Import modules">
              {packagePreview.parse_tree.modules.map((module) => (
                <label key={module.slug} className="record-row">
                  <input
                    type="checkbox"
                    checked={selectedImportModules[module.slug] ?? module.selected}
                    onChange={(e) =>
                      setSelectedImportModules((values) => ({
                        ...values,
                        [module.slug]: e.target.checked,
                      }))
                    }
                  />
                  <strong>{module.slug}</strong>
                </label>
              ))}
            </div>
          )}
          {(packagePreview || packageResult) && (
            <div className="debug-results">
              <h3>Import preview</h3>
              <span>Target: {(packageResult || packagePreview)?.target_slug ?? 'auto'}</span>
              <h3>Creates</h3>
              {(packageResult || packagePreview)?.creates.map((item) => (
                <div key={`create-${item.kind}-${item.slug}`} className="record-row">
                  <strong>{item.kind}</strong>
                  <FieldId label="slug" value={item.slug} />
                </div>
              ))}
              <h3>Conflicts</h3>
              {(packageResult || packagePreview)?.conflicts.map((item) => (
                <div key={`conflict-${item.kind}-${item.slug}`} className="record-row">
                  <strong>{item.kind}</strong>
                  <FieldId label="slug" value={item.slug} />
                  <span>{item.reason}</span>
                </div>
              ))}
              <h3>Skips</h3>
              {(packageResult || packagePreview)?.skips.map((item) => (
                <div key={`skip-${item.kind}-${item.slug}`} className="record-row">
                  <strong>{item.kind}</strong>
                  <FieldId label="slug" value={item.slug} />
                  <span>{item.reason}</span>
                </div>
              ))}
              {packageResult?.created && (
                <>
                  <h3>Created</h3>
                  {packageResult.created.map((item) => (
                    <div key={`created-${item.kind}-${item.slug}`} className="record-row">
                      <strong>{item.kind}</strong>
                      <FieldId label="slug" value={item.slug} />
                    </div>
                  ))}
                </>
              )}
              {(packageResult || packagePreview)?.errors?.map((item) => (
                <div key={`${item.path}-${item.message}`} className="record-row">
                  <strong>{item.path}</strong>
                  <span>{item.message}</span>
                </div>
              ))}
            </div>
          )}
        </section>

        <ExercisePackageImport courses={courses} onImported={() => void loadCourses()} />
      </main>
    </div>
  );
}

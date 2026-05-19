import { useEffect, useState } from 'react';
import { getToken } from '../lib/auth';
import { navigate } from '../lib/navigate';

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

async function fileToBase64(file: File): Promise<string> {
  if (typeof file.arrayBuffer !== 'function') {
    return new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => {
        const result = String(reader.result ?? '');
        resolve(result.includes(',') ? result.split(',')[1] : result);
      };
      reader.onerror = () => reject(reader.error);
      reader.readAsDataURL(file);
    });
  }
  const buffer = await file.arrayBuffer();
  let binary = '';
  const bytes = new Uint8Array(buffer);
  for (let index = 0; index < bytes.byteLength; index += 1) {
    binary += String.fromCharCode(bytes[index]);
  }
  return btoa(binary);
}

function FieldId({ label, value }: { label: string; value: string | number | null }) {
  return <span className="course-id">{label}: {value ?? 'none'}</span>;
}

export function CoursePackagesView() {
  const [courses, setCourses] = useState<CourseRun[]>([]);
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
      const resp = await fetch('/courses', { headers: authHeaders() });
      if (!resp.ok) throw new Error(`Failed to load courses (${resp.status})`);
      setCourses(await resp.json());
    } catch (e) {
      setError((e as Error).message);
    }
  }

  async function exportPackage(slug: string) {
    const resp = await fetch(`/courses/${slug}/package`, {
      headers: { Authorization: `Bearer ${getToken()}` },
    });
    if (!resp.ok) {
      setError(`Export package failed (${resp.status})`);
      return;
    }
    const blob = await resp.blob();
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = `${slug}-course-package.zip`;
    link.click();
    URL.revokeObjectURL(url);
  }

  async function handlePackageFile(file: File | undefined) {
    if (!file) return;
    setPackageFileName(file.name);
    setPackageBase64(await fileToBase64(file));
    setPackagePreview(null);
    setPackageResult(null);
    setSelectedImportModules({});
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
    const resp = await fetch('/courses/packages/preview', {
      method: 'POST',
      headers: authHeaders(),
      body: JSON.stringify(packagePayload()),
    });
    const data = await resp.json();
    if (!resp.ok) {
      setError(`Import preview failed (${resp.status})`);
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
    const resp = await fetch('/courses/packages/import', {
      method: 'POST',
      headers: authHeaders(),
      body: JSON.stringify(packagePayload()),
    });
    const data = await resp.json();
    if (!resp.ok) {
      setPackageResult({
        valid: false,
        creates: [],
        conflicts: [],
        skips: [],
        errors: Array.isArray(data.detail)
          ? data.detail
          : [{ path: 'package', message: `Import failed (${resp.status})` }],
      });
      return;
    }
    setPackageResult(data);
    await loadCourses();
  }

  return (
    <div className="course-config-view">
      <header>
        <h1>Course Import / Export</h1>
        <div>
          <button className="btn-secondary" onClick={() => navigate('course-config')}>Course Configuration</button>
          <button className="btn-secondary" onClick={() => navigate('manager-home')}>Back</button>
        </div>
      </header>
      <main>
        {error && <p className="error-message">{error}</p>}

        <section className="course-panel course-debug-panel">
          <h2>Export an existing course</h2>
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
      </main>
    </div>
  );
}

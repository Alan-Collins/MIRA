/**
 * Adopting exercises exported from another deployment.
 *
 * Any exercise: one a mentor built for a student, or one a manager authored for
 * a course. Distinct from a course package, and on purpose: this imports into an
 * **existing** run. A course package always creates a new run, which is right
 * for migrating a course and useless for the thing a manager actually wants
 * here — taking one good exercise and putting it into a live course.
 *
 * Everything lands as a draft, and the preview is worth reading before
 * importing: it names the exercises that had to be renamed (titles are unique
 * per kind) and, more importantly, any objectives the destination run does not
 * have. Those are dropped, so an exercise can arrive targeting less than it did
 * — the publish guard will refuse to publish one targeting nothing, but a
 * partially-scoped exercise is the manager's to notice and fix.
 */

import { useState } from 'react';

import { authedFetch, getToken } from '../../lib/auth';
import { errorDetail } from '../../lib/errorDetail';
import { fileToBase64 } from '../../lib/packageTransfer';

type CourseRun = { id: number; slug: string; title: string };

type PlannedExercise = {
  title: string;
  slug: string;
  kind: string;
  renamed_from: string | null;
  objective_slugs: string[];
  unmatched_objective_slugs: string[];
  // Absent from a server that predates the evidence scope.
  unmatched_evidence_scope?: { sections: string[]; modules: string[] };
};

function unmatchedScope(item: PlannedExercise): string[] {
  const scope = item.unmatched_evidence_scope;
  return scope ? [...scope.sections, ...scope.modules] : [];
}

type ImportedExercise = {
  exercise_id: number;
  title: string;
};

type Props = {
  courses: CourseRun[];
  onImported: () => void;
};

function authHeaders(): Record<string, string> {
  return { 'Content-Type': 'application/json', Authorization: `Bearer ${getToken()}` };
}

export function ExercisePackageImport({ courses, onImported }: Props) {
  const [base64, setBase64] = useState('');
  const [fileName, setFileName] = useState('');
  const [runId, setRunId] = useState<string>(courses[0] ? String(courses[0].id) : '');
  const [planned, setPlanned] = useState<PlannedExercise[] | null>(null);
  const [imported, setImported] = useState<ImportedExercise[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleFile(file: File | undefined) {
    if (!file) return;
    setError(null);
    setPlanned(null);
    setImported(null);
    setFileName(file.name);
    try {
      setBase64(await fileToBase64(file));
    } catch (e) {
      // The buttons are gated on the encoded bytes, so a failed read would
      // otherwise leave a named file and controls that quietly do nothing.
      setBase64('');
      setError(`Could not read ${file.name}: ${(e as Error).message}`);
    }
  }

  async function send(path: string): Promise<unknown | null> {
    setBusy(true);
    setError(null);
    try {
      const resp = await authedFetch(`/exercises/package/${path}`, {
        method: 'POST',
        headers: authHeaders(),
        body: JSON.stringify({
          package_base64: base64,
          course_run_id: Number(runId),
        }),
      });
      const body = await resp.json().catch(() => null);
      if (!resp.ok) {
        setError(errorDetail(body, `Import failed (${resp.status})`));
        return null;
      }
      return body;
    } catch (e) {
      setError((e as Error).message);
      return null;
    } finally {
      setBusy(false);
    }
  }

  async function preview() {
    const body = (await send('preview')) as { exercises?: PlannedExercise[] } | null;
    if (body) setPlanned(body.exercises ?? []);
  }

  async function execute() {
    const body = (await send('import')) as { imported?: ImportedExercise[] } | null;
    if (!body) return;
    setImported(body.imported ?? []);
    setPlanned(null);
    onImported();
  }

  const ready = Boolean(base64) && Boolean(runId);

  return (
    <section className="course-panel course-debug-panel">
      <h2>Import exercises</h2>
      <p className="text-muted">
        Adopt exercises exported from another deployment, whoever authored them. They
        arrive in the run you choose as drafts, with their data files, targeting
        whichever of their objectives that run has.
      </p>
      <div className="debug-toolbar">
        <label>
          {/* Named apart from the course-package input: both live on the same
              page, and two controls reading "Package file" is a coin toss. */}
          Exercise package file
          <input
            type="file"
            accept=".zip,application/zip"
            onChange={(e) => void handleFile(e.target.files?.[0])}
          />
        </label>
        <label>
          Course run
          <select value={runId} onChange={(e) => setRunId(e.target.value)}>
            {courses.map((course) => (
              <option key={course.id} value={course.id}>
                {course.title}
              </option>
            ))}
          </select>
        </label>
        <button
          type="button"
          className="btn-secondary btn-sm"
          disabled={!ready || busy}
          onClick={() => void preview()}
        >
          Preview
        </button>
        <button
          type="button"
          className="btn-primary btn-sm"
          disabled={!ready || busy}
          onClick={() => void execute()}
        >
          Import
        </button>
      </div>
      {fileName && <p className="text-muted">{fileName}</p>}
      {error && <p className="error-message">{error}</p>}

      {planned && (
        <div className="record-list" aria-label="Exercises this package would import">
          {planned.length === 0 && <p className="empty-state">Nothing to import.</p>}
          {planned.map((item) => (
            <div key={item.slug} className="record-row">
              <strong>{item.title}</strong>
              <span>{item.kind}</span>
              {item.renamed_from && (
                <span className="badge badge--warning">
                  renamed from {item.renamed_from}
                </span>
              )}
              {item.unmatched_objective_slugs.length > 0 && (
                <span className="badge badge--warning">
                  not in this run: {item.unmatched_objective_slugs.join(', ')}
                </span>
              )}
              {unmatchedScope(item).length > 0 && (
                <span className="badge badge--warning">
                  scope not in this run: {unmatchedScope(item).join(', ')}
                </span>
              )}
            </div>
          ))}
        </div>
      )}

      {imported && (
        <div className="record-list" aria-label="Imported exercises">
          {imported.map((item) => (
            <div key={item.exercise_id} className="record-row">
              <strong>{item.title}</strong>
              <span>imported as a draft</span>
            </div>
          ))}
        </div>
      )}
    </section>
  );
}

import { useCallback, useEffect, useRef, useState } from 'react';
import { CardMenu } from '../CardMenu';
import { ConfirmDeleteModal } from '../ConfirmDeleteModal';

// The AI-review manager tab body (design §10). Self-contained REST client: loads a
// module's review history, triggers a new review (background pipeline), polls the
// selected review while it runs, and renders a minimal per-check / findings summary.
// The full findings list + per-finding actions are session 07 — this panel only shows
// the placeholder counts.

type CourseModule = {
  id: number;
  module_uid: string;
  slug: string;
  title: string;
};

export type ReviewCounts = {
  high: number;
  medium: number;
  low: number;
  open: number;
  applied: number;
  resolved: number;
  accepted: number;
  suppressed: number;
};

type CheckStatus = Record<string, { status: string; error?: string }>;

type ReviewStatus = 'running' | 'complete' | 'partial' | 'failed';

type ReviewSummary = {
  id: number;
  review_uid: string;
  course_run_id: number;
  module_id: number;
  status: ReviewStatus;
  check_status: CheckStatus;
  model: string | null;
  error: string | null;
  started_at: string;
  finished_at: string | null;
  created_at: string;
  counts: ReviewCounts;
};

type EntityRef = { type: string; uid: string; label: string; exists: boolean };

type Finding = {
  id: number;
  finding_uid: string;
  check_code: string;
  source: string;
  severity: 'high' | 'medium' | 'low';
  title: string;
  explanation: string;
  entity_refs: EntityRef[];
  state: string;
};

type ReviewDetail = Omit<ReviewSummary, 'counts'> & {
  findings: Finding[];
  suppressed_count: number;
};

type Props = {
  runSlug: string;
  module: CourseModule;
  headers: () => Record<string, string>;
};

// Canonical check order (design §2) so chips render in a stable pipeline order and
// unreported checks still show as pending.
const CHECK_CODES: Array<{ code: string; label: string }> = [
  { code: 'criterion_lint', label: 'Criterion lint' },
  { code: 'orphan_criterion', label: 'Orphan criteria' },
  { code: 'verb_kind_fit', label: 'Verb/kind fit' },
  { code: 'date_window', label: 'Date windows' },
  { code: 'material_support', label: 'Material support' },
  { code: 'pipeline_freshness', label: 'Pipeline freshness' },
  { code: 'exercise_evidence', label: 'Exercise evidence' },
];

const CHECK_SYMBOL: Record<string, string> = {
  pending: '…',
  succeeded: '✓',
  failed: '✗',
  skipped: '—',
};

const POLL_MS = 2500;

function emptyCounts(): ReviewCounts {
  return {
    high: 0,
    medium: 0,
    low: 0,
    open: 0,
    applied: 0,
    resolved: 0,
    accepted: 0,
    suppressed: 0,
  };
}

function countsFromFindings(findings: Finding[]): ReviewCounts {
  const c = emptyCounts();
  for (const f of findings) {
    if (f.severity in c) c[f.severity] += 1;
    if (f.state in c) (c as Record<string, number>)[f.state] += 1;
  }
  return c;
}

function formatTimestamp(iso: string | null): string {
  if (!iso) return '';
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleString();
}

export function ModuleReviewPanel({ runSlug, module, headers }: Props) {
  const [reviews, setReviews] = useState<ReviewSummary[]>([]);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [detail, setDetail] = useState<ReviewDetail | null>(null);
  const [triggering, setTriggering] = useState(false);
  const [alreadyRunning, setAlreadyRunning] = useState(false);
  const [deleteTarget, setDeleteTarget] = useState<ReviewSummary | null>(null);
  const [error, setError] = useState<string | null>(null);

  const mountedRef = useRef(true);
  const fetchingRef = useRef(false);
  // Latest selected id, read inside fetchDetail without widening its deps.
  const selectedIdRef = useRef<number | null>(null);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  // Load history on mount and whenever the module (or run) changes. Resets the selection
  // first so a stale poll can't outlive the module switch; auto-selects the most recent
  // review so a manager reopening the tab sees (and polls) an in-flight run.
  useEffect(() => {
    let cancelled = false;
    (async () => {
      // Reset selection first so a stale poll can't outlive the module switch.
      setSelectedId(null);
      setDetail(null);
      setError(null);
      try {
        const resp = await fetch(
          `/courses/${runSlug}/modules/${module.id}/reviews`,
          { headers: headers() },
        );
        if (!resp.ok) return;
        const data = (await resp.json()) as ReviewSummary[];
        if (cancelled || !mountedRef.current) return;
        setReviews(data);
        if (data.length > 0) setSelectedId(data[0].id);
      } catch {
        if (!cancelled && mountedRef.current) setError('Failed to load review history.');
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [runSlug, module.id, headers]);

  const fetchDetail = useCallback(
    async (reviewId: number) => {
      if (fetchingRef.current) return; // guard overlapping polls
      fetchingRef.current = true;
      try {
        const resp = await fetch(
          `/courses/${runSlug}/module-reviews/${reviewId}`,
          { headers: headers() },
        );
        if (!resp.ok) return;
        const data = (await resp.json()) as ReviewDetail;
        if (!mountedRef.current) return;
        // Ignore a late response for a review the manager already navigated away from.
        if (selectedIdRef.current === reviewId) setDetail(data);
        // Fold the polled status back into the history list so the badge + counts stay
        // in sync and the polling effect sees the terminal status.
        setReviews((prev) =>
          prev.map((r) =>
            r.id === reviewId
              ? {
                  ...r,
                  status: data.status,
                  check_status: data.check_status,
                  model: data.model,
                  error: data.error,
                  finished_at: data.finished_at,
                  counts: countsFromFindings(data.findings),
                }
              : r,
          ),
        );
      } finally {
        fetchingRef.current = false;
      }
    },
    [runSlug, headers],
  );

  useEffect(() => {
    selectedIdRef.current = selectedId;
  }, [selectedId]);

  // Fetch detail immediately when the selection changes.
  useEffect(() => {
    if (selectedId != null) void fetchDetail(selectedId);
  }, [selectedId, fetchDetail]);

  const selectedReview = reviews.find((r) => r.id === selectedId) ?? null;
  const selectedStatus = selectedReview?.status;

  // Poll while the selected review is running; clears on unmount, module change (which
  // resets selectedId), and once the status flips to a terminal value.
  useEffect(() => {
    if (selectedId == null || selectedStatus !== 'running') return;
    const timer = setInterval(() => {
      void fetchDetail(selectedId);
    }, POLL_MS);
    return () => clearInterval(timer);
  }, [selectedId, selectedStatus, fetchDetail]);

  const anyRunning = reviews.some((r) => r.status === 'running');

  async function runReview() {
    setError(null);
    setTriggering(true);
    try {
      const resp = await fetch(
        `/courses/${runSlug}/modules/${module.id}/reviews`,
        { method: 'POST', headers: headers() },
      );
      if (resp.status === 409) {
        setAlreadyRunning(true);
        return;
      }
      if (!resp.ok) {
        setError(`Failed to start review (${resp.status}).`);
        return;
      }
      const created = (await resp.json()) as ReviewSummary;
      if (!mountedRef.current) return;
      setReviews((prev) => [created, ...prev]);
      setSelectedId(created.id);
    } catch (e) {
      setError(`Failed to start review: ${(e as Error).message}`);
    } finally {
      setTriggering(false);
    }
  }

  async function confirmDelete(target: ReviewSummary) {
    setDeleteTarget(null);
    try {
      const resp = await fetch(
        `/courses/${runSlug}/module-reviews/${target.id}`,
        { method: 'DELETE', headers: headers() },
      );
      if (resp.status === 409) {
        setError('A running review cannot be deleted.');
        return;
      }
      if (!resp.ok && resp.status !== 204) {
        setError(`Failed to delete review (${resp.status}).`);
        return;
      }
      if (!mountedRef.current) return;
      setReviews((prev) => prev.filter((r) => r.id !== target.id));
      if (selectedId === target.id) {
        setSelectedId(null);
        setDetail(null);
      }
    } catch (e) {
      setError(`Failed to delete review: ${(e as Error).message}`);
    }
  }

  const detailForSelected = detail && detail.id === selectedId ? detail : null;
  const detailCounts = detailForSelected
    ? countsFromFindings(detailForSelected.findings)
    : null;

  return (
    <section className="course-panel module-review-panel" data-testid="module-review-panel">
      <div className="course-tab-toolbar">
        <h2>AI review — {module.title}</h2>
        <button
          type="button"
          className={triggering ? 'btn-primary btn-with-spinner' : 'btn-primary'}
          onClick={() => void runReview()}
          disabled={triggering || anyRunning}
          aria-busy={triggering}
        >
          {triggering ? (
            <>
              <span className="button-spinner" aria-hidden="true" />
              Starting…
            </>
          ) : (
            'Run review'
          )}
        </button>
      </div>

      <p className="course-help">
        Reviews whether students working through this module’s exercises will actually be
        observed mastering its objectives. Runs in the background; findings stream in.
      </p>

      {error && <p className="error-message">{error}</p>}

      <div className="module-review-layout">
        <div className="module-review-history">
          {reviews.length === 0 && (
            <p className="empty-state">No reviews yet. Run one to get started.</p>
          )}
          {reviews.map((r) => {
            const total = r.counts.high + r.counts.medium + r.counts.low;
            return (
              <div
                key={r.id}
                data-testid="review-card"
                className={
                  r.id === selectedId
                    ? 'module-review-card module-review-card--selected'
                    : 'module-review-card'
                }
                onClick={() => setSelectedId(r.id)}
              >
                <div className="module-review-card__head">
                  <span className={`review-status-badge review-status--${r.status}`}>
                    {r.status}
                  </span>
                  <span className="module-review-card__date">
                    {formatTimestamp(r.started_at)}
                  </span>
                  <span className="module-review-card__uid">{r.review_uid}</span>
                  <CardMenu
                    ariaLabel="Open menu"
                    items={[{ label: 'Delete', onClick: () => setDeleteTarget(r) }]}
                  />
                </div>
                <div className="module-review-card__counts">
                  <span className="review-sev review-sev--high">{r.counts.high} high</span>
                  <span className="review-sev review-sev--medium">
                    {r.counts.medium} medium
                  </span>
                  <span className="review-sev review-sev--low">{r.counts.low} low</span>
                  <span className="module-review-card__open">
                    open {r.counts.open} / {total}
                  </span>
                </div>
              </div>
            );
          })}
        </div>

        <div className="module-review-detail">
          {!detailForSelected ? (
            <p className="empty-state">Select a review to see its progress and findings.</p>
          ) : (
            <div data-testid="review-detail">
              <p className="module-review-detail__status">
                Status: <strong>{detailForSelected.status}</strong>
                {' · started '}
                {formatTimestamp(detailForSelected.started_at)}
                {detailForSelected.finished_at &&
                  ` · finished ${formatTimestamp(detailForSelected.finished_at)}`}
                {detailForSelected.model && ` · ${detailForSelected.model}`}
              </p>
              {detailForSelected.error && (
                <p className="error-message">{detailForSelected.error}</p>
              )}

              <div className="module-review-checks">
                {CHECK_CODES.map(({ code, label }) => {
                  const status = detailForSelected.check_status[code]?.status ?? 'pending';
                  const err = detailForSelected.check_status[code]?.error;
                  return (
                    <span
                      key={code}
                      data-testid={`check-chip-${code}`}
                      className={`review-check-chip review-check-chip--${status}`}
                      title={err ? `${status}: ${err}` : status}
                    >
                      {label} {CHECK_SYMBOL[status] ?? '…'}
                    </span>
                  );
                })}
              </div>

              {/* Placeholder findings summary — session 07 replaces this with the real
                  grouped findings list + per-finding actions. */}
              <p className="module-review-findings-summary" data-testid="findings-summary">
                {detailCounts?.high ?? 0} high · {detailCounts?.medium ?? 0} medium ·{' '}
                {detailCounts?.low ?? 0} low · {detailForSelected.suppressed_count} suppressed
              </p>
            </div>
          )}
        </div>
      </div>

      {alreadyRunning && (
        <div className="modal-overlay">
          <div
            className="modal"
            role="dialog"
            aria-modal="true"
            aria-label="Review already running"
          >
            <h2>Review already running</h2>
            <p>
              A review for {module.title} is already in progress. Wait for it to finish
              before starting another.
            </p>
            <div className="modal-actions">
              <button
                type="button"
                className="btn-primary"
                onClick={() => setAlreadyRunning(false)}
              >
                Close
              </button>
            </div>
          </div>
        </div>
      )}

      {deleteTarget && (
        <ConfirmDeleteModal
          title="Delete review"
          itemLabel={`the review from ${formatTimestamp(deleteTarget.started_at)}`}
          onConfirm={() => void confirmDelete(deleteTarget)}
          onBack={() => setDeleteTarget(null)}
        />
      )}
    </section>
  );
}

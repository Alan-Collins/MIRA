import { useCallback, useEffect, useRef, useState } from 'react';
import { CardMenu } from '../CardMenu';
import { ConfirmDeleteModal } from '../ConfirmDeleteModal';
import { renderMarkdown } from '../../lib/markdown';

// The AI-review manager tab body (design §10). Self-contained REST client: loads a
// module's review history, triggers a new review (background pipeline), polls the
// selected review while it runs, and renders the full severity-grouped findings report
// with per-finding Apply / Resolve / Accept / Reopen actions, a collapsed suppressed
// row, and the per-module suppression manager (design §1 steps 4–6, §7, §8).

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
  proposed_resolution: string | null;
  fix_kind: string | null;
  fix_payload: Record<string, unknown> | null;
  state: string;
  applied_result: Record<string, unknown> | null;
};

type Suppression = {
  id: number;
  module_id: number;
  fingerprint: string;
  check_code: string;
  title: string;
  source_finding_uid: string | null;
  created_by_user_id: number | null;
  created_at: string;
};

type ReviewDetail = Omit<ReviewSummary, 'counts'> & {
  findings: Finding[];
  suppressed_count: number;
};

type FindingAction = 'resolve' | 'accept' | 'reopen';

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
  { code: 'dangling_reference', label: 'Stale references' },
  { code: 'untargeted_exercise', label: 'Untargeted exercises' },
  { code: 'sandbox_setup', label: 'Sandbox setup' },
  { code: 'verb_kind_fit', label: 'Verb/kind fit' },
  { code: 'date_window', label: 'Date windows' },
  { code: 'material_support', label: 'Material support' },
  { code: 'pipeline_freshness', label: 'Pipeline freshness' },
  { code: 'exercise_evidence', label: 'Exercise evidence' },
];

const CHECK_LABEL: Record<string, string> = Object.fromEntries(
  CHECK_CODES.map((c) => [c.code, c.label]),
);

const CHECK_SYMBOL: Record<string, string> = {
  pending: '…',
  succeeded: '✓',
  failed: '✗',
  skipped: '—',
};

const SOURCE_LABEL: Record<string, string> = {
  deterministic: 'Deterministic',
  aggregated: 'Aggregated',
  ai: 'AI',
};

const SEVERITY_ORDER = ['high', 'medium', 'low'] as const;
const SEVERITY_LABEL: Record<string, string> = {
  high: 'High severity',
  medium: 'Medium severity',
  low: 'Low severity',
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

// Typed reads off the (untyped) fix payload snapshot.
function pstr(p: Record<string, unknown>, key: string): string | undefined {
  const v = p[key];
  return typeof v === 'string' ? v : undefined;
}

function plist(p: Record<string, unknown>, key: string): string[] {
  const v = p[key];
  return Array.isArray(v) ? v.filter((x): x is string => typeof x === 'string') : [];
}

export function ModuleReviewPanel({ runSlug, module, headers }: Props) {
  const [reviews, setReviews] = useState<ReviewSummary[]>([]);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [detail, setDetail] = useState<ReviewDetail | null>(null);
  const [triggering, setTriggering] = useState(false);
  const [alreadyRunning, setAlreadyRunning] = useState(false);
  const [deleteTarget, setDeleteTarget] = useState<ReviewSummary | null>(null);
  const [downloadingId, setDownloadingId] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);

  // Findings UI state — expansion set survives polling refreshes because it is keyed by
  // stable finding_uid (a poll replaces detail.findings but not this set).
  const [expandedFindings, setExpandedFindings] = useState<Set<string>>(new Set());
  const [suppressedExpanded, setSuppressedExpanded] = useState(false);
  const [applyModal, setApplyModal] = useState<Finding | null>(null);
  const [applyError, setApplyError] = useState<string | null>(null);
  const [applyBusy, setApplyBusy] = useState(false);
  const [manageOpen, setManageOpen] = useState(false);
  const [suppressions, setSuppressions] = useState<Suppression[]>([]);
  const [suppressionDeleteTarget, setSuppressionDeleteTarget] = useState<Suppression | null>(
    null,
  );

  const mountedRef = useRef(true);
  const fetchingRef = useRef(false);
  // Latest selected id, read inside fetchDetail without widening its deps.
  const selectedIdRef = useRef<number | null>(null);
  // Latest detail, read inside swapFinding without widening its deps.
  const detailRef = useRef<ReviewDetail | null>(null);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  useEffect(() => {
    detailRef.current = detail;
  }, [detail]);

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
      setManageOpen(false);
      setSuppressions([]);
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

  // Server-rendered markdown export. The blob download needs the auth header, so we
  // fetch (not a plain <a href>), mint an object URL, click a synthetic anchor, and revoke
  // (mirrors SettingsView.triggerDownload).
  async function exportReview(target: ReviewSummary) {
    setError(null);
    setDownloadingId(target.id);
    try {
      const resp = await fetch(
        `/courses/${runSlug}/module-reviews/${target.id}/export.md`,
        { headers: headers() },
      );
      if (!resp.ok) {
        setError(`Failed to export review (${resp.status}).`);
        return;
      }
      const blob = await resp.blob();
      const date = (target.started_at ?? '').slice(0, 10) || 'unknown';
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `module-review-${module.slug}-${date}.md`;
      a.click();
      URL.revokeObjectURL(url);
    } catch (e) {
      setError(`Failed to export review: ${(e as Error).message}`);
    } finally {
      if (mountedRef.current) setDownloadingId(null);
    }
  }

  function toggleFinding(uid: string) {
    setExpandedFindings((prev) => {
      const next = new Set(prev);
      if (next.has(uid)) next.delete(uid);
      else next.add(uid);
      return next;
    });
  }

  // Replace one finding in the selected review's detail (and keep the history card counts
  // in sync) after a state transition or apply. detailRef avoids a stale closure between
  // sequential clicks.
  function swapFinding(updated: Finding) {
    const base = detailRef.current;
    if (!base) return;
    const findings = base.findings.map((f) =>
      f.finding_uid === updated.finding_uid ? updated : f,
    );
    const suppressed_count = findings.filter((f) => f.state === 'suppressed').length;
    detailRef.current = { ...base, findings, suppressed_count };
    setDetail((prev) =>
      prev && prev.id === base.id ? { ...prev, findings, suppressed_count } : prev,
    );
    setReviews((prev) =>
      prev.map((r) => (r.id === base.id ? { ...r, counts: countsFromFindings(findings) } : r)),
    );
  }

  async function transitionFinding(finding: Finding, action: FindingAction) {
    if (selectedId == null) return;
    setError(null);
    try {
      const resp = await fetch(
        `/courses/${runSlug}/module-reviews/${selectedId}/findings/${finding.id}/${action}`,
        { method: 'POST', headers: headers() },
      );
      if (resp.status === 409) {
        const body = (await resp.json().catch(() => ({}))) as { detail?: string };
        setError(body.detail ?? 'This finding can no longer be changed.');
        return;
      }
      if (!resp.ok) {
        setError(`Action failed (${resp.status}).`);
        return;
      }
      const updated = (await resp.json()) as Finding;
      if (!mountedRef.current) return;
      swapFinding(updated);
    } catch (e) {
      setError(`Action failed: ${(e as Error).message}`);
    }
  }

  async function confirmApply(finding: Finding) {
    if (selectedId == null) return;
    setApplyBusy(true);
    setApplyError(null);
    try {
      const resp = await fetch(
        `/courses/${runSlug}/module-reviews/${selectedId}/findings/${finding.id}/apply`,
        { method: 'POST', headers: headers() },
      );
      if (resp.status === 409) {
        const body = (await resp.json().catch(() => ({}))) as {
          code?: string;
          reason?: string;
        };
        if (body.code === 'precondition_failed') {
          setApplyError(
            body.reason ?? 'The module changed since the review ran; re-run the review.',
          );
        } else {
          setApplyError('This finding has already been applied.');
        }
        return;
      }
      if (resp.status === 400) {
        setApplyError('This finding has no machine-applicable fix.');
        return;
      }
      if (!resp.ok) {
        setApplyError(`Apply failed (${resp.status}).`);
        return;
      }
      const body = (await resp.json()) as { finding: Finding };
      if (!mountedRef.current) return;
      swapFinding(body.finding);
      setApplyModal(null);
      setApplyError(null);
    } catch (e) {
      setApplyError(`Apply failed: ${(e as Error).message}`);
    } finally {
      setApplyBusy(false);
    }
  }

  async function applyFallback(finding: Finding, action: FindingAction) {
    await transitionFinding(finding, action);
    if (!mountedRef.current) return;
    setApplyModal(null);
    setApplyError(null);
  }

  const loadSuppressions = useCallback(async () => {
    try {
      const resp = await fetch(
        `/courses/${runSlug}/modules/${module.id}/review-suppressions`,
        { headers: headers() },
      );
      if (!resp.ok) return;
      const data = (await resp.json()) as Suppression[];
      if (mountedRef.current) setSuppressions(data);
    } catch {
      /* non-critical: leave the list empty */
    }
  }, [runSlug, module.id, headers]);

  function toggleManage() {
    setManageOpen((prev) => {
      const next = !prev;
      if (next) void loadSuppressions();
      return next;
    });
  }

  async function confirmDeleteSuppression(target: Suppression) {
    setSuppressionDeleteTarget(null);
    try {
      const resp = await fetch(
        `/courses/${runSlug}/modules/${module.id}/review-suppressions/${target.id}`,
        { method: 'DELETE', headers: headers() },
      );
      if (!resp.ok && resp.status !== 204) {
        setError(`Failed to delete suppression (${resp.status}).`);
        return;
      }
      if (mountedRef.current) {
        setSuppressions((prev) => prev.filter((s) => s.id !== target.id));
      }
    } catch (e) {
      setError(`Failed to delete suppression: ${(e as Error).message}`);
    }
  }

  const detailForSelected = detail && detail.id === selectedId ? detail : null;
  const activeFindings =
    detailForSelected?.findings.filter((f) => f.state !== 'suppressed') ?? [];
  const suppressedFindings =
    detailForSelected?.findings.filter((f) => f.state === 'suppressed') ?? [];

  function stateBadge(state: string) {
    if (state === 'open') return null;
    return (
      <span className={`finding-state-badge finding-state-badge--${state}`}>{state}</span>
    );
  }

  function renderFixChange(f: Finding) {
    const p = f.fix_payload ?? {};
    const labelFor = (uid: string | undefined) =>
      (uid && f.entity_refs.find((r) => r.uid === uid)?.label) || uid || '(unknown)';

    if (f.fix_kind === 'set_criterion_verb') {
      const label = pstr(p, 'expected_label') ?? labelFor(pstr(p, 'criterion_uid'));
      return (
        <div className="fix-change" data-testid="fix-change">
          <p>
            Set the verb for criterion <strong>{label}</strong>:
          </p>
          <p className="fix-change__diff">
            <code>literal</code> → <code>{pstr(p, 'verb')}</code>
          </p>
        </div>
      );
    }
    if (f.fix_kind === 'update_exercise_targeting') {
      const adds = plist(p, 'add_criterion_uids');
      const removes = plist(p, 'remove_criterion_uids');
      return (
        <div className="fix-change" data-testid="fix-change">
          <p>
            Update criterion targeting for exercise{' '}
            <strong>{labelFor(pstr(p, 'exercise_uid'))}</strong>:
          </p>
          {adds.length > 0 && (
            <p className="fix-change__add">Add: {adds.map(labelFor).join(', ')}</p>
          )}
          {removes.length > 0 && (
            <p className="fix-change__remove">Remove: {removes.map(labelFor).join(', ')}</p>
          )}
        </div>
      );
    }
    if (f.fix_kind === 'set_entity_window') {
      const dash = (v: string | undefined) => v || '—';
      return (
        <div className="fix-change" data-testid="fix-change">
          <p>
            Set the availability window for {pstr(p, 'entity_type')}{' '}
            <strong>{labelFor(pstr(p, 'entity_uid'))}</strong>:
          </p>
          <p className="fix-change__diff">
            <span>
              {dash(pstr(p, 'expected_available_from'))} →{' '}
              {dash(pstr(p, 'expected_available_until'))}
            </span>
            {' becomes '}
            <span>
              {dash(pstr(p, 'proposed_available_from'))} →{' '}
              {dash(pstr(p, 'proposed_available_until'))}
            </span>
          </p>
        </div>
      );
    }
    return (
      <p className="fix-change" data-testid="fix-change">
        This finding has a machine-applicable fix.
      </p>
    );
  }

  function renderFinding(f: Finding) {
    const expanded = expandedFindings.has(f.finding_uid);
    const canApply = Boolean(f.fix_kind) && f.state !== 'applied';
    const canResolve = f.state === 'open' || f.state === 'suppressed';
    const canAccept =
      f.state === 'open' || f.state === 'resolved' || f.state === 'suppressed';
    const canReopen =
      f.state === 'resolved' || f.state === 'accepted' || f.state === 'suppressed';
    return (
      <div
        key={f.finding_uid}
        data-testid="finding-card"
        data-finding-uid={f.finding_uid}
        className="finding-card"
      >
        <div className="finding-card__meta">
          <span className={`finding-sev-badge finding-sev-badge--${f.severity}`}>
            {f.severity}
          </span>
          <span className="finding-check-chip">{CHECK_LABEL[f.check_code] ?? f.check_code}</span>
          <span className="finding-source-chip">{SOURCE_LABEL[f.source] ?? f.source}</span>
          {stateBadge(f.state)}
        </div>

        <button
          type="button"
          className="finding-card__title"
          aria-expanded={expanded}
          onClick={() => toggleFinding(f.finding_uid)}
        >
          {f.title}
        </button>

        {f.entity_refs.length > 0 && (
          <div className="finding-entities">
            {f.entity_refs.map((r, i) => (
              <span
                key={`${r.uid}:${i}`}
                className={
                  r.exists
                    ? 'finding-entity-chip'
                    : 'finding-entity-chip finding-entity-chip--deleted'
                }
              >
                {r.label}
                {!r.exists && ' (deleted)'}
              </span>
            ))}
          </div>
        )}

        {expanded && (
          <div className="finding-body" data-testid={`finding-body-${f.finding_uid}`}>
            <div
              className="finding-explanation"
              dangerouslySetInnerHTML={{ __html: renderMarkdown(f.explanation) }}
            />
            {f.proposed_resolution && (
              <>
                <span className="finding-body__label">Proposed resolution</span>
                <div
                  className="finding-resolution"
                  dangerouslySetInnerHTML={{
                    __html: renderMarkdown(f.proposed_resolution),
                  }}
                />
              </>
            )}
            {f.state === 'applied' && f.applied_result && (
              <p className="finding-applied-note">✓ Fix applied.</p>
            )}
          </div>
        )}

        <div className="finding-actions">
          {canApply && (
            <button
              type="button"
              className="btn-secondary btn-sm"
              onClick={() => {
                setApplyError(null);
                setApplyModal(f);
              }}
            >
              Apply
            </button>
          )}
          {canResolve && (
            <button
              type="button"
              className="btn-secondary btn-sm"
              onClick={() => void transitionFinding(f, 'resolve')}
            >
              Resolve
            </button>
          )}
          {canAccept && (
            <button
              type="button"
              className="btn-secondary btn-sm"
              title="Suppresses this finding in future reviews of this module"
              onClick={() => void transitionFinding(f, 'accept')}
            >
              Accept (won&apos;t fix)
            </button>
          )}
          {canReopen && (
            <button
              type="button"
              className="btn-secondary btn-sm"
              onClick={() => void transitionFinding(f, 'reopen')}
            >
              Reopen
            </button>
          )}
        </div>
      </div>
    );
  }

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
                    items={[
                      {
                        label:
                          downloadingId === r.id ? 'Downloading…' : 'Export markdown',
                        onClick: () => void exportReview(r),
                      },
                      { label: 'Delete', onClick: () => setDeleteTarget(r) },
                    ]}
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

              <div className="findings-list" data-testid="findings-list">
                {activeFindings.length === 0 && (
                  <p className="empty-state">No open findings.</p>
                )}
                {SEVERITY_ORDER.map((sev) => {
                  const items = activeFindings.filter((f) => f.severity === sev);
                  if (items.length === 0) return null;
                  return (
                    <div key={sev} className="finding-group">
                      <h4
                        data-testid={`severity-group-${sev}`}
                        className={`finding-group__head finding-group__head--${sev}`}
                      >
                        {SEVERITY_LABEL[sev]} ({items.length})
                      </h4>
                      {items.map(renderFinding)}
                    </div>
                  );
                })}
              </div>

              {suppressedFindings.length > 0 && (
                <div className="suppressed-row">
                  <button
                    type="button"
                    data-testid="suppressed-row-toggle"
                    className="suppressed-row__toggle"
                    aria-expanded={suppressedExpanded}
                    onClick={() => setSuppressedExpanded((v) => !v)}
                  >
                    {suppressedExpanded ? '▾' : '▸'} {suppressedFindings.length} suppressed
                    finding{suppressedFindings.length === 1 ? '' : 's'}
                  </button>
                  {suppressedExpanded && (
                    <div className="suppressed-row__body">
                      {suppressedFindings.map(renderFinding)}
                    </div>
                  )}
                </div>
              )}

              <div className="suppression-manager-wrap">
                <button
                  type="button"
                  className="btn-link"
                  aria-expanded={manageOpen}
                  onClick={toggleManage}
                >
                  Manage accepted findings
                </button>
                {manageOpen && (
                  <div className="suppression-manager" data-testid="suppression-manager">
                    <p className="course-help">
                      Accepted findings are suppressed in future reviews of this module.
                      Deleting a suppression here lets the finding re-surface.
                    </p>
                    {suppressions.length === 0 ? (
                      <p className="empty-state">No accepted findings.</p>
                    ) : (
                      <ul className="suppression-list">
                        {suppressions.map((s) => (
                          <li key={s.id} className="suppression-list__item">
                            <span className="finding-check-chip">
                              {CHECK_LABEL[s.check_code] ?? s.check_code}
                            </span>
                            <span className="suppression-list__title">{s.title}</span>
                            <span className="suppression-list__date">
                              {formatTimestamp(s.created_at)}
                            </span>
                            <button
                              type="button"
                              className="btn-danger btn-sm"
                              onClick={() => setSuppressionDeleteTarget(s)}
                            >
                              Delete
                            </button>
                          </li>
                        ))}
                      </ul>
                    )}
                  </div>
                )}
              </div>
            </div>
          )}
        </div>
      </div>

      {applyModal && (
        <div className="modal-overlay">
          <div className="modal" role="dialog" aria-modal="true" aria-label="Apply fix">
            <h2>Apply fix</h2>
            {renderFixChange(applyModal)}
            {applyError && <p className="error-message">{applyError}</p>}
            <div className="modal-actions">
              {applyError ? (
                <>
                  <button
                    type="button"
                    className="btn-secondary"
                    onClick={() => void applyFallback(applyModal, 'resolve')}
                  >
                    Resolve instead
                  </button>
                  <button
                    type="button"
                    className="btn-secondary"
                    onClick={() => void applyFallback(applyModal, 'accept')}
                  >
                    Accept instead
                  </button>
                  <button
                    type="button"
                    className="btn-secondary"
                    onClick={() => {
                      setApplyModal(null);
                      setApplyError(null);
                    }}
                  >
                    Close
                  </button>
                </>
              ) : (
                <>
                  <button
                    type="button"
                    className="btn-secondary"
                    onClick={() => setApplyModal(null)}
                  >
                    Cancel
                  </button>
                  <button
                    type="button"
                    className="btn-primary"
                    disabled={applyBusy}
                    onClick={() => void confirmApply(applyModal)}
                  >
                    Confirm apply
                  </button>
                </>
              )}
            </div>
          </div>
        </div>
      )}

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

      {suppressionDeleteTarget && (
        <ConfirmDeleteModal
          title="Delete suppression"
          itemLabel={`the accepted finding “${suppressionDeleteTarget.title}”`}
          onConfirm={() => void confirmDeleteSuppression(suppressionDeleteTarget)}
          onBack={() => setSuppressionDeleteTarget(null)}
        />
      )}
    </section>
  );
}

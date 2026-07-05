import { useEffect, useState } from 'react';
import { EvidenceModal } from '../components/manager/EvidenceModal';
import { getToken } from '../lib/auth';
import { navigate } from '../lib/navigate';

const API_BASE = import.meta.env.VITE_API_URL ?? '';

type IssueReport = {
  id: number;
  user_id: string;
  username: string;
  exercise_id: number | null;
  exercise_title: string | null;
  conv_id: string | null;
  topic_uid: string | null;
  title: string;
  description: string | null;
  read_at: string | null;
  created_at: string;
};

function authHeaders(contentType = false): HeadersInit {
  const token = getToken();
  return {
    ...(contentType ? { 'Content-Type': 'application/json' } : {}),
    ...(token ? { Authorization: `Bearer ${token}` } : {}),
  };
}

function sortNewestFirst(reports: IssueReport[]): IssueReport[] {
  return [...reports].sort((a, b) => b.created_at.localeCompare(a.created_at));
}

export function IssueReportsView() {
  const [reports, setReports] = useState<IssueReport[]>([]);
  const [expandedId, setExpandedId] = useState<number | null>(null);
  const [evidenceTarget, setEvidenceTarget] = useState<IssueReport | null>(null);

  useEffect(() => {
    let cancelled = false;
    fetch(`${API_BASE}/manager/issue-reports`, { headers: authHeaders() })
      .then((resp) => {
        if (!resp.ok) throw new Error(`Failed to load issue reports: ${resp.status}`);
        return resp.json() as Promise<IssueReport[]>;
      })
      .then((data) => {
        if (!cancelled) setReports(sortNewestFirst(data));
      })
      .catch(() => {
        if (!cancelled) setReports([]);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  async function setRead(report: IssueReport, read: boolean) {
    const readAt = read ? new Date().toISOString() : null;
    setReports((prev) =>
      prev.map((item) => (item.id === report.id ? { ...item, read_at: readAt } : item)),
    );

    try {
      const resp = await fetch(`${API_BASE}/manager/issue-reports/${report.id}`, {
        method: 'PATCH',
        headers: authHeaders(true),
        body: JSON.stringify({ read }),
      });
      if (resp?.ok) {
        const updated = await resp.json() as IssueReport;
        setReports((prev) =>
          prev.map((item) => (item.id === report.id ? { ...item, ...updated } : item)),
        );
      }
    } catch {
      // Keep the optimistic read state; the next load will reconcile.
    }
  }

  function toggleReport(report: IssueReport) {
    setExpandedId((current) => (current === report.id ? null : report.id));
    if (!report.read_at) {
      void setRead(report, true);
    }
  }

  return (
    <div className="issue-reports-view">
      <header className="exercise-list-view__header">
        <button className="btn-secondary btn-sm" onClick={() => navigate('manager-home')}>
          Back
        </button>
        <h2>Issue Reports</h2>
      </header>

      <main className="issue-reports-view__main">
        {reports.length === 0 ? (
          <p className="text-muted">No issue reports.</p>
        ) : (
          <div className="issue-reports-list">
            {reports.map((report) => {
              const expanded = expandedId === report.id;
              return (
                <article
                  key={report.id}
                  className={`issue-report-card ${report.read_at ? 'issue-report-card--read' : 'issue-report-card--unread'}`}
                >
                  <button
                    type="button"
                    className="issue-report-card__summary"
                    aria-label={`Issue report ${report.title}`}
                    aria-expanded={expanded}
                    onClick={() => toggleReport(report)}
                  >
                    <span className="issue-report-card__title">{report.title}</span>
                    <span className="issue-report-card__meta">{report.username}</span>
                    {report.exercise_title && (
                      <span className="issue-report-card__meta">{report.exercise_title}</span>
                    )}
                  </button>
                  {expanded && (
                    <div className="issue-report-card__details">
                      <p>{report.description || 'No description provided.'}</p>
                      {report.topic_uid && <p className="text-muted">Topic: {report.topic_uid}</p>}
                      <div className="modal-actions">
                        <button
                          className="btn-secondary"
                          disabled={!report.conv_id}
                          onClick={() => report.conv_id && setEvidenceTarget(report)}
                        >
                          View session
                        </button>
                        <button
                          className="btn-secondary"
                          onClick={() => { void setRead(report, false); }}
                        >
                          Mark unread
                        </button>
                      </div>
                    </div>
                  )}
                </article>
              );
            })}
          </div>
        )}
      </main>

      {evidenceTarget?.conv_id && (
        <EvidenceModal
          convId={evidenceTarget.conv_id}
          userId={evidenceTarget.user_id}
          initialTab="transcript"
          onClose={() => setEvidenceTarget(null)}
        />
      )}
    </div>
  );
}

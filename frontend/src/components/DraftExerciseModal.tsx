import { useBackdropClose } from '../hooks/useBackdropClose';
import { ObjectivePicker, type PickableObjective } from './ObjectivePicker';

// Modal for AI-drafting a candidate exercise. The manager picks the objectives
// and mastery criteria to target (reusing the criteria-mode ObjectivePicker) and
// a subject hint — or, for an exercise that targets no objective, the subject
// alone. Submitting calls the backend drafter, whose result populates the
// creation form. The kind is fixed to the form's active tab.

export type DraftKind = 'ta_office_hours' | 'pair_coding' | 'broken_code' | 'predict_run';

const KIND_LABELS: Record<DraftKind, string> = {
  ta_office_hours: 'TA office hours',
  pair_coding: 'pair coding',
  broken_code: 'broken code',
  predict_run: 'predict & run',
};

type Props = {
  kind: DraftKind;
  objectives: PickableObjective[];
  modules: { id: number; title: string; position?: number }[];
  selectedModuleId: number | null;
  // slug -> selected criterion_uids; key presence marks the objective as targeted.
  selection: Record<string, string[]>;
  subject: string;
  drafting: boolean;
  error: string | null;
  hasCourseRun: boolean;
  onToggle: (objective: PickableObjective, checked: boolean) => void;
  onToggleCriterion: (objective: PickableObjective, criterionUid: string, checked: boolean) => void;
  onSelectExcluded: (objective: PickableObjective) => void;
  onChangeSubject: (value: string) => void;
  onCancel: () => void;
  onDraft: () => void;
};

export function DraftExerciseModal({
  kind,
  objectives,
  modules,
  selectedModuleId,
  selection,
  subject,
  drafting,
  error,
  hasCourseRun,
  onToggle,
  onToggleCriterion,
  onSelectExcluded,
  onChangeSubject,
  onCancel,
  onDraft,
}: Props) {
  // An exercise may target no objective, so a subject alone is enough to draft.
  const nothingToDraftFrom = Object.keys(selection).length === 0 && !subject.trim();
  // Dismissal is disabled while a draft is in flight.
  const backdrop = useBackdropClose(drafting ? undefined : onCancel);
  return (
    <div className="modal-overlay" {...backdrop}>
      <div
        className="modal modal--wide"
        role="dialog"
        aria-modal="true"
        aria-label="Draft exercise with AI"
      >
        <h2>Draft a {KIND_LABELS[kind]} exercise with AI</h2>
        <p className="exercise-card__meta">
          Pick the objectives and mastery criteria to target — or leave them all unticked and
          describe the exercise in the subject hint, for one that targets no objective. The draft
          populates the form below, where you can edit it before saving.
        </p>

        {!hasCourseRun ? (
          <p className="error-message">
            Select a course run with approved objectives in the form before drafting.
          </p>
        ) : objectives.length === 0 ? (
          <p className="exercise-card__meta">This course run has no approved objectives yet.</p>
        ) : (
          <div className="objectives-field">
            <span className="topics-field__label">Approved objectives</span>
            <ObjectivePicker
              objectives={objectives}
              modules={modules}
              selectedModuleId={selectedModuleId}
              selection={selection}
              onToggle={onToggle}
              onToggleCriterion={onToggleCriterion}
              onSelectExcluded={onSelectExcluded}
            />
          </div>
        )}

        <label>
          <span className="label-header">
            Subject hint{Object.keys(selection).length === 0 ? ' (required with no objectives)' : ' (optional)'}
          </span>
          <textarea
            aria-label="Subject hint"
            value={subject}
            onChange={(e) => onChangeSubject(e.target.value)}
            placeholder="e.g. use a bioinformatics example"
          />
        </label>

        {error && <p className="error-message">{error}</p>}

        <div className="modal-actions">
          <button className="btn-secondary" type="button" onClick={onCancel} disabled={drafting}>
            Cancel
          </button>
          <button
            className="btn-primary"
            type="button"
            onClick={onDraft}
            disabled={drafting || nothingToDraftFrom}
          >
            {drafting ? 'Drafting…' : 'Draft'}
          </button>
        </div>
      </div>
    </div>
  );
}

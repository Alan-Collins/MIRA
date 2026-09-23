import { isoToLocalInput, localInputToIso } from '../../lib/datetime';

/**
 * The assignment form's fields, shared by "Add assignment" and the edit modal.
 *
 * Dates are held as `datetime-local` wall-clock values and converted to
 * offset-bearing ISO in the course timezone on save — the backend rejects
 * anything it cannot parse, and a free-text date once broke every mentor
 * lookup of the course.
 */

export type AssignmentFormState = {
  title: string;
  synopsis: string;
  // Comma-separated in the form; a list on the wire.
  aliases: string;
  release_at: string;
  due_at: string;
  solution_visible_from: string;
  prompt_body: string;
  solution_body: string;
  pre_due_help_policy: string;
  post_due_help_policy: string;
};

export type AssignmentRecordLike = {
  title: string;
  synopsis: string;
  aliases: string[];
  release_at: string | null;
  due_at: string | null;
  solution_visible_from: string | null;
  prompt_body: string;
  solution_body: string | null;
  pre_due_help_policy: string;
  post_due_help_policy: string;
};

const DATE_FIELDS = ['release_at', 'due_at', 'solution_visible_from'] as const;
type DateField = (typeof DATE_FIELDS)[number];

const DATE_LABELS: Record<DateField, string> = {
  release_at: 'Release at',
  due_at: 'Due at',
  solution_visible_from: 'Solution visible from',
};

export const EMPTY_ASSIGNMENT_FORM: AssignmentFormState = {
  title: '',
  synopsis: '',
  aliases: '',
  release_at: '',
  due_at: '',
  solution_visible_from: '',
  prompt_body: '',
  solution_body: '',
  pre_due_help_policy: '',
  post_due_help_policy: '',
};

/** A stored date the picker can show; anything else predates validation. */
function isReadableIso(value: string): boolean {
  return /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}/.test(value);
}

/** Stored dates the picker cannot represent, keyed by field. */
export function unreadableDates(record: AssignmentRecordLike): Partial<Record<DateField, string>> {
  const out: Partial<Record<DateField, string>> = {};
  for (const field of DATE_FIELDS) {
    const value = record[field];
    if (value && !isReadableIso(value)) out[field] = value;
  }
  return out;
}

/**
 * Form state for editing a saved assignment. `fallbackSynopsis` (the index's
 * overview) seeds an assignment saved before the synopsis was required, so the
 * manager edits a draft rather than writing one from nothing.
 */
export function assignmentToForm(
  record: AssignmentRecordLike,
  timeZone: string,
  fallbackSynopsis = '',
): AssignmentFormState {
  const date = (value: string | null) => (value && isReadableIso(value) ? isoToLocalInput(value, timeZone) : '');
  return {
    title: record.title,
    synopsis: record.synopsis || fallbackSynopsis,
    aliases: (record.aliases ?? []).join(', '),
    release_at: date(record.release_at),
    due_at: date(record.due_at),
    solution_visible_from: date(record.solution_visible_from),
    prompt_body: record.prompt_body,
    solution_body: record.solution_body ?? '',
    pre_due_help_policy: record.pre_due_help_policy,
    post_due_help_policy: record.post_due_help_policy,
  };
}

export function assignmentFormToPayload(form: AssignmentFormState, timeZone: string) {
  return {
    ...form,
    aliases: form.aliases.split(',').map((name) => name.trim()).filter(Boolean),
    release_at: localInputToIso(form.release_at, timeZone),
    due_at: localInputToIso(form.due_at, timeZone),
    solution_visible_from: localInputToIso(form.solution_visible_from, timeZone),
  };
}

function wordCount(text: string): number {
  return text.trim() ? text.trim().split(/\s+/).length : 0;
}

export function AssignmentFields({
  value,
  onChange,
  timeZone,
  unreadable = {},
}: {
  value: AssignmentFormState;
  onChange: (next: AssignmentFormState) => void;
  timeZone: string;
  unreadable?: Partial<Record<DateField, string>>;
}) {
  const set = (field: keyof AssignmentFormState) => (e: { target: { value: string } }) =>
    onChange({ ...value, [field]: e.target.value });
  return (
    <>
      <label>
        Assignment title
        <input value={value.title} onChange={set('title')} required />
      </label>
      <label>
        Synopsis
        <input value={value.synopsis} onChange={set('synopsis')} maxLength={200} required />
        <span className="slug-preview">
          About 10 words on what the student does, e.g. “Extend find_homologs.sh to find genes in a
          BED file”. The mentor uses it to tell assignments apart ({wordCount(value.synopsis)} words).
        </span>
      </label>
      <label>
        Also known as
        <input value={value.aliases} onChange={set('aliases')} placeholder="Exercise 4, HW4" />
        <span className="slug-preview">Other names students use for it, separated by commas.</span>
      </label>
      {DATE_FIELDS.map((field) => (
        <label key={field}>
          {DATE_LABELS[field]}
          <input type="datetime-local" value={value[field]} onChange={set(field)} />
          {unreadable[field] && (
            <span className="field-warning">
              The stored value “{unreadable[field]}” could not be read. Pick the date again, or it
              will be cleared when you save.
            </span>
          )}
        </label>
      ))}
      <p className="slug-preview">Times are in the course timezone ({timeZone}).</p>
      <label>
        Assignment prompt
        <textarea value={value.prompt_body} onChange={set('prompt_body')} required />
      </label>
      <label>
        Solution body
        <textarea value={value.solution_body} onChange={set('solution_body')} />
      </label>
      <label>
        Pre-due help policy
        <textarea value={value.pre_due_help_policy} onChange={set('pre_due_help_policy')} />
        <span className="slug-preview">
          What you write replaces the default, which is: help with anything, but the student leads
          and does the thinking. Leave blank to use it.
        </span>
      </label>
      <label>
        Post-due help policy
        <textarea value={value.post_due_help_policy} onChange={set('post_due_help_policy')} />
        <span className="slug-preview">
          Replaces the default, which is: discuss the solution fully and review the student's work.
        </span>
      </label>
    </>
  );
}

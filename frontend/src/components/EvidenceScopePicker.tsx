import { HelpIcon } from './HelpIcon';

// The exercise's observed-only evidence scope: sections and modules (by slug)
// whose started objectives a session is scored against only when it actually
// shows them. Distinct from targeting — a targeted objective is scored every
// session, not_observed included. An empty scope is not "nothing": it means the
// sections of the targeted objectives, or, for an exercise targeting none, its
// own section — which is why the default is spelled out rather than left blank.

export type EvidenceScopeValue = { sections: string[]; modules: string[] };

type ScopeSection = { id: number; slug: string; title: string };
type ScopeModule = { id: number; slug: string; title: string; section_id: number };

type Props = {
  sections: ScopeSection[];
  modules: ScopeModule[];
  value: EvidenceScopeValue;
  // Whether the exercise targets any objective, which decides what an empty
  // scope falls back to.
  targeting: boolean;
  // The title of the section the exercise's own module belongs to, if any.
  ownSectionTitle: string | null;
  onChange: (value: EvidenceScopeValue) => void;
};

function toggled(list: string[], slug: string, checked: boolean): string[] {
  if (checked) return list.includes(slug) ? list : [...list, slug];
  return list.filter((s) => s !== slug);
}

function defaultDescription(targeting: boolean, ownSectionTitle: string | null): string {
  if (targeting) {
    return 'Nothing selected: sessions are also scored, when they show it, on objectives from the sections of the targeted objectives.';
  }
  if (ownSectionTitle) {
    return `Nothing selected: this exercise targets no objective, so sessions are scored only on what they show, against the “${ownSectionTitle}” section.`;
  }
  return 'Nothing selected: this exercise targets no objective and has no module, so sessions are scored only on what they show, against every active objective in the course run.';
}

export function EvidenceScopePicker({
  sections,
  modules,
  value,
  targeting,
  ownSectionTitle,
  onChange,
}: Props) {
  const isEmpty = value.sections.length === 0 && value.modules.length === 0;
  return (
    <div className="objectives-field evidence-scope">
      <span className="topics-field__label">
        Evidence scope (observed only)
        <HelpIcon text="Sections and modules whose objectives this exercise's sessions are scored against only when the student actually shows them — no 'not observed' is ever recorded for these. Use it when useful evidence lives outside the targeted objectives: an AI-assisted development exercise filed under Python whose probe scripts are Bash, say. Targeted objectives above are scored every session regardless." />
      </span>
      <p className="exercise-card__meta">
        {isEmpty
          ? defaultDescription(targeting, ownSectionTitle)
          : 'Sessions are also scored, when they show it, on objectives from the sections and modules selected here.'}
      </p>
      {sections.map((section) => {
        const sectionChosen = value.sections.includes(section.slug);
        const sectionModules = modules.filter((m) => m.section_id === section.id);
        return (
          <fieldset key={section.id} className="evidence-scope__section">
            <label className="checkbox-label">
              <input
                type="checkbox"
                checked={sectionChosen}
                aria-label={`Whole section: ${section.title}`}
                onChange={(e) =>
                  onChange({ ...value, sections: toggled(value.sections, section.slug, e.target.checked) })
                }
              />
              <span>Whole section: {section.title}</span>
            </label>
            {sectionModules.map((module) => (
              <label key={module.id} className="checkbox-label evidence-scope__module">
                <input
                  type="checkbox"
                  checked={sectionChosen || value.modules.includes(module.slug)}
                  disabled={sectionChosen}
                  aria-label={module.title}
                  onChange={(e) =>
                    onChange({ ...value, modules: toggled(value.modules, module.slug, e.target.checked) })
                  }
                />
                <span>{module.title}</span>
              </label>
            ))}
          </fieldset>
        );
      })}
    </div>
  );
}

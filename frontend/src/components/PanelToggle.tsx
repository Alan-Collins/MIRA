export interface PanelToggleOption<K extends string = string> {
  key: K;
  label: string;
}

interface PanelToggleProps<K extends string = string> {
  options: PanelToggleOption<K>[];
  value: K;
  onChange: (key: K) => void;
}

/**
 * A compact segmented control used on phones to switch which single panel is
 * visible (e.g. `Code | Chat` in exercise views, `History | Chat` in the mentor
 * view). Desktop layouts show the panels side by side and do not render this.
 */
export function PanelToggle<K extends string = string>({ options, value, onChange }: PanelToggleProps<K>) {
  return (
    <div className="panel-toggle" role="group">
      {options.map((opt) => {
        const active = opt.key === value;
        return (
          <button
            key={opt.key}
            type="button"
            className={`panel-toggle__btn${active ? ' active' : ''}`}
            aria-pressed={active}
            onClick={() => {
              if (!active) onChange(opt.key);
            }}
          >
            {opt.label}
          </button>
        );
      })}
    </div>
  );
}

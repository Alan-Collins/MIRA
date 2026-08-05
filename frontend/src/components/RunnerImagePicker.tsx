import type { RunnerImageSummary } from '../lib/runnerImages';

export interface RunnerImagePickerProps {
  images: RunnerImageSummary[];
  value: number | null;
  onChange: (next: number | null) => void;
  label: string;
  /**
   * What the empty option means here, when the parent supplies an image —
   * e.g. "Pandas Lab (from section 'Data Analysis')". Shows the manager whether
   * they are accepting an inherited default or overriding one.
   */
  inheritedLabel?: string;
  disabled?: boolean;
  hint?: string;
}

/**
 * Sandbox-image selector, used at section, module and exercise level.
 *
 * Only *ready* images are ever passed in: a draft or failed image would fall
 * back to the default at run time, so offering it would read as the picker
 * lying rather than as a build that has not happened yet.
 */
export function RunnerImagePicker({
  images,
  value,
  onChange,
  label,
  inheritedLabel,
  disabled = false,
  hint,
}: RunnerImagePickerProps) {
  // A stored selection can outlive the image being selectable (deleted, or
  // gone missing from the daemon). Surface it explicitly rather than letting
  // the select silently snap back to "inherit".
  const dangling = value !== null && !images.some((i) => i.id === value);

  return (
    <label className="runner-image-picker">
      <span>{label}</span>
      <select
        aria-label={label}
        value={value === null ? '' : String(value)}
        disabled={disabled}
        onChange={(e) => onChange(e.target.value === '' ? null : Number(e.target.value))}
      >
        <option value="">{inheritedLabel ?? 'Default image'}</option>
        {images.map((image) => (
          <option key={image.id} value={image.id}>
            {image.title}
            {image.packages.length > 0 ? ` — ${image.packages.join(', ')}` : ''}
          </option>
        ))}
        {dangling && <option value={String(value)}>Unavailable image (#{value})</option>}
      </select>
      {hint && <small>{hint}</small>}
    </label>
  );
}

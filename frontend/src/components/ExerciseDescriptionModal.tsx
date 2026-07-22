import { useBackdropClose } from '../hooks/useBackdropClose';
import { renderMarkdown } from '../lib/markdown';

interface ExerciseDescriptionModalProps {
  description: string;
  onClose: () => void;
}

/**
 * The "About" modal shown during a live exercise. Managers author the
 * description as markdown, so headings, lists, code fences and tables all
 * render — `.help-content` supplies the shared markdown styling.
 */
export function ExerciseDescriptionModal({ description, onClose }: ExerciseDescriptionModalProps) {
  const backdrop = useBackdropClose(onClose);

  return (
    <div className="modal-overlay" {...backdrop}>
      <div className="modal modal--description" role="dialog" aria-modal="true" aria-label="Exercise">
        <div className="modal-header">
          <h3>Exercise</h3>
          <button className="btn-icon" aria-label="Close" onClick={onClose}>×</button>
        </div>
        <article
          className="help-content exercise-description"
          dangerouslySetInnerHTML={{ __html: renderMarkdown(description) }}
        />
      </div>
    </div>
  );
}

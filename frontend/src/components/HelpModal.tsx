import { useBackdropClose } from '../hooks/useBackdropClose';
import { navigate } from '../lib/navigate';
import { renderMarkdown } from '../lib/markdown';
import { getHelpTopic, type HelpTopicId } from '../help/registry';

interface HelpModalProps {
  topicId: HelpTopicId;
  onClose: () => void;
}

export function HelpModal({ topicId, onClose }: HelpModalProps) {
  const backdrop = useBackdropClose(onClose);
  const topic = getHelpTopic(topicId);
  if (!topic) return null;

  function openFullHelp() {
    onClose();
    navigate('help', { section: topicId });
  }

  return (
    <div className="modal-overlay" {...backdrop}>
      <div
        className="modal help-modal"
        role="dialog"
        aria-modal="true"
        aria-label={`Help: ${topic.title}`}
      >
        <div className="modal-header">
          <h3>Help</h3>
          <button className="btn-icon" aria-label="Close help" onClick={onClose}>×</button>
        </div>
        <article
          className="help-content help-modal-content"
          dangerouslySetInnerHTML={{ __html: renderMarkdown(topic.body) }}
        />
        <div className="modal-actions">
          <button className="btn-secondary" onClick={openFullHelp}>Open full help</button>
          <button className="btn-primary" onClick={onClose}>Close</button>
        </div>
      </div>
    </div>
  );
}

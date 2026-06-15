import { useState } from 'react';
import { HelpModal } from './HelpModal';
import type { HelpTopicId } from '../help/registry';

interface HelpButtonProps {
  topicId: HelpTopicId;
  /** Accessible label; defaults to "Help for this page". */
  label?: string;
}

export function HelpButton({ topicId, label = 'Help for this page' }: HelpButtonProps) {
  const [open, setOpen] = useState(false);

  return (
    <>
      <button
        type="button"
        className="help-trigger"
        aria-label={label}
        title={label}
        onClick={() => setOpen(true)}
      >
        ?
      </button>
      {open && <HelpModal topicId={topicId} onClose={() => setOpen(false)} />}
    </>
  );
}

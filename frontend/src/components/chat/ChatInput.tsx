import { useRef, useState } from 'react';
import { CapacityRing } from '../CapacityRing';
import { MAX_CHAT_CONTENT_CHARS } from '../../lib/messageLimits';

interface ChatInputProps {
  /**
   * Returning `false` means the message was not sent, and the typed text is
   * kept so it can be fixed and sent again. A turn can be refused for something
   * the box itself cannot see — code attached from the editor that is over its
   * own budget — and clearing the box regardless left the student watching
   * their message appear in the transcript, fail, and be gone.
   */
  onSend: (text: string) => void | boolean;
}

export function ChatInput({ onSend }: ChatInputProps) {
  const [value, setValue] = useState('');
  const textareaRef = useRef<HTMLTextAreaElement>(null);

  function autoGrow() {
    const el = textareaRef.current;
    if (!el) return;
    el.style.height = 'auto';
    el.style.height = Math.min(el.scrollHeight, 120) + 'px';
  }

  function submit() {
    const trimmed = value.trim();
    if (!trimmed) return;
    if (onSend(trimmed) === false) return;
    setValue('');
    queueMicrotask(autoGrow);
  }

  const MAX_LENGTH = MAX_CHAT_CONTENT_CHARS;

  return (
    <div className="chat-input-row">
      <div className="chat-input-wrap">
        <textarea
          ref={textareaRef}
          className="chat-textarea"
          rows={1}
          placeholder="Type a message… (Enter to send, Shift+Enter for newline)"
          maxLength={MAX_LENGTH}
          value={value}
          onChange={(e) => { setValue(e.target.value); autoGrow(); }}
          onKeyDown={(e) => {
            if (e.key === 'Enter' && !e.shiftKey) {
              e.preventDefault();
              submit();
            }
          }}
          autoCorrect="off"
          autoCapitalize="off"
          spellCheck={false}
        />
        <div className="chat-input-meters">
          {value.length > 1800 && (
            <span className={`char-counter${value.length >= MAX_LENGTH ? ' char-counter--limit' : ''}`}>
              {value.length}/{MAX_LENGTH}
            </span>
          )}
          <CapacityRing label="Message" used={value.length} limit={MAX_LENGTH} />
        </div>
      </div>
      <button className="send-btn" onClick={submit} title="Send" disabled={!value.trim()}>
        <svg width="16" height="16" fill="none" stroke="currentColor" strokeWidth="2.2" viewBox="0 0 24 24">
          <line x1="22" y1="2" x2="11" y2="13" />
          <polygon points="22 2 15 22 11 13 2 9 22 2" />
        </svg>
      </button>
    </div>
  );
}

import { useRef, useState } from 'react';

interface ChatInputProps {
  onSend: (text: string) => void;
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
    onSend(trimmed);
    setValue('');
    queueMicrotask(autoGrow);
  }

  const MAX_LENGTH = 2000;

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
        {value.length > 1800 && (
          <span className={`char-counter${value.length >= MAX_LENGTH ? ' char-counter--limit' : ''}`}>
            {value.length}/{MAX_LENGTH}
          </span>
        )}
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

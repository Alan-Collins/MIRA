interface MentorButtonProps {
  onClick: () => void;
}

export function MentorButton({ onClick }: MentorButtonProps) {
  return (
    <div className="mentor-section">
      <button className="mentor-btn" onClick={onClick}>
        <svg width="16" height="16" fill="none" stroke="currentColor" strokeWidth="2" viewBox="0 0 24 24">
          <path
            strokeLinecap="round"
            strokeLinejoin="round"
            d="M8 10h.01M12 10h.01M16 10h.01M9 16H5a2 2 0 01-2-2V6a2 2 0 012-2h14a2 2 0 012 2v8a2 2 0 01-2 2h-5l-5 3v-3z"
          />
        </svg>
        Ask mentor
      </button>
    </div>
  );
}

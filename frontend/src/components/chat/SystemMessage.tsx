interface SystemMessageProps {
  text: string;
  action?: { label: string; exerciseId: number };
  onExerciseLaunch?: (exerciseId: number) => void;
}

export function SystemMessage({ text, action, onExerciseLaunch }: SystemMessageProps) {
  return (
    <div className="msg-system">
      {text}
      {action && onExerciseLaunch && (
        <>
          {' '}
          <button
            type="button"
            className="msg-system__action"
            onClick={() => onExerciseLaunch(action.exerciseId)}
          >
            {action.label}
          </button>
        </>
      )}
    </div>
  );
}

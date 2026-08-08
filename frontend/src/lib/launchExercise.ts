import { getToken } from './auth';
import { getOrCreateConvId, getOrCreateConvIdForPair } from './convId';
import { navigate } from './navigate';

/** Minimal shape needed to launch an exercise into its live session view. */
export type LaunchableExercise = {
  id: number;
  kind: string;
  title: string;
  mode?: string | null;
  updated_at?: string;
  [key: string]: unknown;
};

/**
 * Navigate into an exercise's live session exactly as the exercise library does:
 * TA office hours → persona picker; broken code / pair coding → their session view
 * with the conversation id resolved from storage (so an in-progress session resumes
 * its existing state rather than restarting).
 */
export async function launchExercise(exercise: LaunchableExercise): Promise<void> {
  if (exercise.kind === 'ta_office_hours') {
    navigate('persona-select', { exercise });
    return;
  }
  if (exercise.kind === 'broken_code') {
    const convId = await getOrCreateConvId('broken_code', {
      id: exercise.id,
      updated_at: exercise.updated_at as string,
    });
    navigate('broken-code', { exerciseId: exercise.id, convId, exercise });
    return;
  }
  if (exercise.kind === 'ai_assisted_dev') {
    const convId = await getOrCreateConvId('ai_assisted_dev', {
      id: exercise.id,
      updated_at: exercise.updated_at as string,
    });
    navigate('ai-assisted-dev', { exerciseId: exercise.id, convId, exercise });
    return;
  }
  if (exercise.kind === 'predict_run') {
    const convId = await getOrCreateConvId('predict_run', {
      id: exercise.id,
      updated_at: exercise.updated_at as string,
    });
    navigate('predict-run', { exerciseId: exercise.id, convId, exercise });
    return;
  }
  const mode = (exercise.mode as string | null) ?? 'driver';
  const convId = await getOrCreateConvIdForPair(exercise.id, mode, exercise.updated_at as string);
  navigate('pair-coding', { exerciseId: exercise.id, mode, convId, exercise });
}

type StudentListItem = {
  exercise: LaunchableExercise & { updated_at: string };
  display_title?: string;
  topic_states?: unknown;
};

/**
 * Look up the full student-facing exercise record by id (the My Skills view only
 * carries id/title/kind) and launch it the same way the exercise library would.
 * Returns false when the exercise can't be found for this student.
 */
export async function launchExerciseById(exerciseId: number, kind: string): Promise<boolean> {
  const token = getToken();
  if (!token) return false;
  const resp = await fetch(`/exercises/student-list?kind=${kind}`, {
    headers: { Authorization: `Bearer ${token}` },
  });
  if (!resp.ok) return false;
  const data = (await resp.json()) as { active?: StudentListItem[]; archived?: StudentListItem[] };
  const item = [...(data.active ?? []), ...(data.archived ?? [])].find(
    (it) => it.exercise.id === exerciseId,
  );
  if (!item) return false;
  await launchExercise({
    ...item.exercise,
    title: item.display_title || item.exercise.title,
    topic_states: item.topic_states,
  });
  return true;
}

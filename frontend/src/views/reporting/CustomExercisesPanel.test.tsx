import { describe, it, expect, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

import { CustomExercisesPanel } from './CustomExercisesPanel';
import type { CustomExerciseItem } from './types';
import type { Exercise } from '../../lib/exerciseTypes';

function makeExercise(over: Partial<Exercise> = {}): Exercise {
  return {
    id: 1,
    kind: 'pair_coding',
    title: 'Invariant drill',
    description: 'Work out what holds each time round.',
    manager_prompt: null,
    topics: null,
    ta_topics: [],
    persona_names: null,
    mode: 'driver',
    focus: 'medium',
    starter_code: null,
    starter_code_language: null,
    allow_student_reset: true,
    created_at: '2026-08-01T10:00:00Z',
    updated_at: '2026-08-01T10:00:00Z',
    slug: null,
    course_run_id: 4,
    module_id: 9,
    status: 'available',
    available_from: null,
    available_until: null,
    archived_at: null,
    objective_references: [],
    completion_criteria: null,
    ...over,
  };
}

function makeItem(over: Partial<CustomExerciseItem> = {}): CustomExerciseItem {
  return {
    exercise_id: 1,
    created_at: '2026-08-01T10:00:00Z',
    kind: 'pair_coding',
    mode: 'driver',
    user_id: '7',
    username: 'ada',
    interacted: true,
    details: 'Work out what holds each time round.',
    exercise: makeExercise(),
    objective_labels: {},
    runner_image_title: null,
    scoreable: true,
    promoted_to_exercise_id: null,
    ...over,
  };
}

const noop = () => {};

describe('CustomExercisesPanel', () => {
  it('labels each exercise kind correctly', () => {
    // The Type column read `kind === 'ta_office_hours' ? 'TA Office Hours' : 'Pair
    // Coding'`, so broken_code and predict_run both displayed as Pair Coding.
    render(
      <CustomExercisesPanel
        items={[
          makeItem({ exercise_id: 1, kind: 'broken_code' }),
          makeItem({ exercise_id: 2, kind: 'predict_run' }),
          makeItem({ exercise_id: 3, kind: 'ta_office_hours' }),
          makeItem({ exercise_id: 4, kind: 'pair_coding' }),
        ]}
        courseTimeZone={null}
        onViewSessions={noop}
        onPromote={noop}
        onExport={noop}
      />,
    );
    expect(screen.getByText('Broken code')).toBeInTheDocument();
    expect(screen.getByText('Predict & run')).toBeInTheDocument();
    expect(screen.getByText('TA office hours')).toBeInTheDocument();
    expect(screen.getByText('Pair coding')).toBeInTheDocument();
  });

  it('names the student rather than showing a bare numeric id', () => {
    render(
      <CustomExercisesPanel
        items={[makeItem({ username: 'ada', user_id: '7' })]}
        courseTimeZone={null}
        onViewSessions={noop}
        onPromote={noop}
        onExport={noop}
      />,
    );
    expect(screen.getByText('ada')).toBeInTheDocument();
  });

  it('falls back to the user id when no username resolved', () => {
    render(
      <CustomExercisesPanel
        items={[makeItem({ username: null, user_id: '7' })]}
        courseTimeZone={null}
        onViewSessions={noop}
        onPromote={noop}
        onExport={noop}
      />,
    );
    expect(screen.getByText('7')).toBeInTheDocument();
  });

  it('flags an exercise that can bank no evidence', () => {
    render(
      <CustomExercisesPanel
        items={[makeItem({ scoreable: false })]}
        courseTimeZone={null}
        onViewSessions={noop}
        onPromote={noop}
        onExport={noop}
      />,
    );
    expect(screen.getByText(/not scoreable/i)).toBeInTheDocument();
  });

  it('reveals the grading half of the design when a row is expanded', async () => {
    const user = userEvent.setup();
    render(
      <CustomExercisesPanel
        items={[
          makeItem({
            exercise: makeExercise({
              completion_criteria: 'States the invariant unprompted.',
              hidden_tests: 'def test_ok():\n    assert True\n',
              before_script: 'echo seed > data.txt',
            }),
          }),
        ]}
        courseTimeZone={null}
        onViewSessions={noop}
        onPromote={noop}
        onExport={noop}
      />,
    );
    await user.click(screen.getByRole('button', { name: /invariant drill/i }));
    expect(screen.getByText('States the invariant unprompted.')).toBeInTheDocument();
    expect(screen.getByText(/def test_ok/)).toBeInTheDocument();
    expect(screen.getByText(/echo seed > data.txt/)).toBeInTheDocument();
  });

  it('shows the snippets of a predict-and-run exercise', async () => {
    const user = userEvent.setup();
    render(
      <CustomExercisesPanel
        items={[
          makeItem({
            kind: 'predict_run',
            exercise: makeExercise({
              kind: 'predict_run',
              prediction_items: [
                { item_uid: 'a', language: 'python', code: 'print(1 + 1)' },
                { item_uid: 'b', language: 'bash', code: 'echo hi' },
              ],
            }),
          }),
        ]}
        courseTimeZone={null}
        onViewSessions={noop}
        onPromote={noop}
        onExport={noop}
      />,
    );
    await user.click(screen.getByRole('button', { name: /invariant drill/i }));
    expect(screen.getByText(/print\(1 \+ 1\)/)).toBeInTheDocument();
    expect(screen.getByText(/echo hi/)).toBeInTheDocument();
  });

  it('shows each TA topic with its expected answers', async () => {
    const user = userEvent.setup();
    render(
      <CustomExercisesPanel
        items={[
          makeItem({
            kind: 'ta_office_hours',
            exercise: makeExercise({
              kind: 'ta_office_hours',
              ta_topics: [
                {
                  uid: 't1',
                  question: 'What holds each iteration?',
                  objective_references: [
                    { objective_slug: 'loop-invariants', criterion_uids: [] },
                  ],
                  expected_answers: ['The accumulator holds the running total.'],
                },
              ],
            }),
          }),
        ]}
        courseTimeZone={null}
        onViewSessions={noop}
        onPromote={noop}
        onExport={noop}
      />,
    );
    await user.click(screen.getByRole('button', { name: /invariant drill/i }));
    expect(screen.getByText('What holds each iteration?')).toBeInTheDocument();
    expect(
      screen.getByText('The accumulator holds the running total.'),
    ).toBeInTheDocument();
  });

  it('shows targeted objectives by label, falling back to the slug', async () => {
    const user = userEvent.setup();
    render(
      <CustomExercisesPanel
        items={[
          makeItem({
            exercise: makeExercise({
              objective_references: [
                { objective_slug: 'loop-invariants', criterion_uids: [] },
                { objective_slug: 'unresolved-slug', criterion_uids: [] },
              ],
            }),
            objective_labels: { 'loop-invariants': 'Loop invariants' },
          }),
        ]}
        courseTimeZone={null}
        onViewSessions={noop}
        onPromote={noop}
        onExport={noop}
      />,
    );
    await user.click(screen.getByRole('button', { name: /invariant drill/i }));
    expect(screen.getByText('Loop invariants')).toBeInTheDocument();
    expect(screen.getByText('unresolved-slug')).toBeInTheDocument();
  });

  it('offers the sessions of an exercise a student actually worked', async () => {
    const user = userEvent.setup();
    const onViewSessions = vi.fn();
    render(
      <CustomExercisesPanel
        items={[makeItem({ interacted: true })]}
        courseTimeZone={null}
        onViewSessions={onViewSessions}
        onPromote={noop}
        onExport={noop}
      />,
    );
    await user.click(screen.getByRole('button', { name: /invariant drill/i }));
    await user.click(screen.getByRole('button', { name: /view sessions/i }));
    expect(onViewSessions).toHaveBeenCalledWith(1);
  });

  it('does not offer sessions for an exercise nobody opened', async () => {
    const user = userEvent.setup();
    render(
      <CustomExercisesPanel
        items={[makeItem({ interacted: false })]}
        courseTimeZone={null}
        onViewSessions={noop}
        onPromote={noop}
        onExport={noop}
      />,
    );
    await user.click(screen.getByRole('button', { name: /invariant drill/i }));
    expect(screen.queryByRole('button', { name: /view sessions/i })).toBeNull();
  });

  it('reports an empty report rather than rendering a bare table', () => {
    render(
      <CustomExercisesPanel
        items={[]}
        courseTimeZone={null}
        onViewSessions={noop}
        onPromote={noop}
        onExport={noop}
      />,
    );
    expect(screen.getByText(/no custom exercises yet/i)).toBeInTheDocument();
  });
  it('offers to promote a mentor-authored exercise into the course', async () => {
    const user = userEvent.setup();
    const onPromote = vi.fn();
    const item = makeItem();
    render(
      <CustomExercisesPanel
        items={[item]}
        courseTimeZone={null}
        onViewSessions={noop}
        onPromote={onPromote}
        onExport={noop}
      />,
    );
    await user.click(screen.getByRole('button', { name: /invariant drill/i }));
    await user.click(screen.getByRole('button', { name: /promote to course exercise/i }));
    expect(onPromote).toHaveBeenCalledWith(item);
  });

  it('does not offer to promote an exercise already adopted', async () => {
    // Adopting the same exercise twice would put two copies of it in the course.
    const user = userEvent.setup();
    render(
      <CustomExercisesPanel
        items={[makeItem({ promoted_to_exercise_id: 99 })]}
        courseTimeZone={null}
        onViewSessions={noop}
        onPromote={noop}
        onExport={noop}
      />,
    );
    await user.click(screen.getByRole('button', { name: /invariant drill/i }));
    expect(screen.queryByRole('button', { name: /promote to course exercise/i })).toBeNull();
    expect(screen.getByText(/already promoted/i)).toBeInTheDocument();
  });
  it('offers to export a mentor-authored exercise for another deployment', async () => {
    const user = userEvent.setup();
    const onExport = vi.fn();
    const item = makeItem();
    render(
      <CustomExercisesPanel
        items={[item]}
        courseTimeZone={null}
        onViewSessions={noop}
        onPromote={noop}
        onExport={onExport}
      />,
    );
    await user.click(screen.getByRole('button', { name: /invariant drill/i }));
    await user.click(screen.getByRole('button', { name: /export/i }));
    expect(onExport).toHaveBeenCalledWith(item);
  });

  it('still offers export for an exercise already promoted', async () => {
    // Promotion is local to this deployment; carrying the exercise elsewhere is
    // a separate thing and stays available either way.
    const user = userEvent.setup();
    render(
      <CustomExercisesPanel
        items={[makeItem({ promoted_to_exercise_id: 99 })]}
        courseTimeZone={null}
        onViewSessions={noop}
        onPromote={noop}
        onExport={noop}
      />,
    );
    await user.click(screen.getByRole('button', { name: /invariant drill/i }));
    expect(screen.getByText(/already promoted/i)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /export/i })).toBeInTheDocument();
  });
});

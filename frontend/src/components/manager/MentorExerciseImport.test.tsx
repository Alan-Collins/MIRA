import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

import { MentorExerciseImport } from './MentorExerciseImport';

const mockFetch = vi.fn();
vi.stubGlobal('fetch', mockFetch);

vi.mock('../../lib/auth', () => ({
  getToken: () => 'manager-token',
  authedFetch: (input: RequestInfo | URL, init?: RequestInit) => fetch(input, init),
}));

const COURSES = [
  { id: 4, run_uid: 'run-a', slug: 'run-a', title: 'Run A' },
  { id: 5, run_uid: 'run-b', slug: 'run-b', title: 'Run B' },
];

function json(body: unknown, ok = true, status = 200) {
  return Promise.resolve({ ok, status, json: () => Promise.resolve(body) });
}

async function pickFile() {
  const user = userEvent.setup();
  const file = new File(['zip-bytes'], 'mentor-exercises.zip', {
    type: 'application/zip',
  });
  await user.upload(screen.getByLabelText(/package file/i), file);
  return user;
}

describe('MentorExerciseImport', () => {
  beforeEach(() => {
    mockFetch.mockReset();
  });

  it('previews what the import would create before creating anything', async () => {
    mockFetch.mockImplementation((url: string) => {
      if (String(url).includes('/custom-package/preview')) {
        return json({
          exercises: [
            {
              title: 'Invariant drill',
              slug: 'invariant-drill',
              kind: 'pair_coding',
              renamed_from: null,
              objective_slugs: ['loop-invariants'],
              unmatched_objective_slugs: [],
            },
          ],
        });
      }
      return json({});
    });

    render(<MentorExerciseImport courses={COURSES} onImported={vi.fn()} />);
    const user = await pickFile();
    await user.click(screen.getByRole('button', { name: /preview/i }));

    expect(await screen.findByText('Invariant drill')).toBeInTheDocument();
    // Nothing was imported by previewing.
    expect(
      mockFetch.mock.calls.some(([url]) => String(url).includes('/custom-package/import')),
    ).toBe(false);
  });

  it('warns about objectives the destination run does not have', async () => {
    mockFetch.mockImplementation((url: string) => {
      if (String(url).includes('/custom-package/preview')) {
        return json({
          exercises: [
            {
              title: 'Partly matched',
              slug: 'partly-matched',
              kind: 'pair_coding',
              renamed_from: null,
              objective_slugs: ['loop-invariants'],
              unmatched_objective_slugs: ['recursion'],
            },
          ],
        });
      }
      return json({});
    });

    render(<MentorExerciseImport courses={COURSES} onImported={vi.fn()} />);
    const user = await pickFile();
    await user.click(screen.getByRole('button', { name: /preview/i }));

    expect(await screen.findByText(/recursion/)).toBeInTheDocument();
  });

  it('reports a rename the import had to make', async () => {
    mockFetch.mockImplementation((url: string) => {
      if (String(url).includes('/custom-package/preview')) {
        return json({
          exercises: [
            {
              title: 'Clashing drill (2)',
              slug: 'clashing-drill-2',
              kind: 'pair_coding',
              renamed_from: 'Clashing drill',
              objective_slugs: [],
              unmatched_objective_slugs: [],
            },
          ],
        });
      }
      return json({});
    });

    render(<MentorExerciseImport courses={COURSES} onImported={vi.fn()} />);
    const user = await pickFile();
    await user.click(screen.getByRole('button', { name: /preview/i }));

    expect(await screen.findByText(/renamed from/i)).toBeInTheDocument();
  });

  it('imports into the run the manager chose', async () => {
    mockFetch.mockImplementation((url: string) => {
      if (String(url).includes('/custom-package/import')) {
        return json({ imported: [{ exercise_id: 9, title: 'Invariant drill' }] });
      }
      return json({ exercises: [] });
    });
    const onImported = vi.fn();

    render(<MentorExerciseImport courses={COURSES} onImported={onImported} />);
    const user = await pickFile();
    await user.selectOptions(screen.getByLabelText(/course run/i), '5');
    await user.click(screen.getByRole('button', { name: /^import$/i }));

    await waitFor(() => {
      const call = mockFetch.mock.calls.find(([url]) =>
        String(url).includes('/custom-package/import'),
      );
      expect(call).toBeTruthy();
      const body = JSON.parse((call![1] as RequestInit).body as string);
      expect(body.course_run_id).toBe(5);
    });
    expect(onImported).toHaveBeenCalled();
  });

  it('cannot import before a file is chosen', () => {
    render(<MentorExerciseImport courses={COURSES} onImported={vi.fn()} />);
    expect(screen.getByRole('button', { name: /^import$/i })).toBeDisabled();
  });

  it('surfaces the reason an import was refused', async () => {
    mockFetch.mockImplementation((url: string) => {
      if (String(url).includes('/custom-package/import')) {
        return json({ detail: 'Package contains no exercises' }, false, 422);
      }
      return json({ exercises: [] });
    });

    render(<MentorExerciseImport courses={COURSES} onImported={vi.fn()} />);
    const user = await pickFile();
    await user.click(screen.getByRole('button', { name: /^import$/i }));

    expect(
      await screen.findByText(/Package contains no exercises/),
    ).toBeInTheDocument();
  });
});

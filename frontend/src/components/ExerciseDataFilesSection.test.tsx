import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { ExerciseDataFilesSection } from './ExerciseDataFilesSection';
import { formatBytes } from './exerciseDataFiles';

vi.mock('../lib/auth', () => ({ getToken: () => 'tok' }));

function jsonResp(body: unknown, ok = true, status = 200) {
  return Promise.resolve({
    ok,
    status,
    json: () => Promise.resolve(body),
  } as Response);
}

describe('formatBytes', () => {
  it('formats across units', () => {
    expect(formatBytes(512)).toBe('512 B');
    expect(formatBytes(2048)).toBe('2.0 KB');
    expect(formatBytes(5 * 1024 * 1024)).toBe('5.0 MB');
  });
});

describe('ExerciseDataFilesSection', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it('lists files returned by the API with sizes', async () => {
    vi.spyOn(global, 'fetch').mockReturnValue(
      jsonResp([{ id: 1, filename: 'data.csv', size_bytes: 2048 }]),
    );
    render(<ExerciseDataFilesSection exerciseId={7} />);
    expect(await screen.findByText('data.csv')).toBeInTheDocument();
    expect(screen.getByText('2.0 KB')).toBeInTheDocument();
  });

  it('shows the empty state when there are no files', async () => {
    vi.spyOn(global, 'fetch').mockReturnValue(jsonResp([]));
    render(<ExerciseDataFilesSection exerciseId={7} />);
    expect(await screen.findByText('No data files attached.')).toBeInTheDocument();
  });

  it('uploads a file as multipart and reloads the list', async () => {
    const fetchMock = vi.spyOn(global, 'fetch')
      .mockReturnValueOnce(jsonResp([]))                                   // initial load
      .mockReturnValueOnce(jsonResp({ id: 1, filename: 'a.csv', size_bytes: 3 }, true, 201)) // upload
      .mockReturnValueOnce(jsonResp([{ id: 1, filename: 'a.csv', size_bytes: 3 }]));         // reload
    render(<ExerciseDataFilesSection exerciseId={7} />);
    await screen.findByText('No data files attached.');

    const input = screen.getByLabelText('Upload data file') as HTMLInputElement;
    await userEvent.upload(input, new File(['abc'], 'a.csv', { type: 'text/csv' }));

    expect(await screen.findByText('a.csv')).toBeInTheDocument();
    const uploadCall = fetchMock.mock.calls[1];
    expect(uploadCall[0]).toBe('/exercises/7/files');
    expect((uploadCall[1] as RequestInit).method).toBe('POST');
    expect((uploadCall[1] as RequestInit).body).toBeInstanceOf(FormData);
  });

  it('surfaces a server error detail on a failed upload', async () => {
    vi.spyOn(global, 'fetch')
      .mockReturnValueOnce(jsonResp([]))
      .mockReturnValueOnce(jsonResp({ detail: 'too big' }, false, 413));
    render(<ExerciseDataFilesSection exerciseId={7} />);
    await screen.findByText('No data files attached.');

    const input = screen.getByLabelText('Upload data file') as HTMLInputElement;
    await userEvent.upload(input, new File(['x'], 'big.csv'));

    expect(await screen.findByText('too big')).toBeInTheDocument();
  });

  // Before its first save an exercise has no id to attach files to. Rather than
  // making the manager save a stub and reopen it, the first upload asks the
  // caller for an id — which mints a test-draft row to hold them until the save
  // adopts them.
  describe('before the exercise has been saved', () => {
    it('lists nothing and asks for no id until a file is actually picked', async () => {
      const fetchMock = vi.spyOn(global, 'fetch').mockReturnValue(jsonResp([]));
      const resolveExerciseId = vi.fn();
      render(
        <ExerciseDataFilesSection exerciseId={null} resolveExerciseId={resolveExerciseId} />,
      );
      expect(await screen.findByText('No data files attached.')).toBeInTheDocument();
      expect(fetchMock).not.toHaveBeenCalled();
      expect(resolveExerciseId).not.toHaveBeenCalled();
    });

    it('resolves an id on the first upload and posts against it', async () => {
      const fetchMock = vi.spyOn(global, 'fetch')
        .mockReturnValueOnce(jsonResp({ id: 1, filename: 'a.csv', size_bytes: 3 }, true, 201))
        .mockReturnValueOnce(jsonResp([{ id: 1, filename: 'a.csv', size_bytes: 3 }]));
      const resolveExerciseId = vi.fn().mockResolvedValue(31);
      render(
        <ExerciseDataFilesSection exerciseId={null} resolveExerciseId={resolveExerciseId} />,
      );
      await screen.findByText('No data files attached.');

      const input = screen.getByLabelText('Upload data file') as HTMLInputElement;
      await userEvent.upload(input, new File(['abc'], 'a.csv', { type: 'text/csv' }));

      expect(await screen.findByText('a.csv')).toBeInTheDocument();
      expect(resolveExerciseId).toHaveBeenCalledTimes(1);
      expect(fetchMock.mock.calls[0][0]).toBe('/exercises/31/files');
    });

    it('reports the failure instead of uploading when no id can be made', async () => {
      const fetchMock = vi.spyOn(global, 'fetch').mockReturnValue(jsonResp([]));
      const resolveExerciseId = vi.fn().mockResolvedValue(null);
      render(
        <ExerciseDataFilesSection exerciseId={null} resolveExerciseId={resolveExerciseId} />,
      );
      await screen.findByText('No data files attached.');

      const input = screen.getByLabelText('Upload data file') as HTMLInputElement;
      await userEvent.upload(input, new File(['abc'], 'a.csv'));

      expect(await screen.findByText(/could not attach/i)).toBeInTheDocument();
      expect(fetchMock).not.toHaveBeenCalled();
    });
  });

  it('deletes a file and reloads', async () => {
    const fetchMock = vi.spyOn(global, 'fetch')
      .mockReturnValueOnce(jsonResp([{ id: 9, filename: 'a.csv', size_bytes: 3 }]))
      .mockReturnValueOnce(Promise.resolve({ ok: true, status: 204 } as Response))
      .mockReturnValueOnce(jsonResp([]));
    render(<ExerciseDataFilesSection exerciseId={7} />);
    await screen.findByText('a.csv');

    await userEvent.click(screen.getByLabelText('Delete a.csv'));
    await waitFor(() => expect(screen.getByText('No data files attached.')).toBeInTheDocument());
    const deleteCall = fetchMock.mock.calls[1];
    expect(deleteCall[0]).toBe('/exercises/7/files/9');
    expect((deleteCall[1] as RequestInit).method).toBe('DELETE');
  });
});

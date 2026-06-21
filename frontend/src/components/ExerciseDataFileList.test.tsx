import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import { ExerciseDataFileList } from './ExerciseDataFileList';

vi.mock('../lib/auth', () => ({ getToken: () => 'tok' }));

function jsonResp(body: unknown, ok = true) {
  return Promise.resolve({ ok, status: ok ? 200 : 404, json: () => Promise.resolve(body) } as Response);
}

describe('ExerciseDataFileList', () => {
  beforeEach(() => vi.restoreAllMocks());

  it('renders filenames and sizes from the API', async () => {
    vi.spyOn(global, 'fetch').mockReturnValue(
      jsonResp([{ id: 1, filename: 'data.csv', size_bytes: 2048 }]),
    );
    render(<ExerciseDataFileList exerciseId={5} />);
    expect(await screen.findByText('data.csv')).toBeInTheDocument();
    expect(screen.getByText('2.0 KB')).toBeInTheDocument();
  });

  it('renders nothing when the exercise has no files', async () => {
    vi.spyOn(global, 'fetch').mockReturnValue(jsonResp([]));
    const { container } = render(<ExerciseDataFileList exerciseId={5} />);
    await waitFor(() => expect(container.querySelector('.data-file-list')).toBeNull());
  });

  it('does not fetch when exerciseId is null', () => {
    const fetchMock = vi.spyOn(global, 'fetch').mockReturnValue(jsonResp([]));
    render(<ExerciseDataFileList exerciseId={null} />);
    expect(fetchMock).not.toHaveBeenCalled();
  });
});

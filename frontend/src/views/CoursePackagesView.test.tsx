import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

const mockNavigate = vi.fn();
vi.mock('../lib/navigate', () => ({ navigate: mockNavigate }));

vi.mock('../lib/auth', () => ({
  getToken: () => 'manager-token',
  authedFetch: (input: RequestInfo | URL, init?: RequestInit) => fetch(input, init),
}));

const mockFetch = vi.fn();
vi.stubGlobal('fetch', mockFetch);

type FetchResponse = {
  ok: boolean;
  status: number;
  json: () => Promise<unknown>;
  blob?: () => Promise<Blob>;
};

function makeResponse(body: unknown, ok = true, status = 200): Promise<FetchResponse> {
  return Promise.resolve({ ok, status, json: () => Promise.resolve(body) });
}

function makeBlobResponse(content = 'pkg', ok = true, status = 200) {
  return Promise.resolve({
    ok,
    status,
    json: () => Promise.resolve({}),
    blob: () => Promise.resolve(new Blob([content])),
  });
}

const COURSE_A = {
  id: 1,
  run_uid: 'run_a',
  slug: 'course-a',
  title: 'Course A',
};

const PREVIEW = {
  valid: true,
  target_slug: 'imported-course',
  creates: [{ kind: 'module', slug: 'week-01' }],
  conflicts: [],
  skips: [],
  parse_tree: {
    modules: [{ slug: 'week-01', selected: true }],
    counts: { module: 1 },
  },
};

async function renderView() {
  vi.resetModules();
  const { CoursePackagesView } = await import('./CoursePackagesView');
  return render(<CoursePackagesView />);
}

describe('CoursePackagesView', () => {
  beforeEach(() => {
    mockFetch.mockReset();
    mockNavigate.mockReset();
    vi.stubGlobal('URL', {
      createObjectURL: vi.fn(() => 'blob:export'),
      revokeObjectURL: vi.fn(),
    });
    vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {});
  });

  it('lists course runs and exports a package when the Export button is clicked', async () => {
    mockFetch.mockReturnValueOnce(makeResponse([COURSE_A]));
    mockFetch.mockReturnValueOnce(makeBlobResponse('zipdata'));

    await renderView();
    await waitFor(() => screen.getByRole('button', { name: /export course Course A/i }));

    await userEvent.click(screen.getByRole('button', { name: /export course course a/i }));

    await waitFor(() => {
      const exportCall = mockFetch.mock.calls.find(([u]) => String(u) === '/courses/course-a/package');
      expect(exportCall).toBeTruthy();
    });
  });

  it('previews an import showing creates, with Execute disabled until preview valid and no conflicts', async () => {
    mockFetch.mockReturnValueOnce(makeResponse([COURSE_A]));
    mockFetch.mockReturnValueOnce(makeResponse(PREVIEW));

    await renderView();
    await waitFor(() => screen.getByRole('button', { name: /export course Course A/i }));

    const file = new File(['zipdata'], 'package.zip', { type: 'application/zip' });
    const fileInput = screen.getByLabelText(/^package file$/i) as HTMLInputElement;
    await userEvent.upload(fileInput, file);

    await userEvent.click(screen.getByRole('button', { name: /preview import/i }));

    await waitFor(() => {
      expect(screen.getByRole('heading', { name: /import preview/i })).toBeInTheDocument();
      expect(screen.getByText(/imported-course/)).toBeInTheDocument();
    });
    expect(screen.getByRole('button', { name: /execute import/i })).not.toBeDisabled();
  });

  it('disables Execute import when the preview reports conflicts', async () => {
    mockFetch.mockReturnValueOnce(makeResponse([COURSE_A]));
    mockFetch.mockReturnValueOnce(
      makeResponse({
        ...PREVIEW,
        conflicts: [{ kind: 'module', slug: 'week-01', reason: 'already exists' }],
      }),
    );

    await renderView();
    await waitFor(() => screen.getByRole('button', { name: /export course Course A/i }));

    const file = new File(['zipdata'], 'package.zip', { type: 'application/zip' });
    const fileInput = screen.getByLabelText(/^package file$/i) as HTMLInputElement;
    await userEvent.upload(fileInput, file);
    await userEvent.click(screen.getByRole('button', { name: /preview import/i }));

    await waitFor(() =>
      expect(screen.getByRole('button', { name: /execute import/i })).toBeDisabled(),
    );
  });

  // Every one of these used to be a click that did nothing at all: the handlers
  // parsed the body before checking `ok` and had no try/catch, so a proxy's HTML
  // error page, a dropped connection, or an unreadable file threw an unhandled
  // rejection and the page just sat there. A remote import failed with no message
  // in the UI and no line in the backend log.
  async function uploadPackage() {
    const file = new File(['zipdata'], 'package.zip', { type: 'application/zip' });
    const fileInput = screen.getByLabelText(/^package file$/i) as HTMLInputElement;
    await userEvent.upload(fileInput, file);
  }

  it('reports a preview rejected before it reached the app, with a non-JSON body', async () => {
    mockFetch.mockReturnValueOnce(makeResponse([COURSE_A]));
    mockFetch.mockReturnValueOnce(
      Promise.resolve({
        ok: false,
        status: 413,
        json: () => Promise.reject(new SyntaxError('Unexpected token < in JSON')),
        text: () => Promise.resolve('<html><body><h1>413 Request Entity Too Large</h1></body></html>'),
      }),
    );

    await renderView();
    await waitFor(() => screen.getByRole('button', { name: /export course Course A/i }));
    await uploadPackage();
    await userEvent.click(screen.getByRole('button', { name: /preview import/i }));

    await waitFor(() => expect(screen.getByText(/413/)).toBeInTheDocument());
    // 413 is the one status with an actionable cause the app can name.
    expect(screen.getByText(/too large/i)).toBeInTheDocument();
  });

  it('reports a preview that never got a response at all', async () => {
    mockFetch.mockReturnValueOnce(makeResponse([COURSE_A]));
    mockFetch.mockImplementationOnce(() => Promise.reject(new TypeError('Failed to fetch')));

    await renderView();
    await waitFor(() => screen.getByRole('button', { name: /export course Course A/i }));
    await uploadPackage();
    await userEvent.click(screen.getByRole('button', { name: /preview import/i }));

    await waitFor(() => expect(screen.getByText(/failed to fetch/i)).toBeInTheDocument());
  });

  it('reports a package file that could not be read', async () => {
    mockFetch.mockReturnValueOnce(makeResponse([COURSE_A]));
    await renderView();
    await waitFor(() => screen.getByRole('button', { name: /export course Course A/i }));

    const file = new File(['zipdata'], 'package.zip', { type: 'application/zip' });
    // jsdom's File has no arrayBuffer, so define the rejecting one the encoder prefers.
    Object.defineProperty(file, 'arrayBuffer', {
      value: () => Promise.reject(new Error('NotReadableError')),
    });
    await userEvent.upload(screen.getByLabelText(/^package file$/i) as HTMLInputElement, file);

    await waitFor(() => expect(screen.getByText(/notreadableerror/i)).toBeInTheDocument());
    // Nothing to preview, so the button must not look ready.
    expect(screen.getByRole('button', { name: /preview import/i })).toBeDisabled();
  });

  it('reports an execute rejected by the server', async () => {
    mockFetch.mockReturnValueOnce(makeResponse([COURSE_A]));
    mockFetch.mockReturnValueOnce(makeResponse(PREVIEW));
    mockFetch.mockImplementationOnce(() => Promise.reject(new TypeError('Failed to fetch')));

    await renderView();
    await waitFor(() => screen.getByRole('button', { name: /export course Course A/i }));
    await uploadPackage();
    await userEvent.click(screen.getByRole('button', { name: /preview import/i }));
    await waitFor(() => screen.getByRole('button', { name: /execute import/i }));
    await userEvent.click(screen.getByRole('button', { name: /execute import/i }));

    await waitFor(() => expect(screen.getByText(/failed to fetch/i)).toBeInTheDocument());
  });

  it('executes the import POST when Execute is clicked', async () => {
    mockFetch.mockReturnValueOnce(makeResponse([COURSE_A]));
    mockFetch.mockReturnValueOnce(makeResponse(PREVIEW));
    // execute import + courses refresh
    mockFetch.mockReturnValueOnce(makeResponse({ ...PREVIEW, created: [{ kind: 'module', slug: 'week-01' }] }));
    mockFetch.mockReturnValueOnce(makeResponse([COURSE_A]));

    await renderView();
    await waitFor(() => screen.getByRole('button', { name: /export course Course A/i }));

    const file = new File(['zipdata'], 'package.zip', { type: 'application/zip' });
    const fileInput = screen.getByLabelText(/^package file$/i) as HTMLInputElement;
    await userEvent.upload(fileInput, file);
    await userEvent.click(screen.getByRole('button', { name: /preview import/i }));
    await waitFor(() => screen.getByRole('button', { name: /execute import/i }));
    await userEvent.click(screen.getByRole('button', { name: /execute import/i }));

    await waitFor(() => {
      const importCall = mockFetch.mock.calls.find(
        ([u, opts]) =>
          String(u) === '/courses/packages/import' && (opts as RequestInit)?.method === 'POST',
      );
      expect(importCall).toBeTruthy();
    });
  });
});

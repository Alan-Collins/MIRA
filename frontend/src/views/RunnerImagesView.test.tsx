import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

vi.mock('../lib/navigate', () => ({ navigate: vi.fn() }));
vi.mock('../lib/auth', () => ({
  getToken: () => 'manager-token',
  getUsername: () => 'admin',
  authedFetch: (input: RequestInfo | URL, init?: RequestInit) => fetch(input, init),
}));

// CodeMirror needs layout APIs jsdom lacks; the editor itself is not what these
// tests are about, so stand in a plain textarea that keeps the same contract.
vi.mock('../components/code/DockerfileEditor', () => ({
  DockerfileEditor: ({ value, onChange, readOnly }: {
    value: string; onChange: (v: string) => void; readOnly?: boolean;
  }) => (
    <textarea
      aria-label="Dockerfile"
      value={value}
      readOnly={readOnly}
      onChange={(e) => onChange(e.target.value)}
    />
  ),
}));

import { RunnerImagesView } from './RunnerImagesView';

const mockFetch = vi.fn();
vi.stubGlobal('fetch', mockFetch);

function json(body: unknown, ok = true, status = 200): Promise<Response> {
  return Promise.resolve({ ok, status, json: () => Promise.resolve(body) } as Response);
}

const BUILTIN = {
  id: 1,
  slug: 'default',
  title: 'Default (Python 3.12 + Bash)',
  description: 'Python 3.12 and Bash, standard library only.',
  packages: [],
  tag: 'mira-runner:1',
  status: 'ready',
  default_mem_limit_mb: null,
  is_builtin: true,
  built_at: null,
  size_bytes: null,
};

const PANDAS = {
  id: 2,
  slug: 'pandas-lab',
  title: 'Pandas Lab',
  description: 'Python with pandas.',
  packages: ['pandas', 'numpy'],
  tag: 'mira-runner-pandas-lab:1',
  status: 'ready',
  default_mem_limit_mb: 512,
  is_builtin: false,
  built_at: '2026-01-01T00:00:00Z',
  size_bytes: 1_200_000_000,
};

const DRAFT = { ...PANDAS, id: 3, slug: 'scipy-lab', title: 'SciPy Lab', status: 'draft', built_at: null };

function listResponse(images: unknown[], buildsAllowed = true) {
  return { images, builds_allowed: buildsAllowed, max_images: 10 };
}

function detailFor(image: Record<string, unknown>, overrides: Record<string, unknown> = {}) {
  return {
    ...image,
    dockerfile: 'FROM python:3.12-slim\nRUN pip install pandas\n',
    build_log: '',
    image_digest: 'sha256:abc',
    ...overrides,
  };
}

/** Route fetches by URL so tests declare data, not call order. */
function routeFetch(handlers: Array<[RegExp | string, (url: string, init?: RequestInit) => Promise<Response>]>) {
  mockFetch.mockImplementation((input: RequestInfo | URL, init?: RequestInit) => {
    const url = typeof input === 'string' ? input : input.toString();
    for (const [matcher, handler] of handlers) {
      const hit = typeof matcher === 'string' ? url.includes(matcher) : matcher.test(url);
      if (hit) return handler(url, init);
    }
    return json({}, false, 404);
  });
}

beforeEach(() => {
  mockFetch.mockReset();
  vi.useRealTimers();
  localStorage.clear(); // the editor height is remembered there
});

afterEach(() => {
  vi.useRealTimers();
});

describe('RunnerImagesView', () => {
  describe('listing', () => {
    it('lists the built-in and manager images', async () => {
      routeFetch([['/manager/runner-images', () => json(listResponse([BUILTIN, PANDAS]))]]);
      render(<RunnerImagesView />);

      expect(await screen.findByText('Default (Python 3.12 + Bash)')).toBeInTheDocument();
      expect(screen.getByText('Pandas Lab')).toBeInTheDocument();
    });

    it('shows each image status', async () => {
      routeFetch([['/manager/runner-images', () => json(listResponse([BUILTIN, DRAFT]))]]);
      render(<RunnerImagesView />);

      expect(await screen.findByText(/not built/i)).toBeInTheDocument();
    });

    it('marks the built-in image as not editable', async () => {
      routeFetch([['/manager/runner-images', () => json(listResponse([BUILTIN]))]]);
      render(<RunnerImagesView />);

      await screen.findByText('Default (Python 3.12 + Bash)');
      expect(screen.getByText(/built in/i)).toBeInTheDocument();
    });

    it('explains when builds are disabled on this deployment', async () => {
      routeFetch([['/manager/runner-images', () => json(listResponse([BUILTIN], false))]]);
      render(<RunnerImagesView />);

      expect(await screen.findByText(/builds are disabled/i)).toBeInTheDocument();
    });

    it('surfaces an image the Docker daemon has lost', async () => {
      const missing = { ...PANDAS, status: 'missing' };
      routeFetch([['/manager/runner-images', () => json(listResponse([BUILTIN, missing]))]]);
      render(<RunnerImagesView />);

      expect(await screen.findByText(/missing from docker/i)).toBeInTheDocument();
    });

    it('reports a load failure rather than rendering an empty list', async () => {
      // The API's own detail is surfaced when it has one — it is more specific
      // than any message the client could invent.
      routeFetch([['/manager/runner-images', () => json({ detail: 'boom' }, false, 500)]]);
      render(<RunnerImagesView />);

      expect(await screen.findByRole('alert')).toHaveTextContent('boom');
    });

    it('falls back to its own message when the error body is not JSON', async () => {
      mockFetch.mockImplementation(() =>
        Promise.resolve({
          ok: false,
          status: 502,
          json: () => Promise.reject(new Error('not json')),
        } as unknown as Response)
      );
      render(<RunnerImagesView />);

      expect(await screen.findByRole('alert')).toHaveTextContent(/could not load/i);
    });
  });

  describe('creating an image', () => {
    it('sends the title and Dockerfile', async () => {
      const user = userEvent.setup();
      const posted: RequestInit[] = [];
      routeFetch([
        ['/manager/runner-images', (_url, init) => {
          if (init?.method === 'POST') {
            posted.push(init);
            return json(detailFor(PANDAS), true, 201);
          }
          return json(listResponse([BUILTIN]));
        }],
      ]);
      render(<RunnerImagesView />);

      await user.click(await screen.findByRole('button', { name: /new image/i }));
      await user.type(screen.getByLabelText(/^name$/i), 'Pandas Lab');
      await user.clear(screen.getByLabelText('Dockerfile'));
      await user.type(screen.getByLabelText('Dockerfile'), 'FROM python:3.12-slim');
      await user.click(screen.getByRole('button', { name: /^create$/i }));

      await waitFor(() => expect(posted).toHaveLength(1));
      const body = JSON.parse(posted[0].body as string);
      expect(body.title).toBe('Pandas Lab');
      expect(body.dockerfile).toContain('FROM python:3.12-slim');
    });

    it('surfaces a rejected Dockerfile', async () => {
      const user = userEvent.setup();
      routeFetch([
        ['/manager/runner-images', (_url, init) => {
          if (init?.method === 'POST') {
            return json({ detail: 'The Dockerfile must start with a FROM instruction.' }, false, 422);
          }
          return json(listResponse([BUILTIN]));
        }],
      ]);
      render(<RunnerImagesView />);

      await user.click(await screen.findByRole('button', { name: /new image/i }));
      await user.type(screen.getByLabelText(/^name$/i), 'Bad');
      await user.type(screen.getByLabelText('Dockerfile'), 'RUN pip install x');
      await user.click(screen.getByRole('button', { name: /^create$/i }));

      expect(await screen.findByRole('alert')).toHaveTextContent(/must start with a FROM/i);
    });
  });

  describe('editing', () => {
    it('loads the Dockerfile into an editable panel', async () => {
      const user = userEvent.setup();
      routeFetch([
        [/runner-images\/2$/, () => json(detailFor(PANDAS))],
        ['/manager/runner-images', () => json(listResponse([BUILTIN, PANDAS]))],
      ]);
      render(<RunnerImagesView />);

      await user.click(await screen.findByText('Pandas Lab'));

      const editor = await screen.findByLabelText('Dockerfile');
      expect(editor).toHaveValue('FROM python:3.12-slim\nRUN pip install pandas\n');
      expect(editor).not.toHaveAttribute('readOnly', 'true');
    });

    it('saves an edited Dockerfile', async () => {
      const user = userEvent.setup();
      const patched: RequestInit[] = [];
      routeFetch([
        [/runner-images\/2$/, (_url, init) => {
          if (init?.method === 'PATCH') {
            patched.push(init);
            return json(detailFor(PANDAS));
          }
          return json(detailFor(PANDAS));
        }],
        ['/manager/runner-images', () => json(listResponse([BUILTIN, PANDAS]))],
      ]);
      render(<RunnerImagesView />);

      await user.click(await screen.findByText('Pandas Lab'));
      const editor = await screen.findByLabelText('Dockerfile');
      await user.clear(editor);
      await user.type(editor, 'FROM python:3.12-slim');
      await user.click(screen.getByRole('button', { name: /save/i }));

      await waitFor(() => expect(patched).toHaveLength(1));
      expect(JSON.parse(patched[0].body as string).dockerfile).toContain('FROM python:3.12-slim');
    });

    it('keeps the built-in image read only', async () => {
      const user = userEvent.setup();
      routeFetch([
        [/runner-images\/1$/, () => json(detailFor(BUILTIN, { dockerfile: '' }))],
        ['/manager/runner-images', () => json(listResponse([BUILTIN, PANDAS]))],
      ]);
      render(<RunnerImagesView />);

      await user.click(await screen.findByText('Default (Python 3.12 + Bash)'));

      await waitFor(() =>
        expect(screen.queryByRole('button', { name: /^save$/i })).not.toBeInTheDocument()
      );
    });
  });

  describe('the form fields', () => {
    async function openCreateForm() {
      const user = userEvent.setup();
      routeFetch([['/manager/runner-images', () => json(listResponse([BUILTIN]))]]);
      render(<RunnerImagesView />);
      await user.click(await screen.findByRole('button', { name: /new image/i }));
      return user;
    }

    it('names the package field for Python packages', async () => {
      await openCreateForm();
      // Every entry is import-checked by the build's smoke test, so the field is
      // Python imports — not apt packages or CLI tools.
      expect(screen.getByLabelText(/^python packages$/i)).toBeInTheDocument();
    });

    it('keeps field help behind a ? rather than printing it under the input', async () => {
      const user = await openCreateForm();
      expect(screen.queryByText(/comma separated/i)).not.toBeInTheDocument();

      const help = screen.getByLabelText('Help', {
        selector: '.image-field--packages .help-icon',
      });
      await user.hover(help);
      expect(await screen.findByRole('tooltip', {}, { timeout: 2000 })).toHaveTextContent(
        /import name/i
      );
    });

    it('explains what the memory limit does instead of judging the default', async () => {
      const user = await openCreateForm();
      const help = screen.getByLabelText('Help', {
        selector: '.image-field--memory .help-icon',
      });
      await user.hover(help);
      const tip = await screen.findByRole('tooltip', {}, { timeout: 2000 });
      expect(tip).toHaveTextContent(/ceiling/i);
      // The default itself is unchanged — the placeholder still offers it.
      expect(screen.getByLabelText(/memory limit/i)).toHaveAttribute('placeholder', '64');
    });
  });

  describe('platform and tool checks', () => {
    it('sends the chosen platform and tool checks when creating', async () => {
      const user = userEvent.setup();
      let posted: Record<string, unknown> = {};
      routeFetch([
        [/runner-images$/, (_url, init) => {
          if (init?.method === 'POST') {
            posted = JSON.parse(String(init.body));
            return json(detailFor(PANDAS, { status: 'draft' }), true, 201);
          }
          return json(listResponse([BUILTIN]));
        }],
        ['/manager/runner-images', () => json(listResponse([BUILTIN]))],
      ]);
      render(<RunnerImagesView />);

      await user.click(await screen.findByRole('button', { name: /new image/i }));
      await user.type(screen.getByLabelText(/^name/i), 'Bioinformatics');
      await user.type(screen.getByLabelText('Dockerfile'), 'FROM ubuntu:24.04');
      await user.selectOptions(screen.getByLabelText(/architecture/i), 'linux/amd64');
      await user.type(
        screen.getByLabelText(/tool checks/i),
        'blastn -version\nsamtools --version'
      );
      await user.click(screen.getByRole('button', { name: /^create$/i }));

      expect(posted.platform).toBe('linux/amd64');
      expect(posted.tool_checks).toEqual(['blastn -version', 'samtools --version']);
    });

    it('loads an existing image’s platform and tool checks into the form', async () => {
      const user = userEvent.setup();
      routeFetch([
        [/runner-images\/2$/, () =>
          json(detailFor(PANDAS, {
            platform: 'linux/amd64',
            tool_checks: ['blastn -version'],
          }))],
        ['/manager/runner-images', () => json(listResponse([BUILTIN, PANDAS]))],
      ]);
      render(<RunnerImagesView />);

      await user.click(await screen.findByText('Pandas Lab'));

      expect(await screen.findByLabelText(/architecture/i)).toHaveValue('linux/amd64');
      expect(screen.getByLabelText(/tool checks/i)).toHaveValue('blastn -version');
    });

    it('defaults the architecture to automatic', async () => {
      /* Most images want the deployment's own architecture; declaring one is
         for the manager whose toolchain only exists for the other. */
      const user = userEvent.setup();
      routeFetch([
        [/runner-images\/2$/, () => json(detailFor(PANDAS))],
        ['/manager/runner-images', () => json(listResponse([BUILTIN, PANDAS]))],
      ]);
      render(<RunnerImagesView />);

      await user.click(await screen.findByText('Pandas Lab'));

      expect(await screen.findByLabelText(/architecture/i)).toHaveValue('');
    });

    it('omits blank tool-check lines rather than sending empties', async () => {
      const user = userEvent.setup();
      let sent: Record<string, unknown> = {};
      routeFetch([
        [/runner-images\/2$/, (_url, init) => {
          if (init?.method === 'PATCH') {
            sent = JSON.parse(String(init.body));
            return json(detailFor(PANDAS));
          }
          return json(detailFor(PANDAS));
        }],
        ['/manager/runner-images', () => json(listResponse([BUILTIN, PANDAS]))],
      ]);
      render(<RunnerImagesView />);

      await user.click(await screen.findByText('Pandas Lab'));
      await user.type(
        await screen.findByLabelText(/tool checks/i),
        'blastn -version\n\n  \nsamtools --version'
      );
      await user.click(screen.getByRole('button', { name: /^save$/i }));

      expect(sent.tool_checks).toEqual(['blastn -version', 'samtools --version']);
    });
  });

  describe('sizing the editor', () => {
    it('resizes the Dockerfile and log panels with the vertical handle', async () => {
      const user = userEvent.setup();
      routeFetch([['/manager/runner-images', () => json(listResponse([BUILTIN]))]]);
      const { container } = render(<RunnerImagesView />);
      await user.click(await screen.findByRole('button', { name: /new image/i }));

      const editor = container.querySelector('.dockerfile-editor') as HTMLElement;
      const before = Number.parseInt(editor.style.height, 10);
      expect(before).toBeGreaterThan(0);

      // Keyboard drives the same resize as the pointer, so it stands in for a
      // drag jsdom cannot produce.
      const handle = screen.getByRole('separator', { name: /resize/i });
      handle.focus();
      await user.keyboard('{ArrowDown}');

      await waitFor(() =>
        expect(Number.parseInt(editor.style.height, 10)).toBeGreaterThan(before)
      );
      // Both panels stay level so the pair reads as one row.
      const log = container.querySelector('.build-log') as HTMLElement;
      expect(log.style.height).toBe(editor.style.height);
    });

    it('remembers the chosen height across visits', async () => {
      const user = userEvent.setup();
      routeFetch([['/manager/runner-images', () => json(listResponse([BUILTIN]))]]);
      const first = render(<RunnerImagesView />);
      await user.click(await screen.findByRole('button', { name: /new image/i }));
      screen.getByRole('separator', { name: /resize/i }).focus();
      await user.keyboard('{ArrowDown}{ArrowDown}');
      const chosen = (first.container.querySelector('.dockerfile-editor') as HTMLElement)
        .style.height;
      first.unmount();

      const second = render(<RunnerImagesView />);
      await user.click(await screen.findByRole('button', { name: /new image/i }));
      expect(
        (second.container.querySelector('.dockerfile-editor') as HTMLElement).style.height
      ).toBe(chosen);
    });
  });

  describe('uploading a Dockerfile', () => {
    it('replaces the editor contents with the uploaded file', async () => {
      const user = userEvent.setup();
      routeFetch([
        ['/manager/runner-images/parse', () =>
          json({ dockerfile: 'FROM ubuntu:24.04\n', packages: ['jq'] })],
        ['/manager/runner-images', () => json(listResponse([BUILTIN]))],
      ]);
      render(<RunnerImagesView />);

      await user.click(await screen.findByRole('button', { name: /new image/i }));
      const file = new File(['FROM ubuntu:24.04\n'], 'Dockerfile', { type: 'text/plain' });
      await user.upload(screen.getByLabelText(/upload dockerfile/i), file);

      await waitFor(() =>
        expect(screen.getByLabelText('Dockerfile')).toHaveValue('FROM ubuntu:24.04\n')
      );
    });

    it('does not filter the file picker by extension', async () => {
      // A Dockerfile conventionally has no extension at all, so any `accept`
      // filter greys the real file out in the OS picker.
      const user = userEvent.setup();
      routeFetch([['/manager/runner-images', () => json(listResponse([BUILTIN]))]]);
      render(<RunnerImagesView />);

      await user.click(await screen.findByRole('button', { name: /new image/i }));
      expect(screen.getByLabelText(/upload dockerfile/i)).not.toHaveAttribute('accept');
    });
  });

  describe('build-context files', () => {
    it('lists the files attached to an image', async () => {
      const user = userEvent.setup();
      routeFetch([
        [/runner-images\/2$/, () =>
          json(detailFor(PANDAS, { files: [{ filename: 'setup.sh', size_bytes: 12 }] }))],
        ['/manager/runner-images', () => json(listResponse([BUILTIN, PANDAS]))],
      ]);
      render(<RunnerImagesView />);

      await user.click(await screen.findByText('Pandas Lab'));
      expect(await screen.findByText('setup.sh')).toBeInTheDocument();
    });

    it('attaches a file and takes the refreshed image from the response', async () => {
      const user = userEvent.setup();
      const posted: string[] = [];
      routeFetch([
        [/runner-images\/2\/files$/, (_url, init) => {
          posted.push(init?.method ?? '');
          return json(
            detailFor(PANDAS, {
              status: 'draft',
              files: [{ filename: 'setup.sh', size_bytes: 12 }],
            }),
            true,
            201
          );
        }],
        [/runner-images\/2$/, () => json(detailFor(PANDAS, { files: [] }))],
        ['/manager/runner-images', () => json(listResponse([BUILTIN, PANDAS]))],
      ]);
      render(<RunnerImagesView />);

      await user.click(await screen.findByText('Pandas Lab'));
      const file = new File(['echo hello\n'], 'setup.sh', { type: 'text/plain' });
      await user.upload(await screen.findByLabelText(/attach a file/i), file);

      await waitFor(() => expect(posted).toEqual(['POST']));
      expect(await screen.findByText('setup.sh')).toBeInTheDocument();
      // Attaching a file changes a build input, so the image needs rebuilding.
      expect(await screen.findByRole('button', { name: /^build$/i })).toBeInTheDocument();
    });

    it('surfaces a rejected attachment', async () => {
      const user = userEvent.setup();
      routeFetch([
        [/runner-images\/2\/files$/, () =>
          json({ detail: "'Dockerfile' is reserved." }, false, 422)],
        [/runner-images\/2$/, () => json(detailFor(PANDAS, { files: [] }))],
        ['/manager/runner-images', () => json(listResponse([BUILTIN, PANDAS]))],
      ]);
      render(<RunnerImagesView />);

      await user.click(await screen.findByText('Pandas Lab'));
      const file = new File(['x'], 'Dockerfile', { type: 'text/plain' });
      await user.upload(await screen.findByLabelText(/attach a file/i), file);

      expect(await screen.findByRole('alert')).toHaveTextContent(/reserved/i);
    });

    it('removes an attached file', async () => {
      const user = userEvent.setup();
      const deleted: string[] = [];
      routeFetch([
        [/runner-images\/2\/files\/setup\.sh$/, (_url, init) => {
          deleted.push(init?.method ?? '');
          return json(detailFor(PANDAS, { files: [] }));
        }],
        [/runner-images\/2$/, () =>
          json(detailFor(PANDAS, { files: [{ filename: 'setup.sh', size_bytes: 12 }] }))],
        ['/manager/runner-images', () => json(listResponse([BUILTIN, PANDAS]))],
      ]);
      render(<RunnerImagesView />);

      await user.click(await screen.findByText('Pandas Lab'));
      await user.click(await screen.findByRole('button', { name: /remove setup\.sh/i }));

      await waitFor(() => expect(deleted).toEqual(['DELETE']));
      await waitFor(() => expect(screen.queryByText('setup.sh')).not.toBeInTheDocument());
    });

    it('explains that files attach after the image is created', async () => {
      const user = userEvent.setup();
      routeFetch([['/manager/runner-images', () => json(listResponse([BUILTIN]))]]);
      render(<RunnerImagesView />);

      await user.click(await screen.findByRole('button', { name: /new image/i }));
      expect(screen.getByText(/create the image first/i)).toBeInTheDocument();
      expect(screen.queryByLabelText(/attach a file/i)).not.toBeInTheDocument();
    });

    it('offers no file panel on the built-in image', async () => {
      const user = userEvent.setup();
      routeFetch([
        [/runner-images\/1$/, () => json(detailFor(BUILTIN, { dockerfile: '', files: [] }))],
        ['/manager/runner-images', () => json(listResponse([BUILTIN, PANDAS]))],
      ]);
      render(<RunnerImagesView />);

      await user.click(await screen.findByText('Default (Python 3.12 + Bash)'));
      await waitFor(() =>
        expect(screen.queryByLabelText(/attach a file/i)).not.toBeInTheDocument()
      );
    });
  });

  describe('building', () => {
    it('streams the build log into the terminal panel', async () => {
      const user = userEvent.setup();
      let polls = 0;
      routeFetch([
        [/build-log/, () => {
          polls += 1;
          return polls === 1
            ? json({ status: 'building', chunk: 'Step 1/2 : FROM python\n', offset: 26, building: true })
            : json({ status: 'ready', chunk: 'Successfully built\n', offset: 45, building: false });
        }],
        [/runner-images\/2\/build$/, () => json({ status: 'building' }, true, 202)],
        [/runner-images\/2$/, () => json(detailFor(PANDAS, { status: 'draft' }))],
        ['/manager/runner-images', () => json(listResponse([BUILTIN, PANDAS]))],
      ]);
      render(<RunnerImagesView />);

      await user.click(await screen.findByText('Pandas Lab'));
      await user.click(await screen.findByRole('button', { name: /^build$/i }));

      expect(await screen.findByText(/Step 1\/2/)).toBeInTheDocument();
      // The second chunk arrives on the next poll tick (1s), so allow for it.
      expect(await screen.findByText(/Successfully built/, {}, { timeout: 3000 })).toBeInTheDocument();
    });

    it('stops polling once the build reaches a terminal state', async () => {
      const user = userEvent.setup();
      let polls = 0;
      routeFetch([
        [/build-log/, () => {
          polls += 1;
          return json({ status: 'build_failed', chunk: 'boom\n', offset: 5, building: false });
        }],
        [/runner-images\/2\/build$/, () => json({ status: 'building' }, true, 202)],
        [/runner-images\/2$/, () => json(detailFor(PANDAS, { status: 'draft' }))],
        ['/manager/runner-images', () => json(listResponse([BUILTIN, PANDAS]))],
      ]);
      render(<RunnerImagesView />);

      await user.click(await screen.findByText('Pandas Lab'));
      await user.click(await screen.findByRole('button', { name: /^build$/i }));

      await screen.findByText(/boom/);
      const after = polls;
      await new Promise((r) => setTimeout(r, 1300));
      expect(polls).toBe(after);
    });

    it('offers no way to cancel until a build is running', async () => {
      const user = userEvent.setup();
      routeFetch([
        [/runner-images\/2$/, () => json(detailFor(PANDAS, { status: 'draft' }))],
        ['/manager/runner-images', () => json(listResponse([BUILTIN, PANDAS]))],
      ]);
      render(<RunnerImagesView />);

      await user.click(await screen.findByText('Pandas Lab'));
      await screen.findByRole('button', { name: /^build$/i });

      expect(screen.queryByRole('button', { name: /cancel build/i })).toBeNull();
    });

    it('cancels a running build and stops polling', async () => {
      const user = userEvent.setup();
      let polls = 0;
      let cancelled = false;
      routeFetch([
        [/build-log/, () => {
          polls += 1;
          return cancelled
            ? json({ status: 'build_failed', chunk: 'Build cancelled.\n', offset: 40, building: false })
            : json({ status: 'building', chunk: '', offset: 20, building: true });
        }],
        [/runner-images\/2\/cancel$/, () => {
          cancelled = true;
          return json(detailFor(PANDAS, { status: 'build_failed' }));
        }],
        [/runner-images\/2\/build$/, () => json({ status: 'building' }, true, 202)],
        [/runner-images\/2$/, () => json(detailFor(PANDAS, { status: 'draft' }))],
        ['/manager/runner-images', () => json(listResponse([BUILTIN, PANDAS]))],
      ]);
      render(<RunnerImagesView />);

      await user.click(await screen.findByText('Pandas Lab'));
      await user.click(await screen.findByRole('button', { name: /^build$/i }));
      await user.click(await screen.findByRole('button', { name: /cancel build/i }));

      // Cancelling has to end the poll loop, not merely relabel the button —
      // an un-cancellable poll is the failure this whole path exists for.
      await waitFor(() => expect(screen.queryByRole('button', { name: /cancel build/i })).toBeNull());
      await screen.findByRole('button', { name: /^build$/i });
      const after = polls;
      await new Promise((r) => setTimeout(r, 1300));
      expect(polls).toBe(after);
    });

    it('surfaces a cancel the server refused', async () => {
      const user = userEvent.setup();
      routeFetch([
        [/build-log/, () => json({ status: 'building', chunk: '', offset: 0, building: true })],
        [/runner-images\/2\/cancel$/, () =>
          json({ detail: 'This image is not building.' }, false, 409)],
        [/runner-images\/2\/build$/, () => json({ status: 'building' }, true, 202)],
        [/runner-images\/2$/, () => json(detailFor(PANDAS, { status: 'draft' }))],
        ['/manager/runner-images', () => json(listResponse([BUILTIN, PANDAS]))],
      ]);
      render(<RunnerImagesView />);

      await user.click(await screen.findByText('Pandas Lab'));
      await user.click(await screen.findByRole('button', { name: /^build$/i }));
      await user.click(await screen.findByRole('button', { name: /cancel build/i }));

      expect(await screen.findByRole('alert')).toHaveTextContent(/not building/i);
    });

    it('offers to cancel a build left running by an earlier session', async () => {
      /* The reason this button exists: a row still `building` with no build
         behind it, which the manager meets on a fresh page load. */
      const user = userEvent.setup();
      routeFetch([
        [/build-log/, () => json({ status: 'building', chunk: '', offset: 0, building: true })],
        [/runner-images\/2$/, () => json(detailFor(PANDAS, { status: 'building' }))],
        ['/manager/runner-images', () => json(listResponse([BUILTIN, PANDAS]))],
      ]);
      render(<RunnerImagesView />);

      await user.click(await screen.findByText('Pandas Lab'));

      expect(await screen.findByRole('button', { name: /cancel build/i })).toBeInTheDocument();
    });

    it('reports a build that could not start', async () => {
      const user = userEvent.setup();
      routeFetch([
        [/runner-images\/2\/build$/, () =>
          json({ detail: 'In-app image builds are disabled on this deployment.' }, false, 403)],
        [/runner-images\/2$/, () => json(detailFor(PANDAS, { status: 'draft' }))],
        ['/manager/runner-images', () => json(listResponse([BUILTIN, PANDAS]))],
      ]);
      render(<RunnerImagesView />);

      await user.click(await screen.findByText('Pandas Lab'));
      await user.click(await screen.findByRole('button', { name: /^build$/i }));

      expect(await screen.findByRole('alert')).toHaveTextContent(/disabled/i);
    });
  });

  describe('deleting', () => {
    it('explains when an image is still in use', async () => {
      const user = userEvent.setup();
      routeFetch([
        [/runner-images\/2$/, (_url, init) => {
          if (init?.method === 'DELETE') {
            return json({ detail: 'This image is still selected by 3 exercises.' }, false, 409);
          }
          return json(detailFor(PANDAS));
        }],
        ['/manager/runner-images', () => json(listResponse([BUILTIN, PANDAS]))],
      ]);
      render(<RunnerImagesView />);

      await user.click(await screen.findByText('Pandas Lab'));
      await user.click(screen.getByRole('button', { name: /delete/i }));
      await user.click(screen.getByRole('button', { name: /confirm/i }));

      expect(await screen.findByRole('alert')).toHaveTextContent(/still selected by 3 exercises/i);
    });
  });
});

import { describe, it, expect, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

import { RunnerImagePicker } from './RunnerImagePicker';
import type { RunnerImageSummary } from '../lib/runnerImages';

const IMAGES: RunnerImageSummary[] = [
  {
    id: 1,
    slug: 'default',
    title: 'Default (Python 3.12 + Bash)',
    description: '',
    packages: [],
    tag: 'mira-runner:1',
    status: 'ready',
    default_mem_limit_mb: null,
    platform: null,
    is_builtin: true,
    built_at: null,
    size_bytes: null,
  },
  {
    id: 2,
    slug: 'pandas-lab',
    title: 'Pandas Lab',
    description: 'Python with pandas.',
    packages: ['pandas'],
    tag: 'mira-runner-pandas-lab:1',
    status: 'ready',
    default_mem_limit_mb: 512,
    platform: null,
    is_builtin: false,
    built_at: null,
    size_bytes: null,
  },
];

describe('RunnerImagePicker', () => {
  it('lists every selectable image', () => {
    render(<RunnerImagePicker images={IMAGES} value={null} onChange={vi.fn()} label="Image" />);
    expect(screen.getByRole('option', { name: /Pandas Lab/ })).toBeInTheDocument();
  });

  it('reports the selected image id as a number', async () => {
    const user = userEvent.setup();
    const onChange = vi.fn();
    render(<RunnerImagePicker images={IMAGES} value={null} onChange={onChange} label="Image" />);

    await user.selectOptions(screen.getByLabelText('Image'), '2');

    expect(onChange).toHaveBeenCalledWith(2);
  });

  it('reports clearing the selection as null, not an empty string', async () => {
    const user = userEvent.setup();
    const onChange = vi.fn();
    render(<RunnerImagePicker images={IMAGES} value={2} onChange={onChange} label="Image" />);

    await user.selectOptions(screen.getByLabelText('Image'), '');

    expect(onChange).toHaveBeenCalledWith(null);
  });

  it('shows the inherited image as the default choice when one is given', () => {
    render(
      <RunnerImagePicker
        images={IMAGES}
        value={null}
        onChange={vi.fn()}
        label="Image"
        inheritedLabel="Pandas Lab (from section 'Data')"
      />
    );
    expect(screen.getByRole('option', { name: /from section 'Data'/ })).toBeInTheDocument();
  });

  it('falls back to naming the deployment default when nothing is inherited', () => {
    render(<RunnerImagePicker images={IMAGES} value={null} onChange={vi.fn()} label="Image" />);
    expect(screen.getByRole('option', { name: /default image/i })).toBeInTheDocument();
  });

  it('still shows a selection whose image is no longer selectable', () => {
    // An image that was deleted or has gone missing must not silently read as
    // "default" — the manager needs to see that the selection is broken.
    render(<RunnerImagePicker images={IMAGES} value={99} onChange={vi.fn()} label="Image" />);
    expect(screen.getByLabelText('Image')).toHaveValue('99');
    expect(screen.getByRole('option', { name: /unavailable/i })).toBeInTheDocument();
  });
});

import { describe, it, expect, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { EvidenceScopePicker, type EvidenceScopeValue } from './EvidenceScopePicker';

const SECTIONS = [
  { id: 1, slug: 'bash', title: 'Bash' },
  { id: 2, slug: 'python', title: 'Python' },
];
const MODULES = [
  { id: 10, slug: 'bash-1', title: 'Bash basics', section_id: 1 },
  { id: 11, slug: 'bash-2', title: 'Pipelines', section_id: 1 },
  { id: 20, slug: 'py-1', title: 'Python basics', section_id: 2 },
];
const EMPTY: EvidenceScopeValue = { sections: [], modules: [] };

function renderPicker(over: Partial<Parameters<typeof EvidenceScopePicker>[0]> = {}) {
  const onChange = vi.fn();
  render(
    <EvidenceScopePicker
      sections={SECTIONS}
      modules={MODULES}
      value={EMPTY}
      targeting={false}
      ownSectionTitle="Python"
      onChange={onChange}
      {...over}
    />,
  );
  return onChange;
}

describe('EvidenceScopePicker', () => {
  it('adds a whole section by slug', async () => {
    const onChange = renderPicker();
    await userEvent.click(screen.getByLabelText('Whole section: Bash'));
    expect(onChange).toHaveBeenCalledWith({ sections: ['bash'], modules: [] });
  });

  it('adds and removes a single module by slug', async () => {
    const onChange = renderPicker({ value: { sections: [], modules: ['bash-2'] } });
    await userEvent.click(screen.getByLabelText('Bash basics'));
    expect(onChange).toHaveBeenLastCalledWith({ sections: [], modules: ['bash-2', 'bash-1'] });
    await userEvent.click(screen.getByLabelText('Pipelines'));
    expect(onChange).toHaveBeenLastCalledWith({ sections: [], modules: [] });
  });

  it('shows a chosen section’s modules as already included', () => {
    renderPicker({ value: { sections: ['bash'], modules: [] } });
    const module = screen.getByLabelText('Bash basics') as HTMLInputElement;
    expect(module.checked).toBe(true);
    expect(module.disabled).toBe(true);
    expect((screen.getByLabelText('Python basics') as HTMLInputElement).disabled).toBe(false);
  });

  // The empty scope is not "nothing": it means a default the manager should
  // be able to read without knowing the summarizer.
  it('names the exercise’s own section as the default when it targets nothing', () => {
    renderPicker();
    expect(screen.getByText(/“Python” section/)).toBeInTheDocument();
  });

  it('names the whole course run when an untargeted exercise has no module', () => {
    renderPicker({ ownSectionTitle: null });
    expect(screen.getByText(/every active objective in the course run/i)).toBeInTheDocument();
  });

  it('describes the default for a targeted exercise', () => {
    renderPicker({ targeting: true });
    expect(screen.getByText(/sections of the targeted objectives/i)).toBeInTheDocument();
  });
});

import { describe, expect, it, vi } from 'vitest';
import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { ObjectivesReferencePanel, type PanelObjective } from './ObjectivesReferencePanel';

const OBJECTIVES: PanelObjective[] = [
  {
    slug: 'trace-loop',
    label: 'Trace a while loop',
    covered: true,
    practice_excluded: false,
    // c-predict is targeted by nothing → this objective is partially targeted.
    untargeted_criteria: [{ criterion_uid: 'c-predict', label: 'states the accumulator' }],
    targeting_exercises: [{ id: 7, title: 'Accumulator walkthrough', kind: 'predict_run' }],
    criteria: [
      { criterion_uid: 'c-explain', label: 'explains why the loop terminates', position: 2, verb: 'explains_justifies' },
      { criterion_uid: 'c-predict', label: 'states the accumulator', position: 1, verb: 'predicts_traces' },
    ],
  },
  {
    slug: 'write-loop',
    label: 'Write a for loop',
    covered: false,
    practice_excluded: false,
    criteria: [
      { criterion_uid: 'c-write', label: 'writes a loop over a list', position: 1, verb: 'writes_implements' },
      { criterion_uid: 'c-plain', label: 'uses a sensible variable name', position: 2 },
    ],
  },
];

function renderPanel(props: Partial<React.ComponentProps<typeof ObjectivesReferencePanel>> = {}) {
  const onToggleOpen = vi.fn();
  const utils = render(
    <ObjectivesReferencePanel
      moduleTitle="Loops and Iteration"
      objectives={OBJECTIVES}
      activeKind="broken_code"
      activeKindLabel="Broken Code"
      activeMode={null}
      open
      onToggleOpen={onToggleOpen}
      width={320}
      onResize={() => {}}
      onResizeStart={() => {}}
      {...props}
    />,
  );
  return { ...utils, onToggleOpen };
}

describe('ObjectivesReferencePanel', () => {
  it('collapses to a rail that reopens the panel', async () => {
    const { onToggleOpen } = renderPanel({ open: false });
    expect(screen.queryByText('Trace a while loop')).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: /^objectives/i }));
    expect(onToggleOpen).toHaveBeenCalled();
  });

  it('lists every objective with its criteria in position order', () => {
    renderPanel();
    expect(screen.getByText('Loops and Iteration')).toBeInTheDocument();
    const items = screen.getAllByRole('listitem').map((li) => li.textContent);
    expect(items[0]).toContain('states the accumulator');
    expect(items[1]).toContain('explains why the loop terminates');
  });

  it('shows each criterion verb, defaulting to literal', () => {
    renderPanel();
    const predicts = screen.getByTestId('criterion-ref-c-predict');
    expect(within(predicts).getByText('predicts / traces')).toBeInTheDocument();
    // No verb stored on this one, so it falls back to the literal class.
    const plain = screen.getByTestId('criterion-ref-c-plain');
    expect(within(plain).getByText('literal')).toBeInTheDocument();
  });

  it('marks targeting state on objectives and criteria', () => {
    const { container } = renderPanel();
    const objective = screen.getByTestId('objective-ref-trace-loop');
    // Partially targeted: one of its two criteria is untargeted.
    expect(within(objective).getAllByTitle(/partially targeted/)[0]).toBeInTheDocument();
    expect(container.querySelector('[data-testid="criterion-ref-c-predict"] [data-targeting="untargeted"]')).toBeTruthy();
    expect(container.querySelector('[data-testid="criterion-ref-c-explain"] [data-targeting="targeted"]')).toBeTruthy();
  });

  it('summarises how many criteria the module already targets', () => {
    renderPanel();
    expect(screen.getByTestId('objectives-ref-summary')).toHaveTextContent('1 of 4 criteria targeted');
  });

  it('hides targeted criteria when "gaps only" is checked', async () => {
    renderPanel();
    await userEvent.click(screen.getByLabelText('Gaps only'));
    expect(screen.queryByText('explains why the loop terminates')).not.toBeInTheDocument();
    expect(screen.getByText('states the accumulator')).toBeInTheDocument();
    expect(screen.getByText('writes a loop over a list')).toBeInTheDocument();
  });

  const EXCLUDED: PanelObjective = {
    slug: 'recite',
    label: 'Recite the grammar',
    covered: false,
    practice_excluded: true,
    criteria: [{ criterion_uid: 'c-recite', label: 'names each keyword', position: 1, verb: 'states_defines' }],
  };
  const WITH_EXCLUDED = [...OBJECTIVES, EXCLUDED];

  it('hides objectives excluded from practice by default', () => {
    renderPanel({ objectives: WITH_EXCLUDED });
    expect(screen.queryByText('Recite the grammar')).not.toBeInTheDocument();
    expect(screen.queryByText('names each keyword')).not.toBeInTheDocument();
  });

  it('reveals excluded objectives on request, and says how many there are', async () => {
    renderPanel({ objectives: WITH_EXCLUDED });
    const toggle = screen.getByLabelText('Show excluded objectives (1)');
    await userEvent.click(toggle);
    expect(screen.getByText('Recite the grammar')).toBeInTheDocument();
    expect(screen.getByText('names each keyword')).toBeInTheDocument();
  });

  it('offers no excluded toggle when the module has none', () => {
    renderPanel();
    expect(screen.queryByLabelText(/Show excluded/)).not.toBeInTheDocument();
  });

  it('keeps excluded objectives out of the gaps list even when they are shown', async () => {
    renderPanel({ objectives: WITH_EXCLUDED });
    await userEvent.click(screen.getByLabelText('Show excluded objectives (1)'));
    expect(screen.getByText('Recite the grammar')).toBeInTheDocument();
    // An excluded objective is a decision already taken, so it is never a gap.
    await userEvent.click(screen.getByLabelText('Gaps only'));
    expect(screen.queryByText('Recite the grammar')).not.toBeInTheDocument();
  });

  it('says so when every objective in the module is excluded', () => {
    renderPanel({ objectives: [EXCLUDED] });
    expect(screen.getByText(/all excluded from practice/i)).toBeInTheDocument();
  });

  it('leaves excluded objectives out of the copied markdown until they are shown', async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    vi.stubGlobal('navigator', { clipboard: { writeText } });
    renderPanel({ objectives: WITH_EXCLUDED });

    // /^cop/ matches both labels: the button reads "Copied" for a moment after a copy.
    await userEvent.click(screen.getByRole('button', { name: /^cop/i }));
    expect(writeText.mock.calls[0][0]).not.toContain('Recite the grammar');

    await userEvent.click(screen.getByLabelText('Show excluded objectives (1)'));
    await userEvent.click(screen.getByRole('button', { name: /^cop/i }));
    expect(writeText.mock.calls[1][0]).toContain('Recite the grammar');
    vi.unstubAllGlobals();
  });

  it('filters criteria down to a single verb', async () => {
    renderPanel();
    await userEvent.selectOptions(screen.getByLabelText('Verb'), 'writes_implements');
    expect(screen.getByText('writes a loop over a list')).toBeInTheDocument();
    expect(screen.queryByText('states the accumulator')).not.toBeInTheDocument();
    // An objective with no matching criterion drops out entirely.
    expect(screen.queryByText('Trace a while loop')).not.toBeInTheDocument();
  });

  it('filters to criteria carrying no controlled verb', async () => {
    renderPanel();
    await userEvent.selectOptions(screen.getByLabelText('Verb'), 'literal');
    expect(screen.getByText('uses a sensible variable name')).toBeInTheDocument();
    expect(screen.queryByText('writes a loop over a list')).not.toBeInTheDocument();
  });

  it('explains when the filters match nothing', async () => {
    renderPanel();
    await userEvent.selectOptions(screen.getByLabelText('Verb'), 'debugs_corrects');
    expect(screen.getByText(/No criteria match/)).toBeInTheDocument();
  });

  it('flags criteria the active exercise kind cannot grade', () => {
    renderPanel({ activeKind: 'ta_office_hours', activeKindLabel: 'TA Office Hours' });
    const row = screen.getByTestId('criterion-ref-c-write');
    expect(within(row).getByText(/not gradable here/i)).toBeInTheDocument();
    expect(screen.getByTestId('criterion-ref-c-predict').textContent).toMatch(/may cap at partial/i);
    expect(screen.getByTestId('objectives-ref-fit-note')).toHaveTextContent('TA Office Hours');
  });

  it('reports no misfit for a kind with no rules', () => {
    renderPanel({ activeKind: 'broken_code', activeKindLabel: 'Broken Code' });
    expect(screen.queryByText(/not gradable here/i)).not.toBeInTheDocument();
  });

  it('holds targeting exercises behind a toggle so long titles do not flood the panel', async () => {
    renderPanel();
    expect(screen.queryByText(/Accumulator walkthrough/)).not.toBeInTheDocument();
    await userEvent.click(screen.getByLabelText('Show targeting exercises'));
    expect(screen.getByText(/Accumulator walkthrough/)).toBeInTheDocument();
  });

  it('collapses an individual objective without collapsing the others', async () => {
    renderPanel();
    await userEvent.click(screen.getByRole('button', { name: /Trace a while loop/ }));
    expect(screen.queryByText('states the accumulator')).not.toBeInTheDocument();
    expect(screen.getByText('writes a loop over a list')).toBeInTheDocument();
  });

  it('copies the module to the clipboard as markdown', async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    vi.stubGlobal('navigator', { clipboard: { writeText } });
    renderPanel();
    await userEvent.click(screen.getByRole('button', { name: /copy/i }));
    expect(writeText).toHaveBeenCalledOnce();
    const md = writeText.mock.calls[0][0] as string;
    expect(md).toContain('# Loops and Iteration');
    expect(md).toContain('(predicts / traces) states the accumulator');
    vi.unstubAllGlobals();
  });

  // The copy is what the panel is showing — anything else and an author pastes a
  // document that contradicts the screen they took it from.
  describe('the copy follows the panel', () => {
    function stubClipboard() {
      const writeText = vi.fn().mockResolvedValue(undefined);
      vi.stubGlobal('navigator', { clipboard: { writeText } });
      return writeText;
    }
    const lastCopy = (w: ReturnType<typeof vi.fn>) =>
      w.mock.calls[w.mock.calls.length - 1][0] as string;

    it('respects the verb filter', async () => {
      const writeText = stubClipboard();
      renderPanel();
      await userEvent.selectOptions(screen.getByLabelText('Verb'), 'writes_implements');
      await userEvent.click(screen.getByRole('button', { name: /^cop/i }));
      const md = lastCopy(writeText);
      expect(md).toContain('writes a loop over a list');
      expect(md).not.toContain('states the accumulator');
      // An objective left with no matching criterion drops out of the copy too.
      expect(md).not.toContain('Trace a while loop');
      vi.unstubAllGlobals();
    });

    it('respects the gaps-only filter', async () => {
      const writeText = stubClipboard();
      renderPanel();
      await userEvent.click(screen.getByLabelText('Gaps only'));
      await userEvent.click(screen.getByRole('button', { name: /^cop/i }));
      const md = lastCopy(writeText);
      expect(md).toContain('states the accumulator');
      expect(md).not.toContain('explains why the loop terminates');
      vi.unstubAllGlobals();
    });

    it('includes targeting exercises only while they are shown', async () => {
      const writeText = stubClipboard();
      renderPanel();
      await userEvent.click(screen.getByRole('button', { name: /^cop/i }));
      expect(lastCopy(writeText)).not.toContain('Accumulator walkthrough');

      await userEvent.click(screen.getByLabelText('Show targeting exercises'));
      await userEvent.click(screen.getByRole('button', { name: /^cop/i }));
      const md = lastCopy(writeText);
      expect(md).toContain('Targeted by: Accumulator walkthrough');
      // The objective no exercise targets says so, rather than going silent.
      expect(md).toContain('No exercise targets this yet.');
      vi.unstubAllGlobals();
    });

    it('keeps an objective’s rolled-up state even when its criteria are filtered', async () => {
      const writeText = stubClipboard();
      renderPanel();
      // Only the untargeted criterion of a *partially* targeted objective survives;
      // the objective must still read as partial, not as untargeted.
      await userEvent.selectOptions(screen.getByLabelText('Verb'), 'predicts_traces');
      await userEvent.click(screen.getByRole('button', { name: /^cop/i }));
      expect(lastCopy(writeText)).toContain('## ◐ Trace a while loop');
      vi.unstubAllGlobals();
    });

    it('cannot be copied when the filters leave nothing', async () => {
      renderPanel();
      await userEvent.selectOptions(screen.getByLabelText('Verb'), 'debugs_corrects');
      expect(screen.getByRole('button', { name: /^cop/i })).toBeDisabled();
    });
  });

  it('asks for a module when none is selected', () => {
    renderPanel({ moduleTitle: null, objectives: [] });
    expect(screen.getByText(/Select a module/)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /copy/i })).not.toBeInTheDocument();
  });

  it('reports an empty module', () => {
    renderPanel({ objectives: [] });
    expect(screen.getByText(/No approved objectives in this module/)).toBeInTheDocument();
  });
});

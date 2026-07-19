import { describe, it, expect, vi } from 'vitest';
import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { ObjectivePicker, type PickableObjective } from './ObjectivePicker';

const MODULES = [
  { id: 1, title: 'Alpha', position: 1 },
  { id: 2, title: 'Beta', position: 2 },
];

function obj(over: Partial<PickableObjective>): PickableObjective {
  return {
    id: 1,
    slug: 'o1',
    label: 'Objective 1',
    module_id: 1,
    practice_excluded: false,
    covered: false,
    ...over,
  };
}

function noop() {}

const baseHandlers = {
  onToggle: noop,
  onSelectExcluded: noop,
};

describe('ObjectivePicker', () => {
  it('starts with only the selected module expanded', () => {
    render(
      <ObjectivePicker
        objectives={[
          obj({ id: 1, slug: 'a', label: 'In Alpha', module_id: 1 }),
          obj({ id: 2, slug: 'b', label: 'In Beta', module_id: 2 }),
        ]}
        modules={MODULES}
        selectedModuleId={2}
        selection={{}}
        {...baseHandlers}
      />,
    );
    expect(screen.queryByText('In Alpha')).not.toBeInTheDocument();
    expect(screen.getByText('In Beta')).toBeInTheDocument();
  });

  it('marks a targeted objective with the targeted state and glyph', () => {
    render(
      <ObjectivePicker
        objectives={[obj({ slug: 'a', label: 'Targeted', covered: true })]}
        modules={MODULES}
        selectedModuleId={1}
        selection={{}}
        {...baseHandlers}
      />,
    );
    const indicator = screen.getByText('Targeted').closest('[data-targeting]') as HTMLElement;
    expect(indicator).toHaveAttribute('data-targeting', 'targeted');
    expect(within(indicator).getByText('●')).toBeInTheDocument();
  });

  it('routes checking an excluded objective through the confirmation callback', async () => {
    const user = userEvent.setup();
    const onSelectExcluded = vi.fn();
    const onToggle = vi.fn();
    render(
      <ObjectivePicker
        objectives={[obj({ slug: 'x', label: 'Excluded one', practice_excluded: true })]}
        modules={MODULES}
        selectedModuleId={1}
        selection={{}}
        onToggle={onToggle}
        onSelectExcluded={onSelectExcluded}
      />,
    );
    await user.click(screen.getByRole('button', { name: /excluded from practice/i }));
    await user.click(screen.getByRole('checkbox'));
    expect(onSelectExcluded).toHaveBeenCalledTimes(1);
    expect(onToggle).not.toHaveBeenCalled();
  });

  describe('criteria mode', () => {
    const critObj = (over: Partial<PickableObjective>) =>
      obj({
        criteria: [
          { criterion_uid: 'c1', label: 'Append', position: 0 },
          { criterion_uid: 'c2', label: 'Slice', position: 1 },
        ],
        ...over,
      });

    it('expands an objective to show its criteria as checkboxes', async () => {
      const user = userEvent.setup();
      render(
        <ObjectivePicker
          objectives={[critObj({ slug: 'a', label: 'Lists' })]}
          modules={MODULES}
          selectedModuleId={1}
          selection={{}}
          onToggle={noop}
          onToggleCriterion={noop}
          onSelectExcluded={noop}
        />,
      );
      await user.click(screen.getByRole('button', { name: /criteria/i }));
      expect(screen.getByText('Append')).toBeInTheDocument();
      expect(screen.getByText('Slice')).toBeInTheDocument();
    });

    it('checking a criterion calls onToggleCriterion with its uid', async () => {
      const user = userEvent.setup();
      const onToggleCriterion = vi.fn();
      render(
        <ObjectivePicker
          objectives={[critObj({ slug: 'a', label: 'Lists' })]}
          modules={MODULES}
          selectedModuleId={1}
          selection={{}}
          onToggle={noop}
          onToggleCriterion={onToggleCriterion}
          onSelectExcluded={noop}
        />,
      );
      await user.click(screen.getByRole('button', { name: /criteria/i }));
      const appendRow = screen.getByText('Append').closest('label') as HTMLElement;
      await user.click(within(appendRow).getByRole('checkbox'));
      expect(onToggleCriterion).toHaveBeenCalledWith(
        expect.objectContaining({ slug: 'a' }),
        'c1',
        true,
      );
    });

    it('marks a selected criterion checked and shows the objective as linked', async () => {
      const user = userEvent.setup();
      render(
        <ObjectivePicker
          objectives={[critObj({ slug: 'a', label: 'Lists' })]}
          modules={MODULES}
          selectedModuleId={1}
          selection={{ a: ['c2'] }}
          onToggle={noop}
          onToggleCriterion={noop}
          onSelectExcluded={noop}
        />,
      );
      const objRow = screen.getByText('Lists').closest('.objective-row') as HTMLElement;
      // Objective checkbox is the first checkbox in the row and is checked.
      expect((within(objRow).getAllByRole('checkbox')[0] as HTMLInputElement).checked).toBe(true);
      await user.click(screen.getByRole('button', { name: /criteria/i }));
      const sliceRow = screen.getByText('Slice').closest('label') as HTMLElement;
      expect((within(sliceRow).getByRole('checkbox') as HTMLInputElement).checked).toBe(true);
    });

    // The targeting state lives on the wrapper around the label, which also
    // carries the glyph and the mouseover title.
    const stateOf = (label: string) =>
      screen.getByText(label).closest('[data-targeting]') as HTMLElement;

    it('marks each criterion by its own targeting status', async () => {
      const user = userEvent.setup();
      render(
        <ObjectivePicker
          objectives={[
            critObj({
              slug: 'a',
              label: 'Lists',
              covered: true,
              untargeted_criteria: [{ criterion_uid: 'c2', label: 'Slice' }],
            }),
          ]}
          modules={MODULES}
          selectedModuleId={1}
          selection={{}}
          onToggle={noop}
          onToggleCriterion={noop}
          onSelectExcluded={noop}
        />,
      );
      await user.click(screen.getByRole('button', { name: /criteria/i }));
      expect(stateOf('Append')).toHaveAttribute('data-targeting', 'targeted');
      expect(stateOf('Append')).toHaveAttribute('title', 'targeted by an exercise');
      expect(stateOf('Slice')).toHaveAttribute('data-targeting', 'untargeted');
      expect(stateOf('Slice')).toHaveAttribute('title', 'not targeted by any exercises');
    });

    it('distinguishes the three states by glyph, not colour alone', async () => {
      const user = userEvent.setup();
      render(
        <ObjectivePicker
          objectives={[
            critObj({
              slug: 'a',
              label: 'Lists',
              covered: true,
              untargeted_criteria: [{ criterion_uid: 'c2', label: 'Slice' }],
            }),
          ]}
          modules={MODULES}
          selectedModuleId={1}
          selection={{}}
          onToggle={noop}
          onToggleCriterion={noop}
          onSelectExcluded={noop}
        />,
      );
      // Objective is partially targeted; its two criteria are full and empty.
      expect(within(stateOf('Lists')).getByText('◐')).toBeInTheDocument();
      await user.click(screen.getByRole('button', { name: /criteria/i }));
      expect(within(stateOf('Append')).getByText('●')).toBeInTheDocument();
      expect(within(stateOf('Slice')).getByText('○')).toBeInTheDocument();
    });

    it('marks every criterion targeted when an exercise targets the whole objective', async () => {
      const user = userEvent.setup();
      render(
        <ObjectivePicker
          objectives={[critObj({ slug: 'a', label: 'Lists', covered: true, untargeted_criteria: [] })]}
          modules={MODULES}
          selectedModuleId={1}
          selection={{}}
          onToggle={noop}
          onToggleCriterion={noop}
          onSelectExcluded={noop}
        />,
      );
      expect(stateOf('Lists')).toHaveAttribute('data-targeting', 'targeted');
      await user.click(screen.getByRole('button', { name: /criteria/i }));
      expect(stateOf('Append')).toHaveAttribute('data-targeting', 'targeted');
      expect(stateOf('Slice')).toHaveAttribute('data-targeting', 'targeted');
    });

    it('marks every criterion untargeted when no exercise targets the objective', async () => {
      const user = userEvent.setup();
      render(
        <ObjectivePicker
          objectives={[critObj({ slug: 'a', label: 'Lists', covered: false })]}
          modules={MODULES}
          selectedModuleId={1}
          selection={{}}
          onToggle={noop}
          onToggleCriterion={noop}
          onSelectExcluded={noop}
        />,
      );
      expect(stateOf('Lists')).toHaveAttribute('data-targeting', 'untargeted');
      await user.click(screen.getByRole('button', { name: /criteria/i }));
      expect(stateOf('Append')).toHaveAttribute('data-targeting', 'untargeted');
      expect(stateOf('Slice')).toHaveAttribute('data-targeting', 'untargeted');
    });

    it('shows an objective with some criteria untargeted as partial, not covered', async () => {
      render(
        <ObjectivePicker
          objectives={[
            critObj({
              slug: 'a',
              label: 'Lists',
              covered: true,
              untargeted_criteria: [{ criterion_uid: 'c2', label: 'Slice' }],
            }),
          ]}
          modules={MODULES}
          selectedModuleId={1}
          selection={{}}
          onToggle={noop}
          onToggleCriterion={noop}
          onSelectExcluded={noop}
        />,
      );
      // The row reads "partially targeted" without needing to be expanded.
      const row = screen.getByText('Lists').closest('.objective-row') as HTMLElement;
      expect(row).toHaveClass('objective-row--partial');
      expect(stateOf('Lists')).toHaveAttribute('data-targeting', 'partial');
    });

    it('"Expand all selected" reveals criteria of linked objectives', async () => {
      const user = userEvent.setup();
      render(
        <ObjectivePicker
          objectives={[
            critObj({ id: 1, slug: 'a', label: 'In Alpha', module_id: 1 }),
            critObj({ id: 2, slug: 'b', label: 'In Beta', module_id: 2 }),
          ]}
          modules={MODULES}
          selectedModuleId={1}
          selection={{ b: ['c1'] }}
          onToggle={noop}
          onToggleCriterion={noop}
          onSelectExcluded={noop}
        />,
      );
      // Beta module collapsed initially → its objective hidden.
      expect(screen.queryByText('In Beta')).not.toBeInTheDocument();
      await user.click(screen.getByRole('button', { name: /expand all selected/i }));
      // The selected objective in Beta and its checked criterion are now visible.
      expect(screen.getByText('In Beta')).toBeInTheDocument();
      expect(screen.getAllByText('Append').length).toBeGreaterThan(0);
    });
  });
});

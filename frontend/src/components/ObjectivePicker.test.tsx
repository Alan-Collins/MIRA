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
    success_criteria: null,
    practice_excluded: false,
    covered: false,
    ...over,
  };
}

function noop() {}

const baseHandlers = {
  onToggle: noop,
  onChangeText: noop,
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
        mode="single"
        textLabel="Success criteria"
        selection={{}}
        {...baseHandlers}
      />,
    );
    expect(screen.queryByText('In Alpha')).not.toBeInTheDocument();
    expect(screen.getByText('In Beta')).toBeInTheDocument();
  });

  it('color-codes targeted objectives with a badge', () => {
    render(
      <ObjectivePicker
        objectives={[obj({ slug: 'a', label: 'Targeted', covered: true })]}
        modules={MODULES}
        selectedModuleId={1}
        mode="single"
        textLabel="Success criteria"
        selection={{}}
        {...baseHandlers}
      />,
    );
    expect(screen.getByText('targeted')).toBeInTheDocument();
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
        mode="single"
        textLabel="Success criteria"
        selection={{}}
        onToggle={onToggle}
        onChangeText={noop}
        onSelectExcluded={onSelectExcluded}
      />,
    );
    await user.click(screen.getByRole('button', { name: /excluded from practice/i }));
    await user.click(screen.getByRole('checkbox'));
    expect(onSelectExcluded).toHaveBeenCalledTimes(1);
    expect(onToggle).not.toHaveBeenCalled();
  });

  it('shows one text field per entry in multi mode with an add control', () => {
    render(
      <ObjectivePicker
        objectives={[obj({ slug: 'a', label: 'Multi obj' })]}
        modules={MODULES}
        selectedModuleId={1}
        mode="multi"
        textLabel="Expected answer"
        selection={{ a: ['first', 'second'] }}
        onToggle={noop}
        onChangeText={noop}
        onAddEntry={noop}
        onRemoveEntry={noop}
        onSelectExcluded={noop}
      />,
    );
    const row = screen.getByText('Multi obj').closest('.objective-row') as HTMLElement;
    expect(within(row).getAllByRole('textbox')).toHaveLength(2);
    expect(within(row).getByRole('button', { name: /add expected answer/i })).toBeInTheDocument();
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
          mode="criteria"
          textLabel=""
          selection={{}}
          onToggle={noop}
          onChangeText={noop}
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
          mode="criteria"
          textLabel=""
          selection={{}}
          onToggle={noop}
          onChangeText={noop}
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
          mode="criteria"
          textLabel=""
          selection={{ a: ['c2'] }}
          onToggle={noop}
          onChangeText={noop}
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
          mode="criteria"
          textLabel=""
          selection={{ b: ['c1'] }}
          onToggle={noop}
          onChangeText={noop}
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

  it('shows a single text field in single mode even if extra texts exist', () => {
    render(
      <ObjectivePicker
        objectives={[obj({ slug: 'a', label: 'Single obj' })]}
        modules={MODULES}
        selectedModuleId={1}
        mode="single"
        textLabel="Success criteria"
        selection={{ a: ['only'] }}
        {...baseHandlers}
      />,
    );
    const row = screen.getByText('Single obj').closest('.objective-row') as HTMLElement;
    expect(within(row).getAllByRole('textbox')).toHaveLength(1);
    expect(within(row).queryByRole('button', { name: /add expected answer/i })).not.toBeInTheDocument();
  });
});

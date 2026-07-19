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

  it('color-codes targeted objectives with a badge', () => {
    render(
      <ObjectivePicker
        objectives={[obj({ slug: 'a', label: 'Targeted', covered: true })]}
        modules={MODULES}
        selectedModuleId={1}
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

    it('color-codes each criterion by its own targeting status', async () => {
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
      const append = screen.getByText('Append');
      const slice = screen.getByText('Slice');
      expect(append).toHaveClass('criterion-target--targeted');
      expect(append).toHaveAttribute('title', 'targeted by an exercise');
      expect(slice).toHaveClass('criterion-target--untargeted');
      expect(slice).toHaveAttribute('title', 'not targeted by any exercises');
    });

    it('colors every criterion as targeted when an exercise targets the whole objective', async () => {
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
      await user.click(screen.getByRole('button', { name: /criteria/i }));
      expect(screen.getByText('Append')).toHaveClass('criterion-target--targeted');
      expect(screen.getByText('Slice')).toHaveClass('criterion-target--targeted');
    });

    it('colors every criterion as untargeted when no exercise targets the objective', async () => {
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
      await user.click(screen.getByRole('button', { name: /criteria/i }));
      expect(screen.getByText('Append')).toHaveClass('criterion-target--untargeted');
      expect(screen.getByText('Slice')).toHaveClass('criterion-target--untargeted');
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

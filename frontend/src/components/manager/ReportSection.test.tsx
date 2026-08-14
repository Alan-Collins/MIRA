import { describe, expect, it } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { ReportSection } from './ReportSection';

describe('ReportSection', () => {
  it('starts collapsed, so a view of eight tables lands as eight headings', async () => {
    render(
      <ReportSection id="status" title="Status by Student" count={48}>
        <p>body content</p>
      </ReportSection>,
    );
    expect(screen.getByRole('button', { name: /Status by Student/ })).toHaveAttribute(
      'aria-expanded',
      'false',
    );
    expect(screen.queryByText('body content')).not.toBeInTheDocument();
  });

  it('shows the row count in the header, so you can tell what is worth opening', () => {
    render(
      <ReportSection id="status" title="Status by Student" count={48}>
        <p>body</p>
      </ReportSection>,
    );
    expect(screen.getByRole('button', { name: /48 rows/ })).toBeInTheDocument();
  });

  it('reports the filtered share when a filter is narrowing the table', () => {
    render(
      <ReportSection id="status" title="Status by Student" count={3} totalCount={48}>
        <p>body</p>
      </ReportSection>,
    );
    expect(screen.getByRole('button', { name: /3 of 48/ })).toBeInTheDocument();
  });

  it('toggles open and closed', async () => {
    const user = userEvent.setup();
    render(
      <ReportSection id="status" title="Status by Student" count={2}>
        <p>body content</p>
      </ReportSection>,
    );
    const toggle = screen.getByRole('button', { name: /Status by Student/ });

    await user.click(toggle);
    expect(toggle).toHaveAttribute('aria-expanded', 'true');
    expect(screen.getByText('body content')).toBeInTheDocument();

    await user.click(toggle);
    expect(toggle).toHaveAttribute('aria-expanded', 'false');
    expect(screen.queryByText('body content')).not.toBeInTheDocument();
  });

  it('can start open, for a section that is the whole point of the page', () => {
    render(
      <ReportSection id="status" title="Sessions" count={2} defaultOpen>
        <p>body content</p>
      </ReportSection>,
    );
    expect(screen.getByText('body content')).toBeInTheDocument();
  });

  it('disappears entirely when empty and hiding is on', () => {
    render(
      <ReportSection id="gaps" title="Assignment Gaps" count={0} hideWhenEmpty>
        <p>body</p>
      </ReportSection>,
    );
    expect(screen.queryByRole('button', { name: /Assignment Gaps/ })).not.toBeInTheDocument();
  });

  it('still lists an empty section when hiding is off', () => {
    render(
      <ReportSection id="gaps" title="Assignment Gaps" count={0}>
        <p>body</p>
      </ReportSection>,
    );
    expect(screen.getByRole('button', { name: /Assignment Gaps/ })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /empty/ })).toBeInTheDocument();
  });
});

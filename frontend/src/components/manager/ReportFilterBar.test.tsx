import { describe, expect, it, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { ReportFilterBar } from './ReportFilterBar';
import { NO_REPORT_FILTERS } from '../../views/reporting/tableTools';
import type { UserRecord } from '../../views/reporting/types';

const USERS: UserRecord[] = [
  { id: 1, username: 'admin', role: 'manager' },
  { id: 6, username: 'nick', role: 'user', preferred_name: 'Nick' },
  { id: 8, username: 'anagha', role: 'user' },
];

function renderBar(onChange = vi.fn()) {
  render(
    <ReportFilterBar
      users={USERS}
      filters={NO_REPORT_FILTERS}
      onChange={onChange}
      showStudentAndStatus
      hideEmpty={false}
      onHideEmptyChange={vi.fn()}
    />,
  );
  return onChange;
}

describe('ReportFilterBar', () => {
  it('lists students only, never managers', () => {
    renderBar();
    const select = screen.getByLabelText('Student');
    expect(Array.from(select.querySelectorAll('option')).map((o) => o.textContent)).toEqual([
      'All students',
      'Nick',
      'anagha',
    ]);
  });

  it('labels a student the way the tables do, by preferred name', () => {
    // The tables render `preferred_name || username`. A dropdown showing only
    // the username makes the same person read as two different people.
    renderBar();
    expect(screen.getByRole('option', { name: 'Nick' })).toBeTruthy();
  });

  it('emits both keys for the chosen student', async () => {
    // Reporting rows name a student by username in some payloads and by
    // numeric users.id in others, so the filter has to carry both.
    const onChange = renderBar();
    await userEvent.selectOptions(screen.getByLabelText('Student'), '6');
    expect(onChange).toHaveBeenCalledWith({
      student: { userId: '6', username: 'nick' },
      status: 'all',
    });
  });

  it('clears the student filter back to null', async () => {
    const onChange = vi.fn();
    render(
      <ReportFilterBar
        users={USERS}
        filters={{ student: { userId: '6', username: 'nick' }, status: 'all' }}
        onChange={onChange}
        showStudentAndStatus
        hideEmpty={false}
        onHideEmptyChange={vi.fn()}
      />,
    );
    await userEvent.selectOptions(screen.getByLabelText('Student'), 'all');
    expect(onChange).toHaveBeenCalledWith({ student: null, status: 'all' });
  });
});

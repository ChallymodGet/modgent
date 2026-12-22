import { describe, expect, it, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { JobTable } from './JobTable';
import type { Job, JobActions } from '../../types';

const job = (overrides: Partial<Job>): Job => ({
  job_id: '1',
  title: 'Product Designer',
  company: 'Acme',
  location: 'Remote',
  url: 'https://example.com/job',
  match_score: 82,
  status: 'Not Reviewed',
  ...overrides,
});

const actions = (): JobActions => ({ apply: vi.fn(), continue: vi.fn(), setStatus: vi.fn() });

describe('JobTable', () => {
  it('shows the "none yet" message when there are no jobs at all', () => {
    render(<JobTable jobs={[]} total={0} whenNone="No jobs found." actions={actions()} />);
    expect(screen.getByText('No jobs found.')).toBeInTheDocument();
  });

  it('shows the date message when jobs exist but none match the filter', () => {
    render(<JobTable jobs={[]} total={3} whenNone="No jobs found." actions={actions()} />);
    expect(screen.getByText('Nothing was added on that date.')).toBeInTheDocument();
  });

  it('groups by status and links to the original posting', () => {
    render(<JobTable jobs={[job({ job_id: 'a', status: 'Applied' }), job({ job_id: 'b', status: 'Needs you' })]} total={2} whenNone="" actions={actions()} />);
    const badges = screen.getAllByText(/^(Applied|Needs you)$/).map((el) => el.textContent);
    expect(badges).toEqual(['Needs you', 'Applied']);
    expect(screen.getAllByRole('link', { name: 'Open the original posting' })[0]).toHaveAttribute('href', 'https://example.com/job');
  });

  it('wires the inline buttons to the job', async () => {
    const handlers = actions();
    render(<JobTable jobs={[job({ job_id: '7' })]} total={1} whenNone="" actions={handlers} />);
    await userEvent.click(screen.getByRole('button', { name: 'Apply' }));
    expect(handlers.apply).toHaveBeenCalledWith('7');
  });

  it('puts the third action in the "more" menu', async () => {
    const handlers = actions();
    render(<JobTable jobs={[job({ job_id: '9', status: 'Needs you' })]} total={1} whenNone="" actions={handlers} />);

    expect(screen.queryByRole('menuitem', { name: 'Mark applied' })).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'More actions' }));
    await userEvent.click(screen.getByRole('menuitem', { name: 'Mark applied' }));

    expect(handlers.setStatus).toHaveBeenCalledWith('9', 'Applied');
    expect(screen.queryByRole('menu')).not.toBeInTheDocument();
  });

  it('offers Mark applied instead of Apply when the server cannot automate', async () => {
    const setStatus = vi.fn();
    render(<JobTable jobs={[job({ job_id: '3' })]} total={1} whenNone="" actions={{ setStatus }} />);
    expect(screen.queryByRole('button', { name: 'Apply' })).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Mark applied' }));
    expect(setStatus).toHaveBeenCalledWith('3', 'Applied');
  });
});

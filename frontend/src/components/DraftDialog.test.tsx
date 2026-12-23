import { afterEach, describe, expect, it, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { DraftDialog, usageLabel } from './DraftDialog';
import type { DraftStatus, Job } from '../types';

const job = { job_id: 'j1', title: 'Designer', company: 'Acme' } as Job;
const hosted: DraftStatus = { enabled: true, provider: 'gateway', reason: null, used_today: 2, daily_limit: 10 };
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });

describe('DraftDialog', () => {
  afterEach(() => vi.unstubAllGlobals());

  it('drafts a cover letter, shows it to edit, and updates the count', async () => {
    const fetchMock = vi.fn(async () => json({ text: 'Dear Acme…', status: { ...hosted, used_today: 3 } }));
    vi.stubGlobal('fetch', fetchMock);
    const onStatus = vi.fn();
    render(<DraftDialog job={job} status={hosted} onStatus={onStatus} onClose={() => {}} />);

    expect(screen.getByText('2 of 10 drafts used today')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Draft a cover letter' }));

    expect(await screen.findByRole('textbox', { name: 'Draft' })).toHaveValue('Dear Acme…');
    expect(fetchMock).toHaveBeenCalledWith('/drafts/cover-letter', expect.objectContaining({ method: 'POST', body: JSON.stringify({ job_id: 'j1' }) }));
    expect(onStatus).toHaveBeenCalledWith({ ...hosted, used_today: 3 });
  });

  it('drafts an answer to a typed question', async () => {
    const fetchMock = vi.fn(async () => json({ text: 'Because…', status: hosted }));
    vi.stubGlobal('fetch', fetchMock);
    render(<DraftDialog job={job} status={hosted} onStatus={() => {}} onClose={() => {}} />);

    const button = screen.getByRole('button', { name: 'Draft an answer' });
    expect(button).toBeDisabled();
    await userEvent.type(screen.getByLabelText('Or a question from the application'), 'Why us?');
    await userEvent.click(button);

    expect(await screen.findByRole('textbox', { name: 'Draft' })).toHaveValue('Because…');
    expect(fetchMock).toHaveBeenCalledWith('/drafts/answer', expect.objectContaining({ body: JSON.stringify({ job_id: 'j1', question: 'Why us?' }) }));
  });

  it('shows why drafting is unavailable and the server error', async () => {
    const blocked = { ...hosted, enabled: false, reason: "You've used today's 10 drafts." };
    const { unmount } = render(<DraftDialog job={job} status={blocked} onStatus={() => {}} onClose={() => {}} />);
    expect(screen.getByRole('button', { name: 'Draft a cover letter' })).toBeDisabled();
    expect(screen.getByText("You've used today's 10 drafts.")).toBeInTheDocument();
    unmount();

    vi.stubGlobal('fetch', vi.fn(async () => json({ detail: 'This month’s AI budget for the site is used up.' }, 429)));
    render(<DraftDialog job={job} status={hosted} onStatus={() => {}} onClose={() => {}} />);
    await userEvent.click(screen.getByRole('button', { name: 'Draft a cover letter' }));
    expect(await screen.findByText(/budget for the site is used up/)).toBeInTheDocument();
  });

  it('closes on Escape', async () => {
    const onClose = vi.fn();
    render(<DraftDialog job={job} status={hosted} onStatus={() => {}} onClose={onClose} />);
    await userEvent.keyboard('{Escape}');
    expect(onClose).toHaveBeenCalled();
  });

  it('has no usage line for free local drafting', () => {
    expect(usageLabel({ enabled: true, provider: 'ollama', reason: null, used_today: 0, daily_limit: null })).toBeNull();
  });
});

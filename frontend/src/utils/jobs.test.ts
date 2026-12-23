import { describe, expect, it } from 'vitest';
import { actionsForStatus, byNewestThenScore, byScore, groupJobsByStatus } from './jobs';
import type { Job } from '../types';

const job = (overrides: Partial<Job>): Job => ({
  job_id: '1',
  title: 'Designer',
  company: 'Acme',
  location: 'Remote',
  url: 'https://example.com',
  match_score: 50,
  status: 'Not Reviewed',
  ...overrides,
});

describe('actionsForStatus', () => {
  it('offers Continue first when the agent is waiting on the user', () => {
    expect(actionsForStatus('Needs you').map((a) => a.label)).toEqual(['Continue', 'Apply', 'Mark applied']);
    expect(actionsForStatus('Needs you')[2]).toMatchObject({ kind: 'status', status: 'Applied' });
  });

  it('offers only manual follow-up statuses after applying', () => {
    expect(actionsForStatus('Applied').map((a) => a.status)).toEqual(['Interviewing', 'Ghosted']);
    expect(actionsForStatus('Interviewing').map((a) => a.status)).toEqual(['Offer', 'Ghosted']);
  });

  it('offers Apply for new jobs and nothing for an offer', () => {
    expect(actionsForStatus('Not Reviewed')).toEqual([{ label: 'Apply', kind: 'apply', variant: 'primary' }]);
    expect(actionsForStatus('Offer')).toEqual([]);
  });

  it('never offers a submit action', () => {
    const all = ['Not Reviewed', 'Needs you', 'Pending Review', 'Ready to Submit', 'Applied', 'Interviewing', 'Offer', 'Ghosted'];
    for (const status of all) {
      expect(actionsForStatus(status).some((a) => /submit/i.test(a.label))).toBe(false);
    }
  });
});

describe('actionsForStatus without automation (hosted)', () => {
  it('offers only Mark applied before applying', () => {
    for (const status of ['Not Reviewed', 'Needs you', 'Pending Review', 'Ready to Submit']) {
      expect(actionsForStatus(status, { automation: false })).toEqual([
        { label: 'Mark applied', kind: 'status', status: 'Applied', variant: 'primary' },
      ]);
    }
  });

  it('keeps the follow-up statuses after applying', () => {
    expect(actionsForStatus('Applied', { automation: false }).map((a) => a.status)).toEqual(['Interviewing', 'Ghosted']);
  });

  it('offers an AI draft only before applying, and only when drafting is on', () => {
    expect(actionsForStatus('Not Reviewed', { automation: false, drafts: true }).map((a) => a.label)).toEqual(['Mark applied', 'Draft with AI']);
    expect(actionsForStatus('Needs you', { drafts: true }).map((a) => a.label)).toEqual(['Continue', 'Apply', 'Mark applied', 'Draft with AI']);
    expect(actionsForStatus('Not Reviewed', { drafts: true }).map((a) => a.label)).toEqual(['Apply', 'Draft with AI']);
    expect(actionsForStatus('Applied', { drafts: true }).some((a) => a.kind === 'draft')).toBe(false);
    expect(actionsForStatus('Not Reviewed', { automation: false }).some((a) => a.kind === 'draft')).toBe(false);
  });
});

describe('groupJobsByStatus', () => {
  it('puts jobs that need the user first and unknown statuses last', () => {
    const groups = groupJobsByStatus([
      job({ job_id: 'a', status: 'Applied' }),
      job({ job_id: 'b', status: 'Mystery' }),
      job({ job_id: 'c', status: 'Needs you' }),
      job({ job_id: 'd', status: 'Applied' }),
    ]);
    expect(groups.map((g) => g.status)).toEqual(['Needs you', 'Applied', 'Mystery']);
    expect(groups[1].jobs.map((j) => j.job_id)).toEqual(['a', 'd']);
  });
});

describe('sorters', () => {
  it('byScore puts the best match first', () => {
    const sorted = [job({ job_id: 'low', match_score: 10 }), job({ job_id: 'high', match_score: 90 })].sort(byScore);
    expect(sorted[0].job_id).toBe('high');
  });

  it('byNewestThenScore breaks date ties by score', () => {
    const sorted = [
      job({ job_id: 'old', date_added: '2026-01-01' }),
      job({ job_id: 'new-low', date_added: '2026-02-01', match_score: 10 }),
      job({ job_id: 'new-high', date_added: '2026-02-01', match_score: 90 }),
    ].sort(byNewestThenScore);
    expect(sorted.map((j) => j.job_id)).toEqual(['new-high', 'new-low', 'old']);
  });
});

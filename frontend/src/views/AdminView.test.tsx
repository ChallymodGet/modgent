import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { AdminView } from './AdminView';
import { visibleTabs } from '../components/layout/Navigation';
import type { AdminHealth, AdminStats, AdminUser } from '../types';

const day = (date: string, extra: Partial<AdminStats['daily'][number]> = {}) => ({ date, signups: 0, active: 0, scans: 0, scans_failed: 0, fills: 0, jobs: 0, ...extra });

const stats: AdminStats = {
  days: 7,
  generated_at: '2027-01-01T10:00:00Z',
  problem: '',
  totals: {
    accounts: 12, accounts_source: 'clerk', new_accounts: 3, profiles: 10, ready: 6, active_7d: 5, active_30d: 9,
    extension_connected: 4, extension_active_7d: 2, fills: 17, scans: 20, scans_failed: 2, jobs_found: 140, jobs_applied: 11,
    digest_optins: 3, emails_sent: 6, emails_failed: 1, learned_answers: 40, watched_companies: 8, ai_drafts: 0,
    ai_spend_month_usd: 0, ai_budget_usd: 0,
  },
  daily: [day('2026-12-26'), day('2026-12-27', { signups: 2, scans: 4, scans_failed: 1 }), day('2026-12-28'), day('2026-12-29'), day('2026-12-30'), day('2026-12-31'), day('2027-01-01', { signups: 1 })],
  funnel: [{ label: 'Signed up', count: 12 }, { label: 'Ran a scan', count: 6 }],
  job_statuses: [{ label: 'Applied', count: 11 }],
  sites: [{ site: 'jobs.lever.co', fills: 9, users: 2, complete_pct: 78 }],
  sources: [
    { name: 'Adzuna', runs: 5, ok: 0, jobs: 0, success_pct: 0, last_ok: null, last_error: 'api.adzuna.com refused the API key', last_error_at: '2027-01-01T06:05:00Z' },
    { name: 'Remotive', runs: 5, ok: 5, jobs: 60, success_pct: 100, last_ok: '2027-01-01T06:05:00Z', last_error: '', last_error_at: null },
  ],
};

const users: AdminUser[] = [
  { user_id: 'user_1', email: 'ada@example.com', name: 'Ada', signed_up: '2026-12-27T09:00:00Z', last_active: null, has_profile: true, has_cv: true, has_roles: true, jobs: 30, applied: 4, scans: 6, last_scan: null, extension: true, extension_last_used: null, fills: 9, email_digest: true },
  { user_id: 'user_2', email: 'bo@example.com', name: '', signed_up: null, last_active: null, has_profile: false, has_cv: false, has_roles: false, jobs: 0, applied: 0, scans: 0, last_scan: null, extension: false, extension_last_used: null, fills: 0, email_digest: false },
];

const health: AdminHealth = {
  checked_at: '2027-01-01T10:00:00Z', mode: 'hosted', version: 'abc1234', region: 'iad1',
  checks: [
    { name: 'Database', state: 'ok', detail: 'Postgres, answered in 12 ms' },
    { name: 'Daily email', state: 'warn', detail: 'Sending from the test address.' },
  ],
};

function mockApi() {
  const fetchMock = vi.fn(async (url: string) => {
    const body = url.startsWith('/admin/stats') ? stats : url.startsWith('/admin/users') ? { users, problem: '' } : health;
    return new Response(JSON.stringify(body), { status: 200, headers: { 'Content-Type': 'application/json' } });
  });
  vi.stubGlobal('fetch', fetchMock);
  return fetchMock;
}

afterEach(() => vi.unstubAllGlobals());

describe('AdminView', () => {
  it('shows headline numbers, charts, sources, health and people', async () => {
    mockApi();
    render(<AdminView />);

    expect(await screen.findByText('Accounts')).toBeInTheDocument();
    expect(screen.getByText('+3 in 7 days')).toBeInTheDocument();
    // Each day is a labelled bar, so a screen reader hears the numbers.
    expect(screen.getByLabelText(/27.*: 4 scans, 1 failed/)).toBeInTheDocument();
    expect(screen.getByText('api.adzuna.com refused the API key', { exact: false })).toBeInTheDocument();
    expect(screen.getByText('1 to check', { exact: false })).toBeInTheDocument();
    expect(screen.getByText('People (2)')).toBeInTheDocument();
  });

  it('searches people and asks for the chosen range', async () => {
    const fetchMock = mockApi();
    render(<AdminView />);
    await screen.findByText('People (2)');

    await userEvent.type(screen.getByLabelText('Search people'), 'bo@');
    const table = screen.getByText('People (2)').closest('section')!;
    expect(within(table).queryByText('ada@example.com')).not.toBeInTheDocument();
    expect(within(table).getByText('bo@example.com')).toBeInTheDocument();

    await userEvent.selectOptions(screen.getByLabelText('Time range'), '90');
    expect(fetchMock.mock.calls.some(([url]) => String(url).includes('days=90'))).toBe(true);
  });
});

describe('visibleTabs', () => {
  it('shows the Admin tab only to admins', () => {
    expect(visibleTabs(false).map((tab) => tab.id)).not.toContain('admin');
    expect(visibleTabs(true).map((tab) => tab.id)).toContain('admin');
  });
});

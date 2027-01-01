import { useMemo, useState } from 'react';
import { AlertTriangle, CheckCircle2, MinusCircle, RefreshCw, XCircle } from 'lucide-react';
import { useAdminData } from '../hooks/useAdmin';
import { formatWhen } from '../utils/dates';
import { cn } from '../utils/cn';
import type { AdminHealth, AdminSource, AdminStats, AdminUser, HealthState } from '../types';
import { Button } from '../components/ui/Button';
import { Select, fieldClasses } from '../components/ui/Input';
import { Card, EmptyState, LoadingState, SectionHeader } from '../components/ui/Surface';
import { DailyBars, HBars, Panel, StatTile } from '../components/admin/Charts';

const RANGES = [
  { value: '7', label: 'Last 7 days' },
  { value: '30', label: 'Last 30 days' },
  { value: '90', label: 'Last 90 days' },
];

const pct = (part: number, whole: number) => (whole ? Math.round((100 * part) / whole) : 0);

/** The operator's view of the whole site: people, usage, job sources and system health. */
export function AdminView() {
  const [days, setDays] = useState(30);
  const { stats, users, usersProblem, health, error, loading, refresh } = useAdminData(days);

  const header = (
    <SectionHeader
      title="Admin"
      description="How many people use ModGent, what they use, and whether each part of the site is working. Counts only: nobody's CV, answers or typed values are shown."
      action={
        <div className="flex items-center gap-2">
          <Select aria-label="Time range" options={RANGES} value={String(days)} onChange={(event) => setDays(Number(event.target.value))} className="h-9 w-36" />
          <Button variant="secondary" size="sm" onClick={refresh} isLoading={loading} className="h-9">
            <RefreshCw size={14} strokeWidth={1.75} />
            Refresh
          </Button>
        </div>
      }
    />
  );

  if (error) {
    return (
      <div className="mx-auto max-w-6xl">
        {header}
        <EmptyState message={error} />
      </div>
    );
  }
  if (!stats || !health) {
    return (
      <div className="mx-auto max-w-6xl">
        {header}
        <LoadingState />
      </div>
    );
  }

  return (
    <div className="mx-auto max-w-6xl space-y-6">
      {header}
      {stats.problem && <p className="rounded-xl border border-warning/30 bg-warning/10 px-3 py-2 text-xs text-ink">{stats.problem}</p>}
      <Headline stats={stats} />
      <Activity stats={stats} />
      <div className="grid gap-4 lg:grid-cols-2">
        <Panel title="From sign-up to applying" description="How far people get. Each step counts people, not actions.">
          <HBars rows={stats.funnel} format={(count) => `${count} · ${pct(count, stats.funnel[0]?.count ?? 0)}%`} />
        </Panel>
        <Panel title="Jobs by status" description="Every job saved for every user, as it stands now.">
          <HBars rows={stats.job_statuses} />
        </Panel>
      </div>
      <div className="grid gap-4 lg:grid-cols-2">
        <SourcesTable sources={stats.sources} days={stats.days} />
        <SitesTable stats={stats} />
      </div>
      <HealthPanel health={health} />
      <UsersTable users={users} problem={usersProblem} />
      <p className="text-center text-[11px] text-ink-faint">Updated {formatWhen(stats.generated_at)}</p>
    </div>
  );
}

function Headline({ stats }: { stats: AdminStats }) {
  const t = stats.totals;
  const range = `${stats.days} days`;
  return (
    <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5">
      <StatTile label="Accounts" value={t.accounts} hint={`+${t.new_accounts} in ${range}${t.accounts_source === 'profiles' ? ' · from profiles' : ''}`} />
      <StatTile label="Active, 7 days" value={t.active_7d} hint={`${t.active_30d} in 30 days`} />
      <StatTile label="Ready to scan" value={t.ready} hint={`${pct(t.ready, t.profiles)}% have a CV and roles`} />
      <StatTile label="Extension" value={t.extension_connected} hint={`${t.extension_active_7d} used it this week · ${t.fills} fills`} />
      <StatTile label={`Scans, ${range}`} value={t.scans} hint={`${t.scans_failed} failed (${pct(t.scans_failed, t.scans)}%)`} />
      <StatTile label="Jobs applied" value={t.jobs_applied} hint={`of ${t.jobs_found} found`} />
      <StatTile label="Daily email" value={t.digest_optins} hint={`opted in · ${t.emails_sent} sent, ${t.emails_failed} failed`} />
      <StatTile label={`AI drafts, ${range}`} value={t.ai_drafts} hint={t.ai_budget_usd > 0 ? `$${t.ai_spend_month_usd.toFixed(2)} of $${t.ai_budget_usd.toFixed(2)} this month` : 'Off: no monthly budget'} />
      <StatTile label="Answers learned" value={t.learned_answers} />
      <StatTile label="Companies watched" value={t.watched_companies} />
    </div>
  );
}

function Activity({ stats }: { stats: AdminStats }) {
  const series = useMemo(
    () => ({
      signups: stats.daily.map((d) => ({ date: d.date, value: d.signups })),
      active: stats.daily.map((d) => ({ date: d.date, value: d.active })),
      scans: stats.daily.map((d) => ({ date: d.date, value: d.scans, note: d.scans_failed ? `${d.scans_failed} failed` : undefined })),
      fills: stats.daily.map((d) => ({ date: d.date, value: d.fills })),
      jobs: stats.daily.map((d) => ({ date: d.date, value: d.jobs })),
    }),
    [stats.daily]
  );
  return (
    <div className="space-y-4">
      <div className="grid gap-4 md:grid-cols-2">
        <Panel title="Sign-ups per day">
          <DailyBars points={series.signups} valueLabel="Sign-ups" />
        </Panel>
        <Panel title="Active people per day" description="Opened the app or used the extension.">
          <DailyBars points={series.active} valueLabel="People" />
        </Panel>
      </div>
      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
        <Panel title="Scans per day" description="Manual and daily scans together.">
          <DailyBars points={series.scans} valueLabel="Scans" />
        </Panel>
        <Panel title="Extension fills per day">
          <DailyBars points={series.fills} valueLabel="Fills" />
        </Panel>
        <Panel title="New jobs saved per day">
          <DailyBars points={series.jobs} valueLabel="Jobs" />
        </Panel>
      </div>
    </div>
  );
}

const STATE_STYLE: Record<HealthState, { Icon: typeof CheckCircle2; label: string; className: string }> = {
  ok: { Icon: CheckCircle2, label: 'Working', className: 'text-success' },
  warn: { Icon: AlertTriangle, label: 'Check', className: 'text-warning' },
  fail: { Icon: XCircle, label: 'Broken', className: 'text-danger' },
  off: { Icon: MinusCircle, label: 'Off', className: 'text-ink-faint' },
};

/** A status is always an icon and a word, never color alone. */
function StateLabel({ state }: { state: HealthState }) {
  const { Icon, label, className } = STATE_STYLE[state];
  return (
    <span className={cn('inline-flex items-center gap-1.5 text-xs font-medium', className)}>
      <Icon size={14} strokeWidth={2} aria-hidden />
      {label}
    </span>
  );
}

function sourceState(source: AdminSource): HealthState {
  if (source.success_pct >= 90) return 'ok';
  return source.ok === 0 ? 'fail' : 'warn';
}

const th = 'px-3 py-2 text-left text-[11px] font-normal text-ink-faint';
const td = 'px-3 py-2 align-top';

function SourcesTable({ sources, days }: { sources: AdminSource[]; days: number }) {
  return (
    <Panel title="Job sources" description={`Every read of each source during scans in the last ${days} days. Worst first.`}>
      {sources.length === 0 ? (
        <EmptyState inline message="No scans in this range." />
      ) : (
        <div className="-mx-4 overflow-x-auto sm:-mx-5">
          <table className="w-full text-xs">
            <thead>
              <tr className="border-b border-line">
                <th className={th}>Source</th>
                <th className={th}>Status</th>
                <th className={cn(th, 'text-right')}>Reads</th>
                <th className={cn(th, 'text-right')}>Worked</th>
                <th className={cn(th, 'text-right')}>Jobs</th>
              </tr>
            </thead>
            <tbody>
              {sources.map((source) => (
                <tr key={source.name} className="border-b border-line last:border-0">
                  <td className={td}>
                    <p className="font-medium text-ink">{source.name}</p>
                    {source.last_error && sourceState(source) !== 'ok' && (
                      <p className="mt-0.5 max-w-[26ch] text-[11px] leading-snug text-ink-faint">
                        {source.last_error} · {formatWhen(source.last_error_at)}
                      </p>
                    )}
                  </td>
                  <td className={td}>
                    <StateLabel state={sourceState(source)} />
                  </td>
                  <td className={cn(td, 'text-right tabular-nums')}>{source.runs}</td>
                  <td className={cn(td, 'text-right tabular-nums')}>{source.success_pct}%</td>
                  <td className={cn(td, 'text-right tabular-nums')}>{source.jobs}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Panel>
  );
}

function SitesTable({ stats }: { stats: AdminStats }) {
  return (
    <Panel title="Where the extension fills" description="The sites people filled most, and how often nothing was left for them to type.">
      {stats.sites.length === 0 ? (
        <EmptyState inline message="No fills in this range." />
      ) : (
        <HBars
          rows={stats.sites.map((site) => ({ label: site.site, count: site.fills }))}
          format={(count, index) => `${count} · ${stats.sites[index].complete_pct}% full`}
        />
      )}
    </Panel>
  );
}

function HealthPanel({ health }: { health: AdminHealth }) {
  const broken = health.checks.filter((check) => check.state === 'fail').length;
  const warnings = health.checks.filter((check) => check.state === 'warn').length;
  const summary = broken ? `${broken} broken` : warnings ? `${warnings} to check` : 'Everything is working';
  return (
    <Panel
      title="System health"
      description={`${summary}. ${health.mode === 'hosted' ? 'Hosted' : 'Local'} · version ${health.version} · ${health.region} · checked ${formatWhen(health.checked_at)}`}
    >
      <ul className="grid gap-x-6 sm:grid-cols-2">
        {health.checks.map((check) => (
          <li key={check.name} className="flex items-start justify-between gap-3 border-b border-line py-2.5 text-xs last:border-0 sm:[&:nth-last-child(2)]:border-0">
            <div className="min-w-0">
              <p className="font-medium text-ink">{check.name}</p>
              <p className="mt-0.5 leading-snug text-ink-soft">{check.detail}</p>
            </div>
            <StateLabel state={check.state} />
          </li>
        ))}
      </ul>
    </Panel>
  );
}

function Yes({ on }: { on: boolean }) {
  return on ? <span className="text-ink">Yes</span> : <span className="text-ink-faint">No</span>;
}

function UsersTable({ users, problem }: { users: AdminUser[]; problem: string }) {
  const [query, setQuery] = useState('');
  const shown = users.filter((user) => `${user.email} ${user.name} ${user.user_id}`.toLowerCase().includes(query.trim().toLowerCase()));
  return (
    <Card className="overflow-hidden">
      <div className="flex flex-wrap items-end justify-between gap-3 p-4 sm:p-5">
        <div>
          <h4 className="text-sm font-medium text-ink">People ({users.length})</h4>
          <p className="mt-0.5 text-xs text-ink-soft">{problem || 'Accounts from Clerk, with what each has set up and used.'}</p>
        </div>
        <input
          type="search"
          value={query}
          onChange={(event) => setQuery(event.target.value)}
          placeholder="Search email or id"
          aria-label="Search people"
          className={cn(fieldClasses, 'h-9 w-full px-3 text-sm sm:w-64')}
        />
      </div>
      {shown.length === 0 ? (
        <EmptyState inline message={users.length ? 'Nobody matches that search.' : 'No accounts yet.'} />
      ) : (
        <div className="max-h-[32rem] overflow-auto">
          <table className="w-full min-w-[860px] text-xs">
            <thead className="sticky top-0 bg-surface">
              <tr className="border-y border-line">
                <th className={th}>Person</th>
                <th className={th}>Signed up</th>
                <th className={th}>Last active</th>
                <th className={th}>CV</th>
                <th className={th}>Roles</th>
                <th className={cn(th, 'text-right')}>Scans</th>
                <th className={cn(th, 'text-right')}>Jobs</th>
                <th className={cn(th, 'text-right')}>Applied</th>
                <th className={th}>Extension</th>
                <th className={cn(th, 'text-right')}>Fills</th>
                <th className={th}>Email</th>
              </tr>
            </thead>
            <tbody>
              {shown.map((user) => (
                <tr key={user.user_id} className="border-b border-line last:border-0 hover:bg-surface-muted/60">
                  <td className={td}>
                    <p className="font-medium text-ink">{user.email || user.name || 'No email'}</p>
                    <p className="font-mono text-[10px] text-ink-faint">{user.user_id}</p>
                  </td>
                  <td className={cn(td, 'whitespace-nowrap text-ink-soft')}>{formatWhen(user.signed_up) || '—'}</td>
                  <td className={cn(td, 'whitespace-nowrap text-ink-soft')}>{formatWhen(user.last_active) || '—'}</td>
                  <td className={td}>
                    <Yes on={user.has_cv} />
                  </td>
                  <td className={td}>
                    <Yes on={user.has_roles} />
                  </td>
                  <td className={cn(td, 'text-right tabular-nums')}>{user.scans}</td>
                  <td className={cn(td, 'text-right tabular-nums')}>{user.jobs}</td>
                  <td className={cn(td, 'text-right tabular-nums')}>{user.applied}</td>
                  <td className={cn(td, 'whitespace-nowrap')}>
                    {user.extension ? <span className="text-ink">{user.extension_last_used ? formatWhen(user.extension_last_used) : 'Connected'}</span> : <Yes on={false} />}
                  </td>
                  <td className={cn(td, 'text-right tabular-nums')}>{user.fills}</td>
                  <td className={td}>
                    <Yes on={user.email_digest} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Card>
  );
}

import { MapPin, ExternalLink } from 'lucide-react';
import { cn } from '../../utils/cn';
import { formatDay } from '../../utils/dates';
import { actionsForStatus, type JobAction } from '../../utils/jobs';
import type { Job, JobActions } from '../../types';
import { Button, iconButtonClasses } from '../ui/Button';
import { ConfidenceIndicator } from '../ui/ConfidenceIndicator';
import { ActionMenu } from '../ui/ActionMenu';

/** Buttons shown inline; the rest go in the "more" menu. */
const VISIBLE_ACTIONS = 2;

// Table columns apply from lg; narrower screens stack each card instead.
export const jobTableColumns = 'lg:grid-cols-[minmax(12rem,1fr)_7.5rem_11.5rem]';

function run(action: JobAction, job: Job, actions: JobActions) {
  if (action.kind === 'continue') actions.continue?.(job.job_id);
  else if (action.kind === 'apply') actions.apply?.(job.job_id);
  else if (action.kind === 'draft') actions.draft?.(job.job_id);
  else if (action.status) actions.setStatus(job.job_id, action.status);
}

export function JobCard({ job, actions, className }: { job: Job; actions: JobActions; className?: string }) {
  const available = actionsForStatus(job.status, { automation: Boolean(actions.apply), drafts: Boolean(actions.draft) });
  const visible = available.slice(0, VISIBLE_ACTIONS);
  const overflow = available.slice(VISIBLE_ACTIONS);

  return (
    <article className={cn('group grid items-center gap-3 border-b border-line bg-surface px-4 py-3.5 last:border-b-0 lg:gap-4', jobTableColumns, className)}>
      <div className="min-w-0">
        <h3 className="truncate text-sm font-medium tracking-tight text-ink">{job.title}</h3>
        <div className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-0.5 text-xs text-ink-soft">
          <span className="truncate">{job.company}</span>
          <span className="text-ink-faint">·</span>
          <span className="inline-flex min-w-0 items-center gap-1">
            <MapPin size={12} strokeWidth={1.75} className="shrink-0" />
            <span className="truncate">{job.location}</span>
          </span>
          {job.date_added && <span className="font-mono text-[11px] tabular-nums text-ink-faint">Added {formatDay(job.date_added)}</span>}
        </div>
      </div>

      {/* A row of its own when stacked; `contents` turns it back into two table columns on lg. */}
      <div className="flex items-center justify-between gap-3 lg:contents">
        <ConfidenceIndicator score={job.match_score} />

        <div className="flex items-center justify-end gap-1">
          <a
            href={job.url}
            target="_blank"
            rel="noopener noreferrer"
            className={iconButtonClasses({ compact: true })}
            title="Open the original posting"
            aria-label="Open the original posting"
          >
            <ExternalLink size={14} strokeWidth={1.75} />
          </a>
          {overflow.length > 0 && (
            <ActionMenu items={overflow.map((action) => ({ label: action.label, onSelect: () => run(action, job, actions) }))} />
          )}
          {[...visible].reverse().map((action) => (
            <Button key={action.label} variant={action.variant} size="sm" onClick={() => run(action, job, actions)} className="max-lg:h-9 max-lg:px-3">
              {action.label}
            </Button>
          ))}
        </div>
      </div>
    </article>
  );
}

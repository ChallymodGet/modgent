import { cn } from '../../utils/cn';
import { groupJobsByStatus } from '../../utils/jobs';
import type { Job, JobActions } from '../../types';
import { StatusBadge } from '../ui/StatusBadge';
import { Card, EmptyState, emptyMessage } from '../ui/Surface';
import { JobCard, jobTableColumns } from './JobCard';

interface JobTableProps {
  /** Jobs to show, already filtered and sorted. */
  jobs: Job[];
  /** How many jobs exist before filtering, to tell "none yet" from "none on that date". */
  total: number;
  whenNone: string;
  actions: JobActions;
}

/** Jobs grouped by status. Table columns from lg up; below that each card stacks. */
export function JobTable({ jobs, total, whenNone, actions }: JobTableProps) {
  const empty = emptyMessage(total, jobs.length, whenNone);
  if (empty) return <EmptyState message={empty} />;

  return (
    <Card className="overflow-hidden">
      <div className={cn('hidden items-center gap-4 border-b border-line px-4 py-2 text-[11px] text-ink-faint lg:grid', jobTableColumns)}>
        <span>Role</span>
        <span>Match</span>
        <span className="text-right">Actions</span>
      </div>
      {groupJobsByStatus(jobs).map((group) => (
        <div key={group.status}>
          <div className="flex items-center gap-2 border-b border-line bg-surface-muted/70 px-4 py-1.5">
            <StatusBadge status={group.status} />
            <span className="font-mono text-[11px] tabular-nums text-ink-faint">{group.jobs.length}</span>
          </div>
          {group.jobs.map((job) => (
            <JobCard key={job.job_id} job={job} actions={actions} />
          ))}
        </div>
      ))}
    </Card>
  );
}

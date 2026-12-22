import { cn } from '../../utils/cn';
import type { JobStatus } from '../../types';

const statusStyles: Record<JobStatus, string> = {
  Applied: 'bg-success/12 text-success',
  'Pending Review': 'bg-info/12 text-info',
  'Ready to Submit': 'bg-warning/14 text-warning',
  'Needs you': 'bg-warning/14 text-warning',
  Interviewing: 'bg-info/12 text-info',
  Ghosted: 'bg-surface-muted text-ink-faint',
  Offer: 'bg-success text-accent-ink',
  'Not Reviewed': 'bg-surface-muted text-ink-soft',
};

export const StatusBadge = ({ status, className }: { status: string; className?: string }) => (
  <span
    className={cn(
      'inline-flex shrink-0 items-center rounded-md px-1.5 py-0.5 text-[10px] font-medium tracking-wide',
      statusStyles[status as JobStatus] ?? 'bg-surface-muted text-ink-soft',
      className
    )}
  >
    {status}
  </span>
);

import type { Job } from '../types';

/** Statuses where the agent has paused and the user has to act. */
export const WAITING_ON_YOU = new Set(['Pending Review', 'Ready to Submit', 'Needs you']);

/** What can happen after the user has applied. Set by hand; the agent never does. */
export const NEXT_STEPS: Record<string, string[]> = {
  Applied: ['Interviewing', 'Ghosted'],
  Interviewing: ['Offer', 'Ghosted'],
  Ghosted: ['Interviewing'],
};

/** Display order of status groups: what needs the user first. */
export const STATUS_ORDER = ['Needs you', 'Pending Review', 'Ready to Submit', 'Not Reviewed', 'Interviewing', 'Offer', 'Applied', 'Ghosted'];

export type JobActionKind = 'continue' | 'apply' | 'status' | 'draft';

export interface JobAction {
  label: string;
  kind: JobActionKind;
  /** For kind "status": the status to set. */
  status?: string;
  variant: 'primary' | 'secondary';
}

const MARK_APPLIED: JobAction = { label: 'Mark applied', kind: 'status', status: 'Applied', variant: 'secondary' };
const DRAFT: JobAction = { label: 'Draft with AI', kind: 'draft', variant: 'secondary' };

/**
 * The buttons a job row offers, most important first. Without automation
 * (hosted mode) the user applies on the site themselves, so the only
 * pre-application action is marking it applied. With drafting on, jobs not yet
 * applied to also offer an AI draft (a cover letter or answers).
 */
export function actionsForStatus(status: string, { automation = true, drafts = false } = {}): JobAction[] {
  const beforeApplying = WAITING_ON_YOU.has(status) || status === 'Not Reviewed';
  const draft = drafts && beforeApplying ? [DRAFT] : [];
  if (!automation && beforeApplying) {
    return [{ ...MARK_APPLIED, variant: 'primary' }, ...draft];
  }
  if (WAITING_ON_YOU.has(status)) {
    return [
      { label: 'Continue', kind: 'continue', variant: 'primary' },
      { label: 'Apply', kind: 'apply', variant: 'secondary' },
      MARK_APPLIED,
      ...draft,
    ];
  }
  const steps = NEXT_STEPS[status];
  if (steps) return steps.map((next) => ({ label: next, kind: 'status', status: next, variant: 'secondary' }));
  if (status === 'Not Reviewed') return [{ label: 'Apply', kind: 'apply', variant: 'primary' }, ...draft];
  return [];
}

function statusRank(status: string) {
  const index = STATUS_ORDER.indexOf(status);
  return index === -1 ? STATUS_ORDER.length : index;
}

export function groupJobsByStatus<T extends Pick<Job, 'status'>>(jobs: T[]) {
  const groups = new Map<string, T[]>();
  for (const job of jobs) {
    const rows = groups.get(job.status) ?? [];
    rows.push(job);
    groups.set(job.status, rows);
  }
  return [...groups.entries()]
    .sort(([a], [b]) => statusRank(a) - statusRank(b))
    .map(([status, rows]) => ({ status, jobs: rows }));
}

export const byScore = (a: Job, b: Job) => b.match_score - a.match_score;

export const byNewestThenScore = (a: Job, b: Job) =>
  String(b.date_added || '').localeCompare(String(a.date_added || '')) || byScore(a, b);

import type { Task } from '../types';

/** Live progress a background task reports, stored as JSON in `task.progress`. */
export interface TaskProgress {
  phase?: string;
  found?: number;
  message?: string;
  reopened?: boolean;
  boards?: Record<string, string>;
  counts?: Record<string, number>;
}

export function parseProgress(raw: unknown): TaskProgress | null {
  if (!raw || typeof raw !== 'string') return null;
  try {
    const parsed = JSON.parse(raw);
    return parsed && typeof parsed === 'object' ? parsed : null;
  } catch {
    return null;
  }
}

export const isFinished = (task: Pick<Task, 'status'>) => task.status === 'completed' || task.status === 'failed';

export const isRunningDiscovery = (task?: Task | null) => task?.task_type === 'discovery' && task.status === 'running';

/** When the entry happened, for sorting and date filters. */
export function taskTime(task: Pick<Task, 'created_at' | 'updated_at'>) {
  return task.created_at || task.updated_at;
}

export const newestFirst = (a: Task, b: Task) => String(taskTime(b)).localeCompare(String(taskTime(a)));

export type LogTone = 'info' | 'success' | 'error' | 'ai';

export function taskTone(task: Task): LogTone {
  if (task.status === 'failed') return 'error';
  if (task.status === 'completed') return 'success';
  return task.task_type === 'discovery' ? 'info' : 'ai';
}

export function taskSummary(task: Task) {
  return `${task.task_type} · ${task.status}${task.result ? ` · ${task.result}` : ''}`;
}

import { cn } from '../utils/cn';
import { formatWhen } from '../utils/dates';
import { taskSummary, taskTime, taskTone } from '../utils/tasks';
import type { Task } from '../types';
import { AgentLogEntry } from './ui/AgentLogEntry';
import { Card, EmptyState, emptyMessage } from './ui/Surface';

interface TaskLogProps {
  /** Entries to show, already filtered and sorted. */
  tasks: Task[];
  /** How many entries exist before filtering, to tell "none yet" from "none on that date". */
  total: number;
  whenNone: string;
  className?: string;
  mono?: boolean;
}

export function TaskLog({ tasks, total, whenNone, className, mono = false }: TaskLogProps) {
  const empty = emptyMessage(total, tasks.length, whenNone);
  return (
    <Card className={cn('px-4 py-2', className)}>
      {empty ? (
        <EmptyState inline message={empty} />
      ) : (
        <div className={cn('divide-y divide-line', mono && 'font-mono')}>
          {tasks.map((task, i) => (
            <AgentLogEntry key={task.task_id || i} type={taskTone(task)} message={taskSummary(task)} timestamp={formatWhen(taskTime(task))} />
          ))}
        </div>
      )}
    </Card>
  );
}

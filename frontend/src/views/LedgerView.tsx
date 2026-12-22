import { useDateSelection } from '../hooks/useDateSelection';
import { newestFirst, taskTime } from '../utils/tasks';
import type { Task } from '../types';
import { DateFilter } from '../components/DateFilter';
import { TaskLog } from '../components/TaskLog';
import { SectionHeader } from '../components/ui/Surface';

export function LedgerView({ tasks }: { tasks: Task[] }) {
  const taskDates = useDateSelection(tasks, taskTime);
  const visible = [...taskDates.visible].sort(newestFirst);

  return (
    <div className="mx-auto max-w-3xl">
      <SectionHeader title="Ledger" description="Everything the agent has done, newest first." action={<DateFilter selection={taskDates} />} />
      <TaskLog tasks={visible} total={tasks.length} whenNone="No entries yet." className="overflow-hidden" mono />
    </div>
  );
}

import { useDateSelection } from '../hooks/useDateSelection';
import { byScore } from '../utils/jobs';
import { newestFirst, taskTime, type TaskProgress } from '../utils/tasks';
import type { Job, JobActions, Task } from '../types';
import { DateFilter } from '../components/DateFilter';
import { TaskLog } from '../components/TaskLog';
import { JobTable } from '../components/jobs/JobTable';
import { DiscoveryScan } from '../components/ui/DiscoveryScan';
import { LoadingState, SectionHeader } from '../components/ui/Surface';
import { cn } from '../utils/cn';

const PRIORITY_COUNT = 6;

interface DashboardViewProps {
  jobs: Job[];
  tasks: Task[];
  isLoading: boolean;
  actions: JobActions;
  /** Present while discovery runs; replaces the activity list. */
  scan?: { progress: TaskProgress | null; fallback?: string | null };
}

export function DashboardView({ jobs, tasks, isLoading, actions, scan }: DashboardViewProps) {
  const jobDates = useDateSelection(jobs, (job) => job.date_added);
  const taskDates = useDateSelection(tasks, taskTime);
  if (isLoading) return <LoadingState />;

  const visibleJobs = [...jobDates.visible].sort(byScore).slice(0, PRIORITY_COUNT);
  const visibleTasks = [...taskDates.visible].sort(newestFirst);

  return (
    <div className="mx-auto grid max-w-6xl items-start gap-6 min-[1180px]:grid-cols-[minmax(0,1.7fr)_minmax(240px,0.85fr)]">
      <section className="min-w-0">
        <SectionHeader title="Priority queue" description="Highest matches, waiting on you." action={<DateFilter selection={jobDates} />} />
        <JobTable jobs={visibleJobs} total={jobs.length} whenNone="No jobs yet. In Profile, upload your CV and add companies to watch, then scan for jobs." actions={actions} />
      </section>

      <section className="min-w-0">
        <SectionHeader title="Activity" action={<DateFilter selection={taskDates} />} />
        {scan ? (
          <DiscoveryScan progress={scan.progress} fallback={scan.fallback} />
        ) : (
          <TaskLog
            tasks={visibleTasks}
            total={tasks.length}
            whenNone="Nothing running yet."
            className={cn('overflow-y-auto', visibleTasks.length ? 'max-h-[70dvh]' : 'min-h-36')}
          />
        )}
      </section>
    </div>
  );
}

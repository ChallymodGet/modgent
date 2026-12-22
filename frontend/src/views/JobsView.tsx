import { useDateSelection } from '../hooks/useDateSelection';
import { byNewestThenScore } from '../utils/jobs';
import { formatDay } from '../utils/dates';
import type { Job, JobActions } from '../types';
import { DateFilter } from '../components/DateFilter';
import { JobTable } from '../components/jobs/JobTable';
import { LoadingState, SectionHeader } from '../components/ui/Surface';

export function JobsView({ jobs, isLoading, actions }: { jobs: Job[]; isLoading: boolean; actions: JobActions }) {
  const jobDates = useDateSelection(jobs, (job) => job.date_added);
  if (isLoading) return <LoadingState />;

  const visibleJobs = [...jobDates.visible].sort(byNewestThenScore);
  const dateNote = jobDates.selected !== 'all' ? ` · added ${formatDay(jobDates.selected)}` : '';

  return (
    <div className="mx-auto max-w-6xl">
      <SectionHeader
        title="Every discovered role"
        description={`${visibleJobs.length} on file${dateNote}`}
        action={<DateFilter selection={jobDates} />}
      />
      <JobTable jobs={visibleJobs} total={jobs.length} whenNone="No jobs found." actions={actions} />
    </div>
  );
}

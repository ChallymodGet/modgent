import { useState, useEffect, useRef, type ReactNode } from 'react';
import { Search } from 'lucide-react';
import { useJobs, useAutomation, useApplicationReview, useDrafts } from '../hooks/useAgent';
import { useTheme } from '../hooks/useTheme';
import { useIsAdmin } from '../hooks/useAdmin';
import { apiRequest, errorMessage } from '../utils/api';
import { isFinished, isRunningDiscovery, parseProgress } from '../utils/tasks';
import type { AppConfig, JobActions } from '../types';
import { Button } from '../components/ui/Button';
import { DiffReviewModal } from '../components/ui/DiffReviewModal';
import { DraftDialog } from '../components/DraftDialog';
import { SCAN_FALLBACK } from '../components/ui/DiscoveryScan';
import { SweepBar } from '../components/ui/Surface';
import { ThemeSwitch, ThemeToggle } from '../components/ThemeControls';
import { BottomNav, Sidebar, TABS, type TabId } from '../components/layout/Navigation';
import { DashboardView } from '../views/DashboardView';
import { JobsView } from '../views/JobsView';
import { ProfileView } from '../views/ProfileView';
import { LedgerView } from '../views/LedgerView';
import { AdminView } from '../views/AdminView';

/** `account` is the signed-in user's menu in hosted mode; local mode has none. */
export default function MainLayout({ config, account }: { config: AppConfig; account?: ReactNode }) {
  const [activeTab, setActiveTab] = useState<TabId>('dashboard');
  const [notice, setNotice] = useState<string | null>(null);
  const { theme, setTheme } = useTheme();
  const isAdmin = useIsAdmin();
  const { jobs, isLoading: jobsLoading, refresh } = useJobs();
  const { tasks, activeTaskId, apiScanning, runApiScan, triggerDiscovery, triggerApply, triggerContinue } = useAutomation();
  const review = useApplicationReview();
  const drafts = useDrafts();
  const draftJob = drafts.jobId ? jobs.find((job) => job.job_id === drafts.jobId) : undefined;

  /** Runs an action; any error becomes the notice bar. */
  const withNotice =
    <A extends unknown[]>(fn: (...args: A) => Promise<unknown>) =>
    async (...args: A) => {
      setNotice(null);
      try {
        await fn(...args);
      } catch (err) {
        setNotice(errorMessage(err));
      }
    };

  const handleDiscovery = withNotice(triggerDiscovery);
  // Hosted: read the watched company boards and job feeds, then say what was found.
  const handleApiScan = withNotice(async () => {
    const task = await runApiScan();
    if (task.result) setNotice(task.result);
  });
  const jobActions: JobActions = {
    // Hosted mode can't drive a browser; the user applies on the site and marks it.
    ...(config.automation && { apply: withNotice(triggerApply), continue: withNotice(triggerContinue) }),
    setStatus: withNotice(async (jobId: string, status: string) => {
      await apiRequest('PATCH', `/jobs/${jobId}`, { params: { status } });
      await refresh();
    }),
    // Offered only when the server says drafting is on (hosted: a budget is set).
    ...(drafts.status?.enabled && { draft: drafts.open }),
  };
  const handleReviewSubmit = withNotice(async (finalAnswers: Record<string, string>) => {
    const saved = await review.submitReview(finalAnswers);
    if (saved?.jobId) await triggerContinue(saved.jobId);
    refresh();
  });

  // React once to each task this page started: refresh jobs after discovery,
  // and when an apply run pauses for the user, open the review window so they
  // can confirm the drafted answers before they're typed into the live form.
  const handledTasks = useRef<Set<string>>(new Set());
  useEffect(() => {
    for (const task of Object.values(tasks)) {
      if (task.fromHistory || !isFinished(task) || handledTasks.current.has(task.task_id)) continue;
      handledTasks.current.add(task.task_id);

      if (task.task_type === 'discovery') {
        if (task.status === 'completed') refresh();
      } else if (task.task_type === 'apply') {
        if (task.status === 'completed' && parseProgress(task.progress)?.phase === 'needs_you' && task.job_id) {
          review.openReviewForJob(task.job_id).catch((err) => setNotice(errorMessage(err)));
        } else if (task.result) {
          setNotice(task.result);
        }
        refresh();
      }
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tasks]);

  const activeTask = activeTaskId ? tasks[activeTaskId] : undefined;
  const scanning = isRunningDiscovery(activeTask);
  const scanProgress = parseProgress(activeTask?.progress);
  const taskList = Object.values(tasks);

  return (
    <div className="flex h-dvh w-full overflow-hidden bg-canvas text-ink">
      <Sidebar active={activeTab} onChange={setActiveTab} working={!!activeTaskId} admin={isAdmin} />

      <main className="relative flex min-w-0 flex-1 flex-col overflow-hidden">
        {/* box-content: h-14 is the bar itself; the notch inset is added on top. */}
        <header className="box-content flex h-14 items-center justify-between gap-3 border-b border-line bg-canvas px-4 pt-[env(safe-area-inset-top)] md:px-6">
          <div className="flex min-w-0 items-center gap-2.5">
            <img src="/Logos/Icon%20mark.svg" alt="" className="h-6 w-6 shrink-0 md:hidden" />
            <h2 className="truncate text-sm font-medium tracking-tight text-ink">{TABS.find((tab) => tab.id === activeTab)?.title}</h2>
          </div>

          <div className="flex shrink-0 items-center gap-2 md:gap-3">
            <ThemeSwitch theme={theme} onChange={setTheme} className="hidden sm:grid" />
            <ThemeToggle theme={theme} onChange={setTheme} className="sm:hidden" />
            {config.automation && (
              <Button variant="primary" size="sm" onClick={handleDiscovery} isLoading={!!activeTaskId} className="max-md:h-9">
                <Search size={14} strokeWidth={1.75} />
                {activeTaskId ? (
                  'Scanning'
                ) : (
                  <>
                    <span className="sm:hidden">Scan</span>
                    <span className="hidden sm:inline">Start discovery</span>
                  </>
                )}
              </Button>
            )}
            {!config.automation && (
              <Button variant="primary" size="sm" onClick={handleApiScan} isLoading={apiScanning} className="max-md:h-9">
                <Search size={14} strokeWidth={1.75} />
                {apiScanning ? 'Scanning' : <><span className="sm:hidden">Scan</span><span className="hidden sm:inline">Scan for jobs</span></>}
              </Button>
            )}
            {account}
          </div>
        </header>

        {scanning && activeTab !== 'dashboard' && (
          <div className="flex items-center gap-3 border-b border-line bg-surface px-4 py-2 md:px-6">
            <SweepBar className="h-1.5 w-16 rounded-full" barClassName="w-1/2" />
            <span className="text-xs text-ink-soft">{scanProgress?.message || activeTask?.result || SCAN_FALLBACK}</span>
          </div>
        )}

        {notice && (
          <div className="flex items-start justify-between gap-4 border-b border-line bg-surface px-4 py-2 text-sm text-ink md:px-6">
            <span className="min-w-0">{notice}</span>
            <button type="button" className="shrink-0 py-0.5 text-xs text-ink-faint hover:text-ink" onClick={() => setNotice(null)}>
              Dismiss
            </button>
          </div>
        )}

        <div className="flex-1 overflow-y-auto overscroll-contain px-4 py-4 md:px-6 md:py-6">
          {activeTab === 'dashboard' && (
            <DashboardView
              jobs={jobs}
              tasks={taskList}
              isLoading={jobsLoading}
              actions={jobActions}
              scan={scanning ? { progress: scanProgress, fallback: activeTask?.result } : undefined}
            />
          )}
          {activeTab === 'jobs' && <JobsView jobs={jobs} isLoading={jobsLoading} actions={jobActions} />}
          {activeTab === 'profile' && <ProfileView hosted={config.mode === 'hosted'} emailDigest={!!config.email_digest} />}
          {activeTab === 'logs' && <LedgerView tasks={taskList} />}
          {activeTab === 'admin' && isAdmin && <AdminView />}
        </div>

        <BottomNav active={activeTab} onChange={setActiveTab} working={!!activeTaskId} admin={isAdmin} />
      </main>

      {draftJob && drafts.status && <DraftDialog job={draftJob} status={drafts.status} onStatus={drafts.setStatus} onClose={drafts.close} />}
      <DiffReviewModal isOpen={review.isOpen} onClose={review.closeReview} onSubmit={handleReviewSubmit} items={review.items} />
    </div>
  );
}

import { useState, useEffect, useRef, useCallback } from 'react';
import { apiRequest, apiUpload, errorMessage } from '../utils/api';
import { isFinished } from '../utils/tasks';
import { finalAnswersPayload, toReviewItems, type ApiAnswer } from '../utils/review';
import type { DraftStatus, Job, JobSources, Profile, ReviewItem, Task, WatchedCompany } from '../types';

/** GETs one endpoint on mount; `refresh` re-fetches it. */
function useResource<T>(endpoint: string, initial: T) {
  const [data, setData] = useState<T>(initial);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    setIsLoading(true);
    try {
      setData(await apiRequest<T>('GET', endpoint));
      setError(null);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setIsLoading(false);
    }
  }, [endpoint]);

  useEffect(() => {
    refresh();
  }, [refresh]);

  return { data, setData, isLoading, error, refresh };
}

export function useJobs() {
  const { data: jobs, isLoading, error, refresh } = useResource<Job[]>('/jobs', []);
  return { jobs, isLoading, error, refresh };
}

export function useProfile() {
  const { data: profile, setData: setProfile, isLoading, error, refresh } = useResource<Profile | null>('/profile', null);

  const updateProfile = async (update: Partial<Profile>) => {
    const data = await apiRequest<Profile>('PUT', '/profile', { body: update });
    setProfile(data);
    return data;
  };

  const uploadCv = async (file: File) => {
    const data = await apiUpload<Profile>('/profile/cv', file);
    setProfile(data);
    return data;
  };

  return { profile, isLoading, error, refresh, updateProfile, uploadCv };
}

/** The company boards the user follows, and what a scan reads. */
export function useCompanies() {
  const { data: companies, setData: setCompanies, isLoading, error } = useResource<WatchedCompany[]>('/companies', []);
  const { data: sources } = useResource<JobSources | null>('/discovery/sources', null);

  const addCompany = async (url: string) => {
    const added = await apiRequest<WatchedCompany>('POST', '/companies', { body: { url } });
    setCompanies((current) => [...current, added].sort((a, b) => a.name.localeCompare(b.name)));
    return added;
  };

  const removeCompany = async (id: number) => {
    await apiRequest('DELETE', `/companies/${id}`);
    setCompanies((current) => current.filter((company) => company.id !== id));
  };

  return { companies, sources, isLoading, error, addCompany, removeCompany };
}

/**
 * Whether AI drafting is available, and which job's draft window is open.
 * Drafting is off (no action shown) until the status says it's enabled.
 */
export function useDrafts() {
  const { data: status, setData: setStatus } = useResource<DraftStatus | null>('/drafts/status', null);
  const [jobId, setJobId] = useState<string | null>(null);
  return { status, setStatus, jobId, open: setJobId, close: () => setJobId(null) };
}

const POLL_MS = 1500;

export function useAutomation() {
  const [tasks, setTasks] = useState<Record<string, Task>>({});
  const [activeTaskId, setActiveTaskId] = useState<string | null>(null);

  const pollTask = (taskId: string) => {
    const interval = setInterval(async () => {
      try {
        const task = await apiRequest<Task>('GET', `/automation/tasks/${taskId}`);
        setTasks((prev) => ({ ...prev, [taskId]: task }));
        if (isFinished(task)) {
          clearInterval(interval);
          setActiveTaskId((current) => (current === taskId ? null : current));
        }
      } catch {
        clearInterval(interval);
      }
    }, POLL_MS);
  };

  // Past runs live in the database. Load them so the Ledger survives a
  // refresh. `fromHistory` stops the page re-acting to old results (opening
  // review windows, notices); runs still in progress are polled again.
  useEffect(() => {
    apiRequest<Task[]>('GET', '/automation/tasks')
      .then((history) => {
        setTasks((prev) => {
          const merged: Record<string, Task> = {};
          for (const task of history) merged[task.task_id] = { ...task, fromHistory: true };
          return { ...merged, ...prev };
        });
        for (const task of history) {
          if (isFinished(task)) continue;
          if (task.task_type === 'discovery') setActiveTaskId(task.task_id);
          pollTask(task.task_id);
        }
      })
      .catch(() => {});
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  /** POSTs to an automation endpoint and follows the task it starts. */
  const startTask = async (endpoint: string, { track = false } = {}) => {
    const { task_id } = await apiRequest<{ task_id: string }>('POST', endpoint);
    if (track) setActiveTaskId(task_id);
    pollTask(task_id);
    return task_id;
  };

  // Job-board API scans finish within the request, so there's nothing to poll.
  const [apiScanning, setApiScanning] = useState(false);
  const runApiScan = async () => {
    setApiScanning(true);
    try {
      const task = await apiRequest<Task>('POST', '/discovery/scan');
      setTasks((prev) => ({ ...prev, [task.task_id]: task }));
      return task;
    } finally {
      setApiScanning(false);
    }
  };

  return {
    tasks,
    activeTaskId,
    apiScanning,
    runApiScan,
    triggerDiscovery: () => startTask('/automation/discovery', { track: true }),
    // The candidate summary is derived server-side from the uploaded CV.
    triggerApply: (jobId: string) => startTask(`/automation/apply/${jobId}`),
    triggerContinue: (jobId: string) => startTask(`/automation/apply/${jobId}/continue`),
  };
}

/**
 * Drives the "review AI-drafted answers before they're typed into the real
 * application form" flow: fetches the drafted answers for a job, shows them
 * in the review modal, then sends the human-finalized versions back to the
 * API — which types them into the still-open browser session.
 */
export function useApplicationReview() {
  const [reviewJobId, setReviewJobId] = useState<string | null>(null);
  const [items, setItems] = useState<ReviewItem[]>([]);
  const itemsRef = useRef(items);
  itemsRef.current = items;

  const openReviewForJob = async (jobId: string) => {
    const answers = await apiRequest<ApiAnswer[]>('GET', `/automation/apply/${jobId}/questions`);
    setItems(toReviewItems(answers));
    setReviewJobId(jobId);
  };

  const closeReview = () => {
    setReviewJobId(null);
    setItems([]);
  };

  // DiffReviewModal only reports fields the user edited; the rest keep the draft.
  const submitReview = async (edited: Record<string, string>) => {
    if (!reviewJobId) return null;
    const jobId = reviewJobId;
    const result = await apiRequest('POST', `/automation/apply/${jobId}/answers`, {
      body: finalAnswersPayload(itemsRef.current, edited),
    });
    closeReview();
    return { jobId, result };
  };

  return { isOpen: reviewJobId !== null, items, openReviewForJob, closeReview, submitReview };
}

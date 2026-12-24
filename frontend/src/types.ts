// Shapes returned by the FastAPI backend (src/api/models.py).

export const JOB_STATUSES = [
  'Not Reviewed',
  'Needs you',
  'Pending Review',
  'Ready to Submit',
  'Applied',
  'Interviewing',
  'Offer',
  'Ghosted',
] as const;

export type JobStatus = (typeof JOB_STATUSES)[number];

export interface Job {
  job_id: string;
  title: string;
  company: string;
  location: string;
  url: string;
  description?: string;
  match_score: number;
  source?: string;
  status: JobStatus | string;
  date_added?: string;
}

export type TaskStatus = 'pending' | 'running' | 'completed' | 'failed';

export interface Task {
  task_id: string;
  task_type: 'discovery' | 'apply' | string;
  status: TaskStatus | string;
  job_id?: string | null;
  created_at?: string;
  updated_at?: string;
  result?: string | null;
  progress?: string | null;
  /** Loaded from history on page load, so the UI must not react to it again. */
  fromHistory?: boolean;
}

export interface Profile {
  name: string;
  email: string;
  phone: string;
  linkedin_url: string;
  portfolio_url: string;
  location: string;
  country: string;
  job_search_location: string;
  scan_locations: string;
  target_roles: string;
  min_match_score: number | string;
  email_digest: boolean;
  recurring_answers: Record<string, string>;
  cv_filename: string;
  cv_uploaded_at?: string | null;
  has_cv: boolean;
}

export interface LearnedAnswer {
  id: number;
  question: string;
  answer: string;
}

export interface ReviewItem {
  id: string;
  question: string;
  draft: string;
  final: string;
  remembered?: boolean;
  choices?: string[];
  kind?: string;
}

/** What a job row can ask the page to do. Apply and continue exist only where automation runs. */
export interface JobActions {
  apply?: (jobId: string) => void;
  continue?: (jobId: string) => void;
  setStatus: (jobId: string, status: string) => void;
  /** Opens the AI draft window. Absent when drafting is off. */
  draft?: (jobId: string) => void;
}

/** GET /drafts/status. Local drafts use Ollama and have no daily limit. */
export interface DraftStatus {
  enabled: boolean;
  provider: 'ollama' | 'gateway';
  reason: string | null;
  used_today: number;
  daily_limit: number | null;
}

/** POST /drafts/cover-letter and /drafts/answer. */
export interface DraftReply {
  text: string;
  status: DraftStatus;
}

/** GET /config: known before sign-in. */
export interface AppConfig {
  mode: 'local' | 'hosted';
  /** Whether this server can drive a browser (local only). */
  automation: boolean;
  auth: { publishable_key: string } | null;
  /** Whether this site can email new matches after the daily scan. */
  email_digest?: boolean;
}

/** A company careers board the user follows (POST /companies). */
export interface WatchedCompany {
  id: number;
  provider: string;
  provider_label: string;
  slug: string;
  name: string;
  added_at: string;
  /** Set only on the answer to adding it: jobs open on the board right now. */
  open_jobs?: number | null;
}

export interface SourceInfo {
  key: string;
  label: string;
  example?: string;
}

/** GET /discovery/sources: what a scan can read. */
export interface JobSources {
  boards: SourceInfo[];
  feeds: SourceInfo[];
}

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

// --- Admin panel (GET /admin/*, admins only) ---

export interface AdminTotals {
  accounts: number;
  accounts_source: 'clerk' | 'profiles';
  new_accounts: number;
  profiles: number;
  ready: number;
  active_7d: number;
  active_30d: number;
  extension_connected: number;
  extension_active_7d: number;
  fills: number;
  scans: number;
  scans_failed: number;
  jobs_found: number;
  jobs_applied: number;
  digest_optins: number;
  emails_sent: number;
  emails_failed: number;
  learned_answers: number;
  watched_companies: number;
  ai_drafts: number;
  ai_spend_month_usd: number;
  ai_budget_usd: number;
}

export interface AdminDay {
  date: string;
  signups: number;
  active: number;
  scans: number;
  scans_failed: number;
  fills: number;
  jobs: number;
}

export interface AdminCount {
  label: string;
  count: number;
}

export interface AdminSite {
  site: string;
  fills: number;
  users: number;
  complete_pct: number;
}

export interface AdminSource {
  name: string;
  runs: number;
  ok: number;
  jobs: number;
  success_pct: number;
  last_ok: string | null;
  last_error: string;
  last_error_at: string | null;
}

export interface AdminStats {
  days: number;
  generated_at: string;
  problem: string;
  totals: AdminTotals;
  daily: AdminDay[];
  funnel: AdminCount[];
  job_statuses: AdminCount[];
  sites: AdminSite[];
  sources: AdminSource[];
}

export interface AdminUser {
  user_id: string;
  email: string;
  name: string;
  signed_up: string | null;
  last_active: string | null;
  has_profile: boolean;
  has_cv: boolean;
  has_roles: boolean;
  jobs: number;
  applied: number;
  scans: number;
  last_scan: string | null;
  extension: boolean;
  extension_last_used: string | null;
  fills: number;
  email_digest: boolean;
}

export type HealthState = 'ok' | 'warn' | 'fail' | 'off';

export interface AdminHealth {
  checked_at: string;
  mode: string;
  version: string;
  region: string;
  checks: Array<{ name: string; state: HealthState; detail: string }>;
}

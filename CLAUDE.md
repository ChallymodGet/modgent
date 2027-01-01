# CLAUDE.md

Guidance for Claude Code (and similar assistants) working in **ModGent / AI Job Agent**.

## Product constraint (read first)

This is the user’s **personal** job tool. **Never implement auto-submit.** The automation fills, drafts, and pauses; the user clicks Submit and marks Applied. Do not add captcha-solving beyond `human_check.py` checkbox clicks.

## Modes

`APP_MODE=local` (default): single user, no sign-in, SQLite, Edge automation. `APP_MODE=hosted`: Clerk-signed users, Postgres, private Blob CVs, no automation routes (Playwright is never imported). Every owned row has a `user_id`; local rows use `LOCAL_USER = "local"`. Always scope queries by user (see `src/api/core.py`). Hosting steps: [docs/hosting.md](docs/hosting.md).

## Common commands

### Development

- **Run API (primary entrypoint):**  
  `python -m uvicorn src.api.main:app --host 127.0.0.1 --port 8000`
- **Run frontend:**  
  `cd frontend && npm run dev` → [http://localhost:5173](http://localhost:5173)
- **Ollama (local LLM):**  
  `ollama serve` — model name in code: `llama3.2` (`src/Agent/ai_generator.py`)
- **Playwright browsers (once):**  
  `python -m playwright install msedge`
- **Tests (backend):**  
  `python -m pytest` — helpers (scoring, dedupe, form-field matching), API routes, and `tests/browser/` (headless Chromium filling local fixture pages; asserts Submit is never clicked; needs `python -m playwright install chromium`). No network needed; only the AI draft is stubbed. Lint: `python -m ruff check .`. Dev deps: `pip install -r requirements-dev.txt`. Requirements: `requirements.txt` = hosted API (no Playwright), `requirements-local.txt` adds Playwright, `requirements-dev.txt` adds test tools.
- **Tests (frontend):**  
  `cd frontend && npm run typecheck && npm test` — Vitest + Testing Library, tests sit beside the code as `*.test.ts(x)`. On Windows, run from a shell whose path starts with `C:` (a lower-case `c:` makes Vitest load twice and every suite fails).
- **CI:** `.github/workflows/ci.yml` runs both on every push to `main` and every pull request.

Restart uvicorn after Python file changes (project is often run without `--reload`).

### Obsolete commands (do not use)

- `python src/Agent/main.py` — **file does not exist**; pipeline is triggered via FastAPI (`POST /automation/discovery`).

## Architecture

### High-level flow (current)

1. **Profile** — Single SQLite row (`Profile` in `src/api/models.py`): CV path, contact, target roles, min match score, recurring answers. Edited via UI + `/profile` API.
2. **Discovery** — `src/Agent/scraper.py` (`search_all_boards`, local Edge only) plus `src/Agent/job_sources.py` (both modes: watched company boards on 11 applicant-tracking systems, 6 public job feeds and 3 feeds that run once their API key is set, plain HTTPS) → location filter (`places.location_fits`, the profile's `scan_locations`) → `pipeline.group_by_posting` → `job_scorer.score_job` → filter → `save_job`. Hosted users scan with `POST /discovery/scan`; Vercel runs `src/api/scheduled.py` daily. To add a source, add a `Board` or `Feed` to `job_sources.py` and a canned-answer test in `tests/test_job_sources.py`.
3. **Apply** — `application_runner.apply_to_job` (headed Edge, persistent `browser_profile/app_session`) → `form_filler.advance_application`.
4. **Review** — Blockers stored in `answers` table; frontend `DiffReviewModal`; `POST /automation/apply/{id}/answers` then **Continue**.
5. **Learn** — User-typed answers → `learned_answers` (except cover letter).

### Project structure

```
src/api/
  main.py       # App assembly: core router always, automation router in local mode only
  core.py       # Jobs, profile, CV, ledger, questions, learned answers (user-scoped)
  automation.py # Discovery/apply/continue/answers + background tasks (local only)
  discovery.py  # Watched companies + job-board API scans (both modes, user-scoped)
  scheduled.py  # Daily scan for every ready user (Vercel Schedules)
  digest.py     # Daily email of new matches after the scheduled scan (Resend, opt-in per user)
  extension.py  # Browser-extension keys (mgx_, hashed) + fill-data/cv/learned-answers
  drafts.py     # On-demand AI drafts: Ollama locally; AI Gateway hosted, capped (monthly $ + per-user daily)
  account.py    # Export / delete all of a user's data
  admin.py      # Admin panel API (/admin/*): site-wide stats, accounts (Clerk), system health; ADMIN_USER_IDS only
  events.py     # Usage/health counters for the admin panel (visits, fills, source results); never what users typed
  limits.py     # Per-user rate limits (hosted only), DB-backed: limits.check(session, user, limits.SCAN)
  auth.py       # current_user: "local", or a verified JWT's sub in hosted mode
  storage.py    # CV storage: local folder or private Vercel Blob
  models.py     # SQLModel tables (user_id on each), add-only migrate(), save_job
  config.py     # Paths, seeds, mode, DB URL, auth settings, .env

src/Agent/
  scraper.py              # Job board discovery in Edge (local)
  job_sources.py          # Job-board APIs: company boards + public feeds (no browser)
  browser.py              # open_browser: the one persistent-Edge launcher
  application_runner.py   # Open apply URL, advance steps, never Submit
  form_filler.py          # DOM/iframe fill, blockers, cover letter, dropdowns
  session_registry.py     # Live Playwright session per job_id
  parse_cv.py / read_cv.py
  job_scorer.py / pipeline.py
  ai_generator.py         # Ollama client
  human_check.py          # Cloudflare checkbox helper

frontend/src/
  pages/MainLayout.tsx    # Shell: wires hooks to views, notice bar, task reactions
  views/                  # One per tab: Dashboard, Jobs, Profile, Ledger, Admin (admins only)
  components/ui/          # Primitives: Button/IconButton, Input/Select, Surface (Card, SectionHeader, EmptyState…), ActionMenu, DiffReviewModal
  components/jobs/        # JobTable, JobCard
  components/layout/      # Sidebar, BottomNav, TABS config
  components/admin/       # StatTile, Panel, DailyBars, HBars (hand-built charts, no chart library)
  hooks/                  # useAgent (jobs, profile, automation, review), useDateSelection, useTheme
  utils/                  # api, jobs (status actions/grouping), tasks, review, dates
  types.ts                # API shapes shared by every component

extension/              # MV3 Chrome/Edge extension: fills applications in the user's browser, never submits.
                        # filler.js ports form_filler's rules; field-cases.json keeps both in step (tests/test_field_parity.py)

jobs.db                 # Local SQLite (gitignored)
browser_profile/        # Edge user data (gitignored)
data/cv/                # Uploaded CVs (gitignored)
```

`scripts/lessons/` (tutorials) and `scripts/experiments/` (manual Playwright probes) are not part of the shipped app.

## Design tokens (UI)

- Accent `#7C3AED`, hover `#6D28D9`, soft `#A78BFA`
- Inter + JetBrains Mono; theme key `jobagent-theme` in localStorage
- See `frontend/src/styles/globals.css`

## Handoff doc

For deeper context (state machine, API table, regression notes), read **[AGENTS.md](./AGENTS.md)**.

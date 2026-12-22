# ModGent

An AI job agent that finds roles, grades how well each one fits you, pre-fills your saved application details, and stops so you can review and submit. You never apply to roles you're not qualified for by accident.

## The problem
Applying widely wastes time, and most of it goes to roles that were never a fit. ModGent scores every listing against your profile first, so your effort goes only to roles worth applying for.

## How it works
1. **Profile:** parses your PDF CV and ranks your skills.
2. **Discover:** searches LinkedIn, Indeed and Wellfound at the same time with Playwright, for each of your target roles.
3. **Grade:** gives each job a 0–100 match score based on keywords: whether your target role is in the title and description, how many of your CV skills the listing mentions, and extra weight when it mentions your strongest skills.
4. **Tailor and pre-fill:** an LLM (Llama 3.2) tailors your application, and your saved fields are filled in.
5. **Review:** a diff review screen shows what the agent changed, and you approve it. The agent waits for you to submit.

## Design
I designed the product and the UI myself, then built it with AI coding tools (Claude Code and Cursor).
- **Design system:** tokens for colour, typography and a strict 8px spacing unit, in an "engineering-led monochrome" style inspired by Linear and Vercel.
- **Component library (React):** primitives in `components/ui` (Button, IconButton, Input, Select, Card, SectionHeader, EmptyState, StatusBadge, ActionMenu), composites (JobTable/JobCard, TaskLog, DateFilter, DiffReviewModal), and one view per tab in `views/`.
- **Information architecture:** four job-centred views:
  - **Command Center:** priority actions.
  - **The Hunt:** the master job board with filters.
  - **The Lab:** your profile and candidate intelligence.
  - **The Ledger:** a transparent audit trail of everything the agent did.

## Stack
- **Backend:** Python, Playwright, SQLModel, SQLite
- **Frontend:** TypeScript, React
- **AI:** Llama 3.2 for application tailoring

## Status
Backend engine and UI are built. [One line on where wiring or API integration stands today.]

## Run it locally
1. `pip install -r requirements-dev.txt` (everything for running locally, plus pytest and ruff; `requirements-local.txt` without the test tools)
2. backend: `python -m uvicorn src.api.main:app --host 127.0.0.1 --port 8000`
3. `cd frontend`, then `npm install`, then `npm run dev`, and open [http://localhost:5173](http://localhost:5173)

Use `python -m` for `uvicorn`, `pytest`, and `playwright`: on managed Windows machines the `.exe` launchers in `.venv\Scripts` can be blocked with “Access is denied”.

The frontend calls the API on its own address, so you can also skip the dev server: run `npm run build` in `frontend/`, start uvicorn, and open [http://localhost:8000](http://localhost:8000). Rebuild after frontend changes, or port 8000 keeps serving the old build.

### Use it on your phone
> **Home Wi-Fi only.** The app has no login, so anyone on the same network can open it and see your CV, answers and jobs. Don't do this on office, café or other shared networks.

1. Keep the backend on `--host 127.0.0.1` as above.
2. In `frontend/`, run `npm run dev -- --host`. Allow it through Windows Firewall for **private** networks if asked.
3. Open the **Network** address it prints (e.g. `http://192.168.1.20:5173`) on your phone. API calls go through the dev server to the backend on your PC.

Applying still opens Edge on the PC; the phone is for scanning, reviewing jobs, answering questions and updating statuses.

### Setup details
- **Prerequisites:** Python 3.11+, Node.js 20+, Microsoft Edge (`python -m playwright install msedge`), and [Ollama](https://ollama.com) running `llama3.2` (`ollama serve`) for cover letters and open-ended answers.
- **First run:** open **The Lab**, upload your PDF CV, and set target roles, search location, minimum match score and recurring answers.
- **Browser profiles:** discovery uses `browser_profile/search_session` and applying uses `browser_profile/app_session`. Close stray Edge windows if you see “browser session already in use”.
- **Personal data stays local and gitignored:** `jobs.db`, `data/`, `browser_profile/`, `.env`.
- **Tests:** `python -m pytest` and `python -m ruff check .` for the API; `npm run typecheck`, `npm test` and `npm run build` in `frontend/`. CI runs all of these on every push and pull request (`.github/workflows/ci.yml`).
- **Contributing or using an AI assistant:** read [AGENTS.md](./AGENTS.md) for the product rules, apply state machine, API surface and safe-change checklist.

## What worked and what didn't
- **Worked:** Scoring each role against the CV and only keeping the ones above the match threshold, and the review screen, which shows the drafted answers and cover letter so you approve them and click Submit yourself.
- **Didn't:** Indeed and Greenhouse often blocked or hid the form (Cloudflare, the cookie banner, the application sitting in an iframe), and the cover letter fell back to a raw CV paste whenever the local model was not running.

## Screenshots
[Add two or three screenshots of Command Center, The Hunt and the diff review screen]

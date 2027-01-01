# Hosting ModGent on Vercel

ModGent runs in two modes, chosen by `APP_MODE`:

| | `local` (default) | `hosted` |
|---|---|---|
| Users | Just you, no sign-in | Anyone with an account |
| Database | `jobs.db` (SQLite) | Postgres (`DATABASE_URL`) |
| CVs | `data/cv/` | Private Vercel Blob |
| Discovery | Edge on your machine, plus job-board APIs | Job-board APIs, daily and on demand |
| Apply | Edge on your machine | The browser extension, in the user's own browser |

Your local install keeps working exactly as before. Its rows belong to the user `local`.

## One-time setup (Vercel dashboard)

This uses the website, not the CLI.

1. **Create the project.** Go to vercel.com → *Add New → Project*, then import this GitHub repository. `vercel.json` already defines two services: the Vite frontend and the FastAPI API.
2. **Add a database.** Go to Project → *Storage* → create a **Neon** Postgres database and connect it. This sets `DATABASE_URL`.
3. **Add CV storage.** Go to Project → *Storage* → create a **Blob** store with **Private** access and connect it. This sets the Blob credentials.
4. **Add sign-in.** Go to Project → *Integrations* → install **Clerk** and connect it. This sets `CLERK_SECRET_KEY` and `NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY`.
5. **Set these environment variables** (*Settings → Environment Variables*, Production):

   | Name | Value |
   |---|---|
   | `APP_MODE` | `hosted` |
   | `CV_STORAGE` | `blob` |
   | `AUTH_ISSUER` | Clerk dashboard → *API keys* → **Frontend API URL**, e.g. `https://xxx.clerk.accounts.dev` |
   | `AUTH_JWKS_URL` | the same URL followed by `/.well-known/jwks.json` |
   | `AUTH_AUTHORIZED_PARTIES` | your site's origin as a JSON list, e.g. `["https://modgent.vercel.app"]` |

6. **Deploy.** Pushing to the repository's main branch deploys. If any required variable is missing, the API refuses to start and its log names what's missing.

Set the first four for Preview too. Leave `AUTH_AUTHORIZED_PARTIES` unset for Preview, because each preview has its own URL. Previews still accept only tokens from your own Clerk instance.

The same setup from the CLI, after `vercel link`: `vercel integration add neon --billing-plan free_v3 --meta auth=false`, `vercel blob create-store <name> --access private --yes`, `vercel integration add clerk --billing-plan hobby_2025_08`, then `vercel env add <NAME> production --value <value>`. Each integration asks you once to accept its terms in the browser.

The frontend reads the Clerk publishable key from `/config`, so it needs no build-time variables. Signed-out visitors see Clerk's sign-in card, and every API call sends the session token.

## Finding jobs (hosted)

Hosted users can't use the Edge discovery, so jobs come from public job-board APIs (`src/Agent/job_sources.py`):

- **Companies to watch** (Profile tab): paste a careers-page link on Greenhouse, Lever, Ashby, Workable, SmartRecruiters, Recruitee, Pinpoint, Personio, Rippling, Breezy or Workday. The board is read once before it's saved, so a bad link is refused. Up to 50 per user.
- **Job feeds**: every scan also searches Remotive, RemoteOK, Himalayas, Jobicy, Arbeitnow and Working Nomads for the user's target roles. Feed answers are cached for 6 hours in the `source_cache` table and shared by all users, so each feed is called a few times a day at most.
- **Feeds that need a key** run only once their keys are set as environment variables. Each has a free tier; sign up, then `vercel env add <NAME> production --value <key>` and redeploy. Locally, put them in `.env`.

  | Feed | Variables | Sign up | Covers |
  |---|---|---|---|
  | Adzuna | `ADZUNA_APP_ID`, `ADZUNA_APP_KEY` | https://developer.adzuna.com | 19 countries, searched one at a time: the countries in the user's locations, else their own country |
  | Jooble | `JOOBLE_API_KEY` | https://jooble.org/api/about | Worldwide, searched by each place the user lists |
  | Reed | `REED_API_KEY` | https://www.reed.co.uk/developers/jobseeker | UK only; skipped when the user's locations are all outside the UK |

  Keys never reach the cache table: these feeds cache under the search, not the URL.
- **Only jobs in** (Profile → Search): the places a user wants to work, e.g. `Canada, Remote`. A scan keeps jobs whose location names one of them under any common spelling (`src/Agent/places.py`: "UK" for "United Kingdom", "Toronto, ON" for Canada). `Remote` keeps remote jobs open to anyone; a remote job limited to a region is kept only if that region is listed. Jobs with no location are kept. Empty keeps everything.
- **Scan for jobs** (header button) runs a scan now. A scan scores every job against the user's CV and saves those at or above their minimum match score, like the local discovery.
- **Daily scan**: `vercel.json` declares the `scans` schedule, which runs `daily_scan` in `src/api/scheduled.py` at 06:00 UTC for every user with a CV and target roles. It's a private service, so it has no URL and needs no secret. Check its runs with `vercel schedules executions list scans.daily-scan`, or run it now with `vercel schedules invoke scans.daily-scan`.

Workday limits request rates, so it's searched by role and may stop early. One source failing never stops a scan; the task's result names the sources that couldn't be read.

## Applying (hosted): the browser extension

The server never opens a browser. Each user installs the extension in `extension/` (Profile → **Browser extension**). The frontend build zips it as `/modgent-extension.zip`. It loads unpacked until it's published to the Chrome Web Store.

- **Connect extension** creates a key (`POST /extension/token`) and hands it to the extension on the ModGent page. Only a SHA-256 hash is stored, in `extension_tokens`. Connecting again replaces the key, and **Disconnect** deletes it.
- The key opens only `/extension/fill-data`, `/extension/cv` and `/extension/learned-answers`. It isn't a session: every other route still needs Clerk sign-in.
- On an application page, **Fill this page** fills empty fields from the profile and outlines what it couldn't answer. It never clicks Submit. **Save my answers** stores what the user typed as learned answers. Protected questions are never stored.

Details: [extension/README.md](../extension/README.md).

## AI drafts (hosted): off until you set a budget

**Draft with AI** on a job drafts a cover letter, or an answer to a question typed in from the application, using only facts from the user's CV. The user edits it, copies it and pastes it into the form. Local mode drafts with Ollama for free. Hosted mode uses Vercel AI Gateway (`src/api/drafts.py`) and has two caps:

| Variable | Default | Meaning |
|---|---|---|
| `AI_MONTHLY_BUDGET_USD` | `0` | The most the whole site spends on drafts per calendar month (UTC). **`0` turns hosted drafting off**: the action isn't shown. |
| `AI_DAILY_DRAFTS_PER_USER` | `10` | Drafts per user per day (UTC), so one user can't use up everyone's budget. |
| `AI_MODEL` | `anthropic/claude-haiku-5.5` | Any ID from `https://ai-gateway.vercel.sh/v1/models`. |
| `AI_INPUT_USD_PER_MTOK`, `AI_OUTPUT_USD_PER_MTOK` | `0.10`, `0.50` | That model's prices per million tokens, from the same list. **Update them when you change the model.** |
| `AI_GATEWAY_API_KEY` | unset | Optional. Without it, the deployment authenticates with its own OIDC token. |

Every draft is recorded in `ai_usage` before the model is called, priced at the most it could cost. Drafts running at the same time therefore can't push spending past the cap, and a failed call isn't counted. At the default model, a cover letter costs well under a tenth of a cent.

**To turn drafting on:** `vercel env add AI_MONTHLY_BUDGET_USD production --value 5`, then redeploy. As a second, hard stop that doesn't depend on this code, set the same limit on the gateway itself: `vercel ai-gateway budgets set --help` shows the flags. Spend per user shows in AI Gateway Logs.

## Daily email of new matches

After the daily scan, each user who ticked **Email me new matches** (Profile → Search) gets the jobs that scan newly saved, best match first, at their profile email. Scans a user starts themselves don't send email, because they already see the results on the page. The scan's Ledger entry says whether the email went. The code is in `src/api/digest.py`.

It's off until `RESEND_API_KEY` is set:

1. Make a free account at [resend.com](https://resend.com) (100 emails a day) and create an API key with sending access only.
2. Run `vercel env add RESEND_API_KEY production`, then redeploy.
3. Without a domain, the default sender `ModGent <onboarding@resend.dev>` delivers **only to the email your Resend account uses**, so put that address in your Profile. To email anyone else, verify a domain in Resend and set `DIGEST_FROM`, for example `ModGent <jobs@your-domain>`.

The email links back to the site at `SITE_URL`. Vercel fills in the production domain itself, so you rarely need to set it.

Its banner, step icons and footer mark are PNGs in `frontend/public/email/` (mail apps don't show SVG), loaded from `SITE_URL`. To change them, edit and run `python scripts/make_email_images.py`.

## Admin panel

An **Admin** tab shows site-wide numbers to the people listed in `ADMIN_USER_IDS`. Nobody else sees the tab, and `/admin/*` answers them with a 404. In local mode the single user always sees it.

1. Find your Clerk user ID: Clerk dashboard → Users → your account (it starts with `user_`).
2. Run `vercel env add ADMIN_USER_IDS production` and paste it. For more than one admin, separate the IDs with commas.
3. Check that `CLERK_SECRET_KEY` is set for Production. The Clerk integration adds it. The panel uses it to count sign-ups and to show each account's email. Without it, accounts are counted from profiles, which misses people who signed up and never opened the app.
4. Redeploy.

What it shows:
- Headline numbers: accounts, active people, extension use, scans, jobs applied, daily email and AI spend.
- Daily charts: sign-ups, active people, scans, extension fills and new jobs.
- A funnel from signing up to marking a job applied, and jobs by status.
- Each job source's success rate and last error.
- The sites the extension fills most.
- A system health checklist, and a table of every account.

It counts; it never shows anyone's CV, answers, or what the extension typed. The counts come from the `events` table (`src/api/events.py`):
- one visit per person per day, when the app loads the job list
- extension connections, fills (host name and field count only) and saved answers
- each source's result in each scan
- each daily email
- each daily run

Events older than 180 days are deleted by the daily run. *Delete my data* removes a user's events too.

## Launch safeguards

- **Your data** (Profile tab): *Download my data* (`GET /account/export`) returns everything stored for the user as JSON. *Delete my data* (`DELETE /account`, the user must type DELETE) removes every row they own and their CV file. AI spending rows stay, without their id, so the monthly budget stays accurate. The sign-in account itself remains with Clerk. A local install has no delete: its data is `jobs.db` and `data/cv/`.
- **Rate limits** (`src/api/limits.py`, hosted only, per user, stored in `rate_events`):

  | Action | Limit |
  |---|---|
  | Scans | 6 per hour |
  | Companies added | 30 per hour |
  | CV uploads | 20 per hour |
  | Extension connections | 20 per hour |
  | Data exports | 10 per hour |
  | Extension fill reports | 300 per hour |

  Going over returns a 429 that says when to retry.
- **CVs** are capped at 4 MB, under Vercel's 4.5 MB request limit. Profile fields have length limits.
- **The daily scan** starts with the users who've waited longest, and stops starting new scans after 240 s, inside the 300 s function limit. Whoever is left goes first the next day.
- **Security headers** (`vercel.json` → `headers`): a Content-Security-Policy that allows only this site, Clerk (`*.clerk.accounts.dev`, `*.protect.clerk.com`, `img.clerk.com`), Cloudflare's challenge and Google Fonts. Also `frame-ancestors 'none'` and `X-Frame-Options: DENY` against clickjacking, `nosniff`, a referrer policy and a permissions policy. **When you move Clerk to a production instance on your own domain, add its Frontend API host (`clerk.<your-domain>`) to `script-src` and `connect-src`.** Otherwise sign-in stops loading.
- **Privacy notice:** `frontend/public/privacy.html`, linked from the sign-in screen and the Profile tab. Set `PRIVACY_CONTACT` to an email address or an `https://` link to show where people can ask about their data. Until it's set, that section stays hidden.

## Not done yet

- **Clerk production instance.** The connected Clerk instance is a development one (`pk_test_…`). Its sign-in works, but it shows a development banner and has low limits. A production instance needs a domain you own: add it in the Clerk dashboard, then update `AUTH_ISSUER`, `AUTH_JWKS_URL` and the publishable key.

## How sign-in is checked

The API accepts only RS256 session tokens signed by the issuer's keys (`AUTH_JWKS_URL`), from `AUTH_ISSUER`, unexpired, and issued for one of `AUTH_AUTHORIZED_PARTIES`. Every query is limited to that user, and another user's job, task or saved answer returns 404. See `src/api/auth.py` and `tests/test_accounts.py`.

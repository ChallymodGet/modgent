# Hosting ModGent on Vercel

ModGent runs in two modes, chosen by `APP_MODE`:

| | `local` (default) | `hosted` |
|---|---|---|
| Users | Just you, no sign-in | Anyone with an account |
| Database | `jobs.db` (SQLite) | Postgres (`DATABASE_URL`) |
| CVs | `data/cv/` | Private Vercel Blob |
| Discovery and Apply | Edge on your machine | Not on the server. The browser extension does this (step 3) |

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

## Not done yet

- **Clerk production instance.** The connected Clerk instance is a development one (`pk_test_…`). Its sign-in works, but it shows a development banner and has low limits. A production instance needs a domain you own: add it in the Clerk dashboard, then update `AUTH_ISSUER`, `AUTH_JWKS_URL` and the publishable key.

## How sign-in is checked

The API accepts only RS256 session tokens signed by the issuer's keys (`AUTH_JWKS_URL`), from `AUTH_ISSUER`, unexpired, and issued for one of `AUTH_AUTHORIZED_PARTIES`. Every query is limited to that user, and another user's job, task or saved answer returns 404. See `src/api/auth.py` and `tests/test_accounts.py`.

# Fin AI — AI-Powered Financial Assistant

Fin AI is a financial assistant with a FastAPI backend and a static HTML/CSS/JavaScript frontend. It includes document-based financial question answering, financial-rate data, account authentication, and personal finance features.

## Features

- AI Advisor chat with streaming replies, Markdown answers, attachments (PDF, DOCX, CSV, TXT, and pictures: payment screenshots, bills and receipts as JPG, PNG, WebP or HEIC, also by pasting), saved "Past chats", and answers that use the signed-in user's own statement, budgets, goals and net worth
- Financial question answering backed by financial documents and retrieval
- Dashboard with monthly spending history, a Transactions page (search, month/category filters, fix a category once and Finace remembers it, CSV download), net worth trend, payment reminders and budget alerts at 90% of a limit
- Goals, reminders and chats are stored on the account, so they follow the user across devices
- "Download my data" and "Delete account" on the Profile page
- Installable as an app (web manifest + service worker; the API is never cached)
- Home "money pulse": this month's net, a budget ring and three smart cards (habit changes, bills due, festival-season tips, goal plans, spending forecast)
- Bills and subscriptions found automatically from statements, with reminders 3 days before they renew
- Spending forecast ("at this pace you'll spend ₹X this month") and savings goals with a target date and a monthly/weekly plan
- Household: shared budgets with family or flatmates (join with an invite code; members see totals, never transactions)
- Two-factor sign-in with an authenticator app (QR setup, 8 one-time recovery codes)
- Weekly money summary email every Monday (opt in on Profile) and a one-page monthly PDF report
- Daily budget streak: days inside the daily allowance grow it; an over-budget day cools it (halves it) instead of resetting it; streak freezes absorb a bad day; badges at 7, 30 and 100 days
- Weekly challenges picked from the user's own spending ("No food delivery this weekend; save ~₹350"), checked against statement data or self check-in, and household challenges done together
- Finace Wrapped: a monthly shareable image with percentages and counts only (never amounts) and the user's invite code
- Invite links (`auth.html?ref=CODE`): a friend who signs up starts with a challenge and both get a streak freeze
- Phone notifications (web push): bills due tomorrow, card dues, challenge deadlines, paused streaks, Wrapped ready, advance tax; at most 3 a day
- Fresh data without uploads: paste bank SMS / alert e-mails, scan a receipt photo (AI vision, Tesseract fallback), add cash expenses, or forward bank e-mails to a private import address
- Finace Score (300–900) with its five parts and the one thing to fix first
- Tax helper (old vs new regime with the user's numbers, 80C/80D/NPS found in transactions, advance-tax dates), credit card tracker, and bill splitting with UPI payment links
- Tamil and Hindi interface (menus, buttons, headings) and AI replies in the chosen language
- Guided first run with one-click sample data; team dashboard (active users, retention, feature use, AI cost); signed-in devices with sign-out controls
- Statements encrypted at rest
- Signature violet accent, count-up numbers, staggered cards, a celebration when a goal is reached, category icons and illustrated empty states
- FastAPI backend with MySQL (pooled connections)
- Financial-rate endpoints and a separate gold/silver rate scraper

## Technology

- Python and FastAPI
- MySQL
- FAISS and Sentence Transformers for document retrieval
- HTML, CSS, and JavaScript (shared design system in `frontend/app-shell.css` + `frontend/theme-common.css`)
- OpenRouter-compatible LLM API integration

## Running locally

```text
python -m venv .venv
.venv\Scripts\pip install -r backend/requirements.txt
copy backend\.env.example backend\.env     # then fill in the values
```

Run both from the project root:

```text
.venv\Scripts\python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
.venv\Scripts\python scripts\serve_frontend.py 5517
```

Open http://127.0.0.1:5517/auth.html. The frontend calls the API at `http://127.0.0.1:8000` on local hosts and at `<same origin>/api` elsewhere; override it with `window.FINACE_API_BASE` or `localStorage.finace_api_base`.

Database changes are versioned in `backend/migrations.py` and applied automatically at startup (`GET /health` reports `schema_version`).

Tests: see [Tests](#tests) below.

Weekly emails go out on Mondays from 9:00 (server time) to users who switched them on; set `FIN_AI_WEEKLY_EMAILS=false` to stop the sender on a server. Only one worker sends at a time (MySQL lock).

The rate scraper is optional and runs as its own process: `pip install -r backend/requirements-scraper.txt`, then `python -m backend.rates`.

### One command with Docker

```text
copy backend\.env.example backend\.env      (fill in the values)
docker compose up --build
```

This starts MySQL, Redis, the API and the website; open http://localhost:5517/auth.html. On Windows without Docker, `start-finace.bat` starts the API and website from the project's `.venv` and opens the browser.

### Tests

- Backend: `.venv\Scripts\python -m unittest backend.test_auth backend.test_features backend.test_parser backend.test_growth backend.test_engage backend.test_tools backend.test_images backend.test_security backend.test_phone backend.test_fixes`
- Frontend syntax: `node scripts/check-frontend.mjs`
- Phone app's message reader: `gradlew testDebugUnitTest` in `android/`
- Browser (needs Finace running): `.venv\Scripts\python -m playwright install chromium` once, then `.venv\Scripts\python -m pytest e2e`. A throwaway account is created and removed; the AI chat is faked so no credits are spent.

GitHub Actions (`.github/workflows/ci.yml`) runs the backend, frontend and browser tests on every push, with a MySQL service.

### Optional features: what to set up

- **Phone notifications:** `python -m backend.push keys` prints a key pair; put the three lines in `backend/.env`. Notifications need HTTPS in production (localhost works for development). On iPhone they work after "Add to Home Screen".
- **Forward-to-import:** pick a domain or subdomain for incoming mail (for example `in.yourdomain.com`), point its MX record at an inbound-parse service (SendGrid Inbound Parse or Mailgun Routes), and set the webhook URL to `https://finace:<FIN_AI_INBOUND_SECRET>@<api>/inbound/email` (the part before `@` is sent as a Basic-auth password, so it stays out of web-server logs; a service that can add headers can send `X-Finace-Inbound-Secret` instead). Set `FIN_AI_IMPORT_DOMAIN` and `FIN_AI_INBOUND_SECRET`. Password-protected PDF statements can't be read from e-mail; users upload those on the website, which asks for the password.
- **Live bank data (Account Aggregator):** needs an agreement with an AA partner such as Setu or Finvu (an RBI-licensed consent flow). Not built yet: the SMS, receipt and e-mail imports cover fresh data until then.
- **Team dashboard:** add team e-mails to `FIN_AI_ADMIN_EMAILS` (or set `users.is_admin = 1`); they get a "Team" item in the menu.
- **Statement encryption key:** set `FIN_AI_DATA_KEY` (a Fernet key) in production so rotating the JWT secret never locks old statements.

## Running at scale

- Run several workers behind a reverse proxy and pass the client IP through, otherwise every user shares the proxy's IP rate-limit bucket:
  `uvicorn backend.main:app --workers 4 --proxy-headers --forwarded-allow-ips="<proxy ip>"`
- Keep `workers × FIN_AI_DB_POOL_SIZE` below MySQL's `max_connections` (default 151).
- Set `FIN_AI_REDIS_URL` so rate limits are shared by every worker (`pip install -r backend/requirements-optional.txt`). Without it they are per process.
- Set `FIN_AI_COOKIE_SECURE=true` behind HTTPS. Use `FIN_AI_LOG_FORMAT=json` for log collectors and `FIN_AI_SENTRY_DSN` for error reports; every response carries an `X-Request-ID`.
- `FIN_AI_MONTHLY_TOKENS` caps AI usage per user per month; short questions go to `FIN_AI_LLM_MODEL_FAST`, files and long chats to `FIN_AI_LLM_MODEL_DEEP`. `GET /ai/usage` shows a user's spend.
- Gold and silver rates come from IBJA automatically when today's rates are missing (`FIN_AI_RATES_AUTO_FETCH`).
- `GET /health` checks the database and is suitable for load-balancer health probes.

## Frontend Build

The theme switch is bundled separately with esbuild and mounted into the existing pages:

```text
npm install
npm run build:frontend
```

The build writes the browser-ready toggle assets to `frontend/theme-toggle-bundle/`.

## Authentication

Registration and password-reset codes expire after ten minutes, are consumed once, are stored only as keyed hashes and stop working after five wrong tries. The email is sent first and the code is stored afterwards, so no database connection is held while mail is delivered. Logins are rate limited per email and per IP. New passwords are checked against common and breached passwords. Resetting or changing a password signs out other sessions. Exporting data, changing the email (which must then be verified with a code sent to the new address), changing the UPI ID, changing two-step sign-in and deleting the account need "confirm it's you" (password or emailed code). Users get emails about new-device sign-ins and important changes.

See [SECURITY.md](SECURITY.md) for everything that protects users, the go-live checklist and what to do in an incident.

Sessions use httpOnly cookies: a 30-minute access cookie and a 30-day refresh cookie (rotated on every use; reuse of an old one revokes the whole session). JavaScript never sees either token. Cookie-authenticated writes must send `X-Requested-With` (CSRF check); `auth-session.js` adds it and refreshes the session once on a 401 before sending the user to sign in. "Continue with Google" appears on the sign-in page when `FIN_AI_GOOGLE_CLIENT_ID` is set.

### Turning on "Continue with Google"

The button is always on the sign-in and sign-up forms; it starts working once the API knows your Google client ID.

1. Open https://console.cloud.google.com/, create (or pick) a project, and set up the **OAuth consent screen** (External, app name "Finace", your support email).
2. Go to **APIs & Services > Credentials > Create credentials > OAuth client ID**, type **Web application**.
3. Under **Authorized JavaScript origins** add every address the site is opened from, e.g. `http://localhost:5517`, `http://localhost` and your production `https://` domain. No redirect URI is needed.
4. Copy the client ID (it ends in `.apps.googleusercontent.com`) into `backend/.env` as `FIN_AI_GOOGLE_CLIENT_ID=...` and restart the API.
5. Open the site at `http://localhost:5517/auth.html` (use the same host you authorised). Google's own button replaces the placeholder.

New Google users get a verified Finace account automatically; an existing account with the same email is linked.

## Repository Structure

```text
backend/
  main.py          API routes (auth, profile, statements, suggestions, chat, rates)
  db.py            pooled MySQL access
  llm.py           OpenRouter client (pooled, streaming, concurrency cap)
  features.py      goals, reminders, chat history, insights, categories, export/delete
  extras.py        money pulse, bills, forecast, household, settings, weekly email, PDF report
  twofactor.py     authenticator-app sign-in (TOTP), recovery codes
  engage.py        streaks, challenges, Wrapped, invite rewards
  push.py          web push subscriptions and the daily notification sender
  imports.py       bank SMS parser, receipts, manual entries, inbound e-mail import, sample data
  score.py         Finace Score
  tax.py           old vs new regime, deductions, advance tax
  tools.py         credit cards, bill splitting, language and UPI preferences
  admin.py         usage events, team metrics, signed-in devices
  crypto.py        encryption of stored statements
  insights.py      monthly totals, budget status, the AI's view of the user's data
  sessions.py      cookie sessions, refresh tokens, Google sign-in
  migrations.py    versioned schema changes
  cache.py         Redis with in-memory fallback
  observability.py logging, request IDs, Sentry
  ibja.py          official IBJA gold/silver rates
  limits.py        rate limits (Redis when configured)
  auth.py          cookie / bearer authentication
  networth.py      assets, liabilities and payments
  bank_parser.py   bank statement parsing
  rag.py           document retrieval
  rates.py         metal-rate scraper (separate process)
  documents/
documents/
frontend/
  app-shell.css    shared layout and components (sidebar, cards, top bar)
  auth-session.js  cookie session, refresh, API base, shared UI helpers
  layout.js        shared sidebar menu and user card on every page
  finace-charts.js small themed SVG charts (bars, line)
  finace-accent.css signature accent colour, motion and character styles
  finace-motion.js count-up numbers, card entrance, celebrations, category tiles, empty states
  household.html   shared household budgets
  challenges.html  streak, badges, challenges and invites
  wrapped.html     monthly shareable Wrapped image
  finace-engage.js streak card, invite sharing, one-time celebrations
  finace-notify.js turning phone notifications on and off
  finace-i18n.js   Tamil and Hindi interface text
  tools.html, tax.html, cards.html, split.html   money tools
  admin.html       team dashboard
  dashboard.js, profile.js   page scripts (moved out of the HTML)
e2e/               browser tests (Playwright)
scripts/           check-frontend.mjs
deploy/nginx.conf  web server config used by docker-compose
  transactions.html searchable, filterable transactions with CSV export
  sw.js, manifest.webmanifest  installable app
  ai-chat.js/.css  AI Advisor chat
  onboarding.js    first-run profile questionnaire
README.md
```

# Fin AI — AI-Powered Financial Assistant

Fin AI is a financial assistant with a FastAPI backend and a static HTML/CSS/JavaScript frontend. It includes document-based financial question answering, financial-rate data, account authentication, and personal finance features.

## Features

- AI Advisor chat with streaming replies, Markdown answers, attachments (PDF, DOCX, CSV, TXT) and answers tailored to the signed-in user's profile
- Financial question answering backed by financial documents and retrieval
- Dashboard, net worth tracker, payment reminders, saved AI suggestions and investment guides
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
.venv\Scripts\python -m http.server 5517 --directory frontend
```

Open http://127.0.0.1:5517/auth.html. The frontend calls the API at `http://127.0.0.1:8000` on local hosts and at `<same origin>/api` elsewhere; override it with `window.FINACE_API_BASE` or `localStorage.finace_api_base`.

Tests: `.venv\Scripts\python -m unittest backend.test_auth`

The rate scraper is optional and runs as its own process: `pip install -r backend/requirements-scraper.txt`, then `python -m backend.rates`.

## Running at scale

- Run several workers behind a reverse proxy and pass the client IP through, otherwise every user shares the proxy's IP rate-limit bucket:
  `uvicorn backend.main:app --workers 4 --proxy-headers --forwarded-allow-ips="<proxy ip>"`
- Keep `workers × FIN_AI_DB_POOL_SIZE` below MySQL's `max_connections` (default 151).
- AI chat limits and the AI concurrency cap are per process; move them to Redis when running more than one server.
- `GET /health` checks the database and is suitable for load-balancer health probes.

## Frontend Build

The theme switch is bundled separately with esbuild and mounted into the existing pages:

```text
npm install
npm run build:frontend
```

The build writes the browser-ready toggle assets to `frontend/theme-toggle-bundle/`.

## Authentication

Registration and password-reset codes expire after ten minutes and are consumed once. OTP creation/resend changes are committed only after email delivery succeeds. Logins are rate limited per email and per IP. Resetting a password signs out every existing session, and changing the account email requires the current password. Authenticated frontend requests attach the JWT stored in `localStorage` as a bearer token; when the API rejects it, the user is signed out and sent to the sign-in page.

## Repository Structure

```text
backend/
  main.py          API routes (auth, profile, statements, suggestions, chat, rates)
  db.py            pooled MySQL access
  llm.py           OpenRouter client (pooled, streaming, concurrency cap)
  limits.py        in-process AI rate limits
  auth.py          bearer-token authentication
  networth.py      assets, liabilities and payments
  bank_parser.py   bank statement parsing
  rag.py           document retrieval
  rates.py         metal-rate scraper (separate process)
  documents/
documents/
frontend/
  app-shell.css    shared layout and components (sidebar, cards, top bar)
  auth-session.js  session, API base, sign-out on expiry, shared UI helpers
  ai-chat.js/.css  AI Advisor chat
  onboarding.js    first-run profile questionnaire
README.md
```

# Finace audit — November 2026

Everything in "Fixed" is already changed in the working tree (nothing committed). The backend test suite went from 17 tests (1 failing) to 34 passing, and the main flows were checked in a browser with a throwaway local account (since deleted).

## 1. Bugs fixed

### Security
| Issue | Where | Fix |
|---|---|---|
| Bank-statement text (UPI payee names, narrations) was inserted as raw HTML. A payee who names themselves `<img onerror=…>` could run script in Finace and steal the login token. | dashboard | All statement text is escaped. Same escaping added to net worth, notifications, suggestions and profile. |
| Account pre-hijacking: if someone registered your email first (unverified), your later sign-up kept *their* password. | `/register` | Re-registering an unverified account replaces name, DOB and password. |
| User-supplied names were injected into OTP/welcome emails as HTML, so the app could be used to send phishing links from Finace's address. | emails | Names are HTML-escaped. |
| No rate limit on `/login` (unlimited password guessing). Unknown emails also answered faster than known ones. | `/login` | 10 tries / 15 min per email, 300 per IP; constant-time check for unknown emails. |
| Changing the account email needed only a session token (email change → password reset = takeover). | `/update-email` | Requires the current password, validates the address, rate limited. |
| A password reset did not sign out existing sessions. | auth | `password_changed_at` + token `iat`: older sessions get 401. |
| Anonymous `/chat` had no limits (anyone could spend the OpenRouter budget). | `/chat` | Per-user and per-IP limits; same for AI suggestions/classification. |

### Data and logic
| Issue | Fix |
|---|---|
| Net Worth saved loans by re-parsing the formatted display ("₹22.00L" → **₹22**). Every loan ≥ ₹1 lakh was stored ~1,00,000× too small. | Raw numbers kept on the element; verified a ₹25L loan with ₹3L paid saves as ₹22,00,000. |
| Interest-free loans ignored the amount already paid. | Outstanding = principal − paid. |
| "Mortgage Asset" never created its linked loan liability. | Loan sync now runs for every asset category. |
| Confirming a SIP/EPF contribution *subtracted* it from the asset. | Assets go up, liabilities go down; atomic update with row lock; loan/EMI detail rows and the parent asset kept in sync. |
| Net-worth change notification after a payment showed a drop instead of a rise. | Uses the server's previous/new net worth. |
| Past months' unpaid reminders piled up forever (month reset ran before data loaded); API failure showed *demo* reminders to real users. | Reminders filtered to the current month, history capped at 50, no demo data for signed-in users. |
| The rate scraper ran `DROP TABLE metal_rates` on every start, wiping history. | `CREATE TABLE IF NOT EXISTS` + upsert, fresh connection per run. |
| `/metal-rates` returned nothing unless the scraper ran today, and browsers asked for the UTC date (yesterday before 5:30 am IST). | Returns the latest available day and its date; pages show "As of 20 Nov". |
| Chat attachments: PDFs/DOCX were sent to the AI as binary garbage; a file with no typed message failed with 422. | Text extracted from PDF/DOCX/CSV/TXT (5 MB cap); attachment-only messages get a default prompt. |
| Suggestion limit (5) existed only in one page; extras were hidden and undeletable; dates broke outside Chrome. | Enforced server-side (409), all items shown, ISO dates. |
| New sign-ups were sent to `Home.html?onboard=1`, which nothing handled, so nobody ever filled in a profile. | `onboarding.js` questionnaire on Home. |
| The chat page always treated logged-in users as guests (`index_fix.js` read the wrong storage). | Chat rebuilt; file no longer used. |
| Goals and budget limits were stored without a user id, so the next person on a shared browser saw them. | Per-user keys with one-time migration; sign-out clears session data. |
| Expired sessions failed silently (empty pages, errors). | Any 401 or expired token signs out and shows "Your session has expired" on the sign-in page. |
| Profile: a missing `</div>` trapped the toast and AI button inside a hidden modal, so "saved" messages never appeared. | Closed. |
| Sign-in page: OTP listeners stacked on every resend (double submissions); an expired session bounced users into the app and back. | Listeners wired once, in-flight guard, token expiry checked. |
| Dashboard: "Good morning" hard-coded; goals with target 0 showed NaN%; budgets said "Over budget!" at 91%; PNG/JPG uploads always failed; statement saves weren't checked. | Time-based greeting, guarded maths, warn at 90% / over at 100%, PDF/CSV/TXT only, save errors shown. |
| SWP calculator counted withdrawals after the corpus ran out. | Counts real withdrawals and says when the money runs out. |
| Tax content was pre-July-2024 (equity LTCG 10% over ₹1L, gold 20% with indexation, FD TDS ₹40,000). | Updated to current rules (12.5%/20%, ₹1.25L, 24-month gold, TDS ₹50k / ₹1L seniors, 80C old-regime only) with an "as of FY 2026-27" note. Fake "estimated" gold price (₹7,200/g) removed. |
| Backend: stale test, PDF parsing and bcrypt blocking the event loop, `index` undefined if startup failed, docs looked in the wrong folder, deprecated `on_event`. | Fixed (see section 3). |

## 2. UI consistency (matched to the dashboard)
- **AI chat rebuilt** on the dashboard shell: streaming answers, typing indicator, safe Markdown (tables, lists, code), Copy / Save / Regenerate, Stop, Retry on error, attachments with drag-and-drop, per-user history, "New chat" with Undo, starter prompts tailored to the profile, an on-demand "top money move" card (honours the Auto Popup switch, which previously did nothing), disclaimer.
- **Home rebuilt** on the same sidebar shell (it had its own header, fonts and no sidebar). Alerts popover, rates ticker and finance hub kept.
- Dashboard CSS moved to `app-shell.css` so every page can share it.
- One guest banner style everywhere (was purple on some pages, teal on another, "Login" pointed to Home on two pages).
- Brand subtitle no longer upper-cased on some pages; Investments uses monochrome icon tiles; Profile uses the standard AI button; "AI Chatbot" in the sidebar no longer looks like a button on some pages only; "Logout" no longer shown to guests; mobile avatar no longer overlaps "Logout"; negative money shows as "−₹22.00L", not "₹-22.00L".

## 3. What breaks with 1000 people logging in (and what was done)
| Problem | Effect | Status |
|---|---|---|
| A new MySQL connection per query (5–10 per page load); default `max_connections` is 151. | "Too many connections" errors and slow handshakes. | **Fixed:** shared pool (`backend/db.py`) with a bounded wait and a 503 instead of a crash. |
| bcrypt (~0.25 s CPU), PDF/OCR parsing (seconds) and RAG embedding ran inside `async` endpoints. | One upload or a burst of sign-ups froze the whole API for everyone. | **Fixed:** moved to worker threads; endpoints with no awaits made synchronous. |
| A new HTTPS client per AI call, no concurrency cap. | Slow chats, provider 429s, cost spikes. | **Fixed:** pooled client, 32 concurrent calls per worker, queue with timeout, streaming. |
| No login rate limit; IP limits keyed on `request.client.host`. | Brute force; behind a proxy, all users share one IP bucket. | **Fixed** login limit. **You must** run uvicorn with `--proxy-headers --forwarded-allow-ips`. |
| Welcome email sent before the verify response. | Slow sign-up. | **Fixed:** background task. |
| Auth bookkeeping tables grow forever. | Slower queries over time. | **Fixed:** indexes + periodic cleanup. |
| Single process. | ~40 concurrent blocking requests per process. | **To do:** `--workers 4` (or more machines), keeping workers × pool size < `max_connections`. |
| AI limits are in memory. | Not shared across workers/servers. | **To do:** move to Redis. |
| OTP transactions stay open while the SMTP email sends (by design: "commit only after delivery"). | Each sign-up holds a DB connection for 1–3 s. | **To do:** outbox pattern (insert inactive code, send, activate). |
| JWT in `localStorage`, 24 h, no refresh. | Any XSS can steal sessions; users are logged out daily. | **To do:** httpOnly cookie + short access token + refresh token. |
| Sentence-transformers model (~0.5 GB RAM with torch) per worker. | Memory limits how many workers fit. | **To do:** precompute the index at build time or use a hosted embedding API. |

## 4. Outdated or dead parts (not deleted — your call)
- `backend/networth_enhanced.py` — not imported anywhere and has **no authentication**; delete it so it can never be mounted.
- `frontend/index_fix.js`, `frontend/finace-nav.js`, `frontend/style.css`, `frontend/_temp.html`, `frontend/FinaceLogo.jpeg` — no longer referenced.
- `frontend/finace-dark.css` — still loaded by investment, investment-detail and suggestions but mostly overridden; migrate them to `app-shell.css` and remove it.
- `frontend/theme-toggle-bundle/chunks/*` (GlassToggle, ShaderToggle…) and the `react`, `react-dom`, `@designcodeio/threeui` dependencies — the toggle no longer uses them.
- `backend/bank_parser_corrupted*.py`, `backend/debug_parser.py`, `debug.log`, `*.db` files, `_auth_bg_check.js`, `backend/scraping_improvements.txt` — local leftovers.
- `PNG/` (~10 MB, untracked) — source artwork; keep it out of the repo or use Git LFS.
- The 5–6 near-identical copies of sidebar markup and inline CSS per page — the root cause of the design drift.
- Investment "example" text still quotes old prices (e.g. gold ~₹6,800/g "today").
- The scraper depends on three jewellers' page layouts (Selenium); expect breakage. An official feed (IBJA rates) is sturdier.

## 5. Next-level ideas
**Product / UX**
1. Conversation list for the AI (multiple chats, search, rename) stored server-side so it syncs across devices.
2. Let the AI see the user's real data on request ("How am I doing this month?") using the statement, budgets and net worth already in the database.
3. One shared layout script (sidebar, top bar, toast, FAB) instead of copying markup into every page; or move to a small framework (Astro/Svelte/React) with components.
4. Monthly "money check-up" email and in-app summary; budget alerts when a category passes 90%.
5. Automatic categorisation learning from user corrections on transactions.
6. Accessibility pass: visible focus everywhere, labels on icon buttons, colour contrast in light mode.

**Backend**
1. Alembic migrations instead of `CREATE TABLE IF NOT EXISTS` + ad-hoc `ALTER`s.
2. Pydantic request models (validation and API docs for free) instead of loose `Form` fields.
3. Structured logging + Sentry; metrics on AI latency/cost per user.
4. Redis for rate limits, caching of `/metal-rates` and the net-worth summary.
5. Move notifications from `localStorage` to the database so reminders work across devices.
6. Keep the tax-facts block in the AI system prompt (`backend/main.py`) reviewed every Budget.

## 6. Sign-in page (design kept as is)
- Show/hide password toggle, Caps Lock warning, and a password-strength hint on sign-up.
- Resend-code countdown (the API allows 3 per 15 min; the button gives no feedback until it fails).
- "Continue with Google" (OAuth) to skip OTP email for most users.
- Make the form visible on load on mobile (the reveal-on-hover pattern is hard to discover on touch).
- Explicit consent checkbox for terms/privacy on sign-up; link the cookie preferences from the footer.
- Remember the email on the device after the first login.

## Files to know
- New: `backend/db.py`, `backend/llm.py`, `backend/limits.py`, `frontend/app-shell.css`, `frontend/ai-chat.js`, `frontend/ai-chat.css`, `frontend/home.css`, `frontend/onboarding.js`, `backend/requirements-scraper.txt`, `.claude/launch.json` (dev servers; the frontend one sends `no-cache` so edits always show).
- Database: on start the API adds a nullable `users.password_changed_at` column and two indexes (already applied to your local MySQL).

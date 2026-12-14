# Security at Finace

## Reporting a problem

Found a security issue? Please email the address in
[`frontend/.well-known/security.txt`](frontend/.well-known/security.txt)
instead of opening a public GitHub issue. Include what you found, how to
reproduce it and what an attacker could do. We aim to reply within 3 days.

## What protects users today

| Area | Protection |
|---|---|
| Passwords | bcrypt hashes; common, guessable and breached passwords are refused (Have I Been Pwned range check) |
| Sign-in codes | 6-digit emailed codes stored as keyed hashes, 10-minute expiry, stop working after 5 wrong tries, rate limits per email and address |
| Two-step sign-in | Authenticator app (TOTP) with encrypted secret, codes usable once, 8 hashed recovery codes; required for admins |
| Sessions | httpOnly cookies, 30-minute access token, rotating refresh token; reuse of an old token ends every session in that chain and alerts the user and team |
| CSRF | SameSite cookies plus a required `X-Requested-With` header |
| Sensitive actions | "Confirm it's you" (password or emailed code, valid 10 minutes) for data export, email change, UPI ID change, two-step changes and account deletion; a new email must be verified with a code |
| Alerts | Emails for new-device sign-ins, password/email/UPI changes, two-step turned off, and blocked stolen sessions; admin alerts for spikes in failed sign-ins and the AI daily cap |
| Bots and cost abuse | Cloudflare Turnstile on sign-up, password reset and guest chat (when configured); per-user, per-guest and whole-service daily AI caps |
| Data at rest | Statement transactions and AI chats encrypted (Fernet, `FIN_AI_DATA_KEY`); encrypted backups (`scripts/backup_db.py`) |
| Data in transit | HTTPS with HSTS in production; optional verified TLS to MySQL (`FIN_AI_DB_SSL_CA`) |
| Browser | Content-Security-Policy, no framing, no MIME sniffing, strict referrer and permissions policies; API responses are never cached |
| AI | Attachments, pictures and statements are treated as data, never as instructions; the AI cannot change anything in the account |
| Logs | Security events with device and address kept at least 180 days (`FIN_AI_LOG_RETENTION_DAYS`), shown to users on Profile and to admins on the team dashboard |
| Code | GitHub Actions: unit + browser tests, pip-audit, gitleaks, CodeQL, OWASP ZAP baseline; Dependabot updates |

## Before going live

1. `FIN_AI_ENV=production`. The API refuses to start until the essentials are set
   (secure cookies, `FIN_AI_DATA_KEY`, a 32+ character JWT secret, https:// CORS origins).
2. Serve only over HTTPS. Open ports 80/443 to the internet; never 8000 (API) or 3306 (MySQL).
3. Put Cloudflare (or another WAF) in front: DDoS protection, bot rules, rate limits.
   Restore real visitor addresses in nginx (`set_real_ip_from` + `CF-Connecting-IP`).
4. Set `FIN_AI_TURNSTILE_SITE_KEY`/`FIN_AI_TURNSTILE_SECRET`, `FIN_AI_DAILY_AI_TOKENS`,
   `FIN_AI_ADMIN_EMAILS` and `FIN_AI_BACKUP_KEY`. Schedule `scripts/backup_db.py` daily
   and store the key and copies away from the server. Test a restore.
5. Fill in the grievance officer and contact email in `frontend/privacy.html`
   and `frontend/.well-known/security.txt`. Have a lawyer review the privacy notice.
6. Rotate every secret that was ever shared or committed, and give each environment its own.
7. Run a penetration test (or at least OWASP ZAP's full scan) against a staging copy.

## If something goes wrong (incident response)

1. **Contain.** Revoke the leaked key or password; sign users out (`UPDATE refresh_tokens SET revoked_at=UTC_TIMESTAMP()`
   and set `password_changed_at` for affected users); block attacking addresses at Cloudflare.
2. **Report.** Indian law sets deadlines:
   - CERT-In: report cyber-security incidents within **6 hours** of noticing them (incident@cert-in.org.in).
   - Data Protection Board of India and affected users: report personal-data breaches without delay
     (detailed report within 72 hours) under the DPDP Rules.
3. **Investigate** with the security log (`user_events`), server logs and the admin dashboard's Security panel.
4. **Fix and tell users** what happened and what they should do (for example, change passwords).
5. **Write down** what happened and what changed, so it doesn't happen again.

## Known gaps

- The CSP still allows `'unsafe-inline'` styles, because many pages use `style="…"` attributes.
  Scripts must be files (`finace-actions.js` connects buttons to code), so injected markup can't
  run anything, but it could still restyle a page.
- Field-level encryption covers statements and chats; other profile fields (date of birth, net-worth
  entries) rely on disk and backup encryption.

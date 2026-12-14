"""Account and platform security for Finace.

What lives here (each piece is small and used from main.py and friends):

* Production checks: in production (FIN_AI_ENV=production) the API refuses
  to start without secure cookies, a separate data-encryption key, a strong
  JWT secret and HTTPS-only CORS origins. Missing nice-to-haves are logged.
* Security headers on every API response (no framing, no sniffing, no
  caching of financial data, HSTS in production).
* Sign-in codes: stored as keyed hashes, never as the 6 digits, and a code
  stops working after MAX_OTP_ATTEMPTS wrong tries.
* Password checks: common and guessable passwords, and passwords seen in
  data breaches (Have I Been Pwned "range" API: only the first 5 characters
  of the password's SHA-1 hash leave the server, never the password).
* "Confirm it's you" (re-authentication): sensitive actions such as
  exporting data, changing the email or UPI ID, turning off two-step
  sign-in or deleting the account need a password or emailed code from the
  last REAUTH_MINUTES minutes. The API answers 403 with X-Reauth-Required,
  and the shared page script asks the user and retries.
* Bot check (Cloudflare Turnstile), only when FIN_AI_TURNSTILE_SECRET is set:
  sign-up, password reset and guest chat.
* AI spending cap per day for the whole service, and a daily cap per guest.
* Security log (user_events), emails to the user about important changes,
  and alerts to admins when failed sign-ins spike or a stolen session is
  detected. Old log rows are purged after FIN_AI_LOG_RETENTION_DAYS
  (never less than 180 days; CERT-In asks for 180).
* A security checkup for the Profile page.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import html
import logging
import os
import re
import threading
import time
from datetime import datetime, timedelta, timezone

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, Response
import jwt
from jwt import PyJWTError as JWTError
from pydantic import BaseModel, Field
from starlette.datastructures import MutableHeaders

from . import db, sessions
from .auth import get_current_user
from .config import get_jwt_secret_key
from .limits import WindowLimiter

logger = logging.getLogger(__name__)
router = APIRouter()


# ── Settings ────────────────────────────────────────────────────────────────
def _flag(name: str, default: bool) -> bool:
    value = os.getenv(name)
    if value is None or not value.strip():
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, "").strip() or default)
    except ValueError:
        return default


def environment() -> str:
    return (os.getenv("FIN_AI_ENV", "development").strip().lower() or "development")


def is_production() -> bool:
    return environment() in {"production", "prod"}


def api_docs_enabled() -> bool:
    """/docs and /openapi.json list every endpoint: off in production unless asked for."""
    return _flag("FIN_AI_API_DOCS", not is_production())


def config_problems() -> tuple[list[str], list[str]]:
    """(blocking problems in production, warnings)."""
    errors: list[str] = []
    warnings: list[str] = []
    if not sessions.cookie_secure():
        errors.append("FIN_AI_COOKIE_SECURE=true (sign-in cookies must only travel over HTTPS)")
    if not os.getenv("FIN_AI_DATA_KEY", "").strip():
        errors.append("FIN_AI_DATA_KEY (a separate key for encrypted statements and chats)")
    try:
        if len(get_jwt_secret_key().strip()) < 32:
            errors.append("FIN_AI_JWT_SECRET_KEY of at least 32 random characters")
    except RuntimeError:
        errors.append("FIN_AI_JWT_SECRET_KEY")
    origins = [o.strip() for o in os.getenv("FIN_AI_CORS_ORIGINS", "").split(",") if o.strip()]
    if not origins:
        errors.append("FIN_AI_CORS_ORIGINS (your https:// website address)")
    elif any(not o.startswith("https://") for o in origins):
        errors.append("FIN_AI_CORS_ORIGINS with https:// addresses only")
    if _flag("FIN_AI_API_DOCS", False):
        warnings.append("FIN_AI_API_DOCS is on: the API map at /docs is public")
    if _int("FIN_AI_DAILY_AI_TOKENS", 0) <= 0:
        warnings.append("FIN_AI_DAILY_AI_TOKENS is not set: there is no daily cap on AI spending")
    if not turnstile_enabled():
        warnings.append("FIN_AI_TURNSTILE_SECRET is not set: sign-up and guest chat have no bot check")
    host = os.getenv("FIN_AI_DB_HOST", "").strip().lower()
    if host not in {"", "localhost", "127.0.0.1", "db", "mysql"} and not os.getenv("FIN_AI_DB_SSL_CA", "").strip():
        warnings.append("FIN_AI_DB_SSL_CA is not set: the database connection is not encrypted")
    if not admin_emails_from_env():
        warnings.append("FIN_AI_ADMIN_EMAILS is not set: nobody receives security alerts")
    return errors, warnings


def check_config() -> None:
    """Log problems; in production refuse to start on the serious ones."""
    errors, warnings = config_problems()
    if is_production():
        for item in warnings:
            logger.warning("Security: %s", item)
        if errors:
            raise RuntimeError("Finace will not start in production until these are set: " + "; ".join(errors))
    elif errors:
        logger.info("Development mode. Before going live set: %s", "; ".join(errors))


# ── Security headers for API responses ──────────────────────────────────────
API_HEADERS = (
    ("X-Content-Type-Options", "nosniff"),
    ("X-Frame-Options", "DENY"),
    ("Referrer-Policy", "no-referrer"),
    ("Permissions-Policy", "camera=(), microphone=(self), geolocation=(), payment=(), usb=()"),
    ("Cross-Origin-Opener-Policy", "same-origin"),
)


class SecurityHeadersMiddleware:
    """Adds security headers to every HTTP response of the API."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        path = scope.get("path", "")
        docs = path.startswith(("/docs", "/redoc"))
        hsts = is_production()

        async def send_with_headers(message):
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                for name, value in API_HEADERS:
                    headers.setdefault(name, value)
                if not docs:
                    # JSON never needs scripts, frames or plugins.
                    headers.setdefault("Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'")
                # Financial data must not sit in shared or browser caches.
                headers.setdefault("Cache-Control", "no-store")
                if hsts:
                    headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
            await send(message)

        await self.app(scope, receive, send_with_headers)


# ── Sign-in codes ───────────────────────────────────────────────────────────
MAX_OTP_ATTEMPTS = 5


def otp_digest(email: str, code: str) -> str:
    """Keyed hash of an emailed code: a database leak doesn't reveal live codes."""
    key = (get_jwt_secret_key() + ":otp").encode()
    return hmac.new(key, f"{(email or '').strip().lower()}:{(code or '').strip()}".encode(), hashlib.sha256).hexdigest()


class CodeRejected(HTTPException):
    """A wrong code. The attempt counter must be saved, so db.transaction commits."""
    commit_transaction = True


# ── Passwords ───────────────────────────────────────────────────────────────
COMMON_PASSWORDS = {
    "password", "password1", "password12", "password123", "password@123", "passw0rd", "p@ssw0rd", "p@ssword",
    "12345678", "123456789", "1234567890", "11111111", "00000000", "87654321", "12341234", "11223344",
    "qwerty123", "qwertyuiop", "1q2w3e4r", "1qaz2wsx", "abcd1234", "abc12345", "abcdefgh", "iloveyou",
    "welcome1", "welcome123", "admin123", "letmein1", "sunshine", "princess", "football", "baseball",
    "india123", "india@123", "bharat123", "finace123", "finance123", "money123", "changeme", "trustno1",
}
PWNED_URL = "https://api.pwnedpasswords.com/range/"


def pwned_check_enabled() -> bool:
    return _flag("FIN_AI_PWNED_CHECK", True)


def breach_count(password: str) -> int:
    """How often a password appears in known breaches (0 if unknown or the check is unavailable)."""
    if not pwned_check_enabled():
        return 0
    # SHA-1 is what the lookup service files breaches under, and only 5 of its 40 letters are sent.
    # It protects nothing here: saved passwords are bcrypt.
    digest = hashlib.sha1(password.encode("utf-8"), usedforsecurity=False).hexdigest().upper()
    prefix, suffix = digest[:5], digest[5:]
    try:
        response = httpx.get(PWNED_URL + prefix, timeout=3.0,
                             headers={"Add-Padding": "true", "User-Agent": "Finace-password-check"})
        response.raise_for_status()
    except httpx.HTTPError:
        logger.info("Breached-password check unavailable; skipped.")
        return 0
    for line in response.text.splitlines():
        found, _, count = line.partition(":")
        if found.strip() == suffix:
            try:
                return int(count.strip())
            except ValueError:
                return 1
    return 0


def password_problem(password: str, *, email: str = "", name: str = "") -> str | None:
    """A friendly reason the password is unsafe, or None."""
    lowered = (password or "").lower()
    simple = "".join(ch for ch in lowered if ch.isalnum())
    if lowered in COMMON_PASSWORDS or simple in COMMON_PASSWORDS:
        return "That password is one of the most common ones. Please choose something harder to guess."
    if len(set(lowered)) <= 2:
        return "That password repeats the same characters. Please choose something harder to guess."
    if simple and (simple in "0123456789012345678901234567890" or simple in "abcdefghijklmnopqrstuvwxyz"):
        return "That password is a simple sequence. Please choose something harder to guess."
    local = (email or "").split("@")[0].lower()
    if len(local) >= 4 and local in lowered:
        return "Your password shouldn't contain your email address."
    if len(local) >= 4 and re.sub(r"[^a-z0-9]", "", local) in simple and len(simple) - len(local) < 6:
        return "Your password shouldn't contain your email address."
    # First and last name joined, in either order, with a few digits: "ashaverma12".
    left = simple
    for part in sorted((re.sub(r"[^a-z0-9]", "", p) for p in (name or "").lower().split()), key=len, reverse=True):
        if len(part) >= 3:
            left = left.replace(part, "", 1)
    if len(left) < 5 and left != simple:
        return "Your password shouldn't be mostly your name."
    for part in (name or "").lower().split():
        if len(part) >= 4 and part in lowered and len(lowered) - len(part) < 4:
            return "Your password shouldn't be mostly your name."
    seen = breach_count(password)
    if seen:
        return ("That password has appeared in data breaches "
                f"({seen:,} times), so attackers try it first. Please choose a different one.")
    return None


# ── "Confirm it's you" (re-authentication) ──────────────────────────────────
REAUTH_COOKIE = "finace_reauth"
REAUTH_MINUTES = 10
REAUTH_HEADER = "X-Reauth-Required"
REAUTH_LIMIT = WindowLimiter("reauth", 8, 15 * 60, "Too many tries. Wait a few minutes and try again.")
REAUTH_CODE_LIMIT = WindowLimiter("reauth-code", 3, 15 * 60, "We've sent several codes already. Check your inbox or wait a few minutes.")


def _reauth_key() -> str:
    return get_jwt_secret_key() + ":reauth"


def grant_reauth(response: Response, user_id: int) -> None:
    now = int(time.time())
    token = jwt.encode({"sub": str(user_id), "typ": "reauth", "iat": now, "exp": now + REAUTH_MINUTES * 60},
                       _reauth_key(), algorithm="HS256")
    response.set_cookie(REAUTH_COOKIE, token, max_age=REAUTH_MINUTES * 60, path="/", httponly=True,
                        secure=sessions.cookie_secure(), samesite=sessions.cookie_samesite())


def has_recent_auth(request: Request | None, user_id: int) -> bool:
    token = request.cookies.get(REAUTH_COOKIE) if request is not None else None
    if not token:
        return False
    try:
        claims = jwt.decode(token, _reauth_key(), algorithms=["HS256"])
        return claims.get("typ") == "reauth" and int(claims["sub"]) == int(user_id)
    except (JWTError, KeyError, TypeError, ValueError):
        return False


def reauth_required() -> HTTPException:
    return HTTPException(403, detail="Please confirm it's you to continue.", headers={REAUTH_HEADER: "1"})


def _password_matches(user_id: int, password: str | None) -> bool:
    if not password:
        return False
    rows = db.execute("SELECT password_hash, auth_provider FROM users WHERE id=%s", (user_id,), fetch=True)
    if not rows or (rows[0].get("auth_provider") or "password") == "google":
        return False
    from .main import verify_password  # local import: main imports this module
    return verify_password(password, rows[0]["password_hash"])


def require_recent_auth(request: Request | None, user_id: int, password: str | None = None) -> None:
    """Pass if the user confirmed recently, or typed the right password with this request."""
    if has_recent_auth(request, user_id):
        return
    if password:
        REAUTH_LIMIT.hit(f"user:{user_id}")
        if _password_matches(user_id, password):
            return
        raise HTTPException(403, detail="That password is not correct.")
    raise reauth_required()


def recent_auth(request: Request, current_user: dict = Depends(get_current_user)) -> dict:
    """Route dependency: the signed-in user, who must have confirmed it's them recently."""
    require_recent_auth(request, current_user["id"])
    return current_user


class ReauthIn(BaseModel):
    password: str | None = Field(default=None, max_length=128)
    code: str | None = Field(default=None, max_length=12)


def _uses_google(user_id: int) -> bool:
    rows = db.execute("SELECT auth_provider FROM users WHERE id=%s", (user_id,), fetch=True)
    return bool(rows) and (rows[0].get("auth_provider") or "password") == "google"


@router.get("/auth/reauth")
def reauth_status(request: Request, current_user: dict = Depends(get_current_user)):
    return {"recent": has_recent_auth(request, current_user["id"]),
            "method": "code" if _uses_google(current_user["id"]) else "password",
            "minutes": REAUTH_MINUTES}


@router.post("/auth/reauth/code")
async def reauth_send_code(current_user: dict = Depends(get_current_user)):
    REAUTH_CODE_LIMIT.hit(f"user:{current_user['id']}")
    from . import main  # local import: main imports this module
    otp = main.gen_otp()
    await main.email_otp(current_user["email"], otp, (current_user.get("full_name") or "there").split()[0])
    async with db.async_transaction() as cursor:
        main._replace_active_otp(cursor, current_user["email"], otp)
    return {"sent": True}


@router.post("/auth/reauth")
def reauth(body: ReauthIn, request: Request, response: Response, current_user: dict = Depends(get_current_user)):
    REAUTH_LIMIT.hit(f"user:{current_user['id']}")
    if body.code:
        from . import main  # local import: main imports this module
        with db.transaction() as cursor:
            main._consume_otp(cursor, current_user["email"], body.code.strip(), purpose="reauth")
    elif not _password_matches(current_user["id"], body.password):
        log_event(current_user["id"], "reauth_failed", request)
        raise HTTPException(403, detail="That password is not correct.")
    grant_reauth(response, current_user["id"])
    log_event(current_user["id"], "reauth", request)
    return {"confirmed": True, "minutes": REAUTH_MINUTES}


# ── Bot check (Cloudflare Turnstile) ────────────────────────────────────────
TURNSTILE_VERIFY_URL = "https://challenges.cloudflare.com/turnstile/v0/siteverify"
HUMAN_COOKIE = "finace_human"
HUMAN_HOURS = 12


def turnstile_site_key() -> str:
    return os.getenv("FIN_AI_TURNSTILE_SITE_KEY", "").strip()


def turnstile_enabled() -> bool:
    return bool(os.getenv("FIN_AI_TURNSTILE_SECRET", "").strip() and turnstile_site_key())


async def verify_turnstile(token: str | None, ip: str | None) -> bool:
    if not token:
        return False
    data = {"secret": os.getenv("FIN_AI_TURNSTILE_SECRET", "").strip(), "response": token[:2048]}
    if ip:
        data["remoteip"] = ip
    try:
        async with httpx.AsyncClient(timeout=6.0) as client:
            reply = await client.post(TURNSTILE_VERIFY_URL, data=data)
        return bool(reply.json().get("success"))
    except (httpx.HTTPError, ValueError):
        logger.warning("Bot check could not be verified.")
        return False


async def require_human(token: str | None, request: Request) -> None:
    """Sign-up and password reset: a fresh bot-check token is needed when enabled."""
    if not turnstile_enabled():
        return
    if not await verify_turnstile(token, client_ip(request)):
        raise HTTPException(400, detail="Please complete the quick \"I'm human\" check and try again.")


def _human_key() -> str:
    return get_jwt_secret_key() + ":human"


def guest_is_human(request: Request) -> bool:
    if not turnstile_enabled():
        return True
    token = request.cookies.get(HUMAN_COOKIE)
    if not token:
        return False
    try:
        return jwt.decode(token, _human_key(), algorithms=["HS256"]).get("typ") == "human"
    except JWTError:
        return False


class HumanIn(BaseModel):
    token: str = Field(min_length=10, max_length=2048)


@router.post("/auth/human")
async def prove_human(body: HumanIn, request: Request, response: Response):
    if turnstile_enabled() and not await verify_turnstile(body.token, client_ip(request)):
        raise HTTPException(400, detail="The check didn't go through. Please try again.")
    now = int(time.time())
    token = jwt.encode({"typ": "human", "iat": now, "exp": now + HUMAN_HOURS * 3600}, _human_key(), algorithm="HS256")
    response.set_cookie(HUMAN_COOKIE, token, max_age=HUMAN_HOURS * 3600, path="/", httponly=True,
                        secure=sessions.cookie_secure(), samesite=sessions.cookie_samesite())
    return {"ok": True}


# ── Known devices and pending sign-ups ──────────────────────────────────────
DEVICE_COOKIE, SIGNUP_COOKIE = "finace_device", "finace_signup"
DEVICE_DAYS = 180


def _signed_cookie(response: Response | None, name: str, claims: dict, seconds: int) -> None:
    if response is None:
        return
    now = int(time.time())
    token = jwt.encode({**claims, "typ": name, "iat": now, "exp": now + seconds}, get_jwt_secret_key() + ":" + name, algorithm="HS256")
    response.set_cookie(name, token, max_age=seconds, path="/", httponly=True,
                        secure=sessions.cookie_secure(), samesite=sessions.cookie_samesite())


def _read_cookie(request: Request | None, name: str) -> dict | None:
    token = request.cookies.get(name) if request is not None else None
    if not token:
        return None
    try:
        claims = jwt.decode(token, get_jwt_secret_key() + ":" + name, algorithms=["HS256"])
    except JWTError:
        return None
    return claims if claims.get("typ") == name else None


def _keyed(*parts: str) -> str:
    return hmac.new(get_jwt_secret_key().encode(), "|".join(parts).encode(), hashlib.sha256).hexdigest()


def remember_device(response: Response | None, email: str) -> None:
    """Mark a browser that signed in, so strangers' wrong guesses can't lock its owner out."""
    _signed_cookie(response, DEVICE_COOKIE, {"acct": _keyed("device", email.casefold())}, DEVICE_DAYS * 86400)


def is_known_device(request: Request | None, email: str) -> bool:
    claims = _read_cookie(request, DEVICE_COOKIE)
    return bool(claims) and hmac.compare_digest(str(claims.get("acct")), _keyed("device", email.casefold()))


def remember_signup(response: Response | None, email: str, password_hash: str) -> None:
    _signed_cookie(response, SIGNUP_COOKIE, {"made": _keyed("signup", email.casefold(), password_hash)}, 24 * 3600)


def signup_matches(request: Request | None, email: str, password_hash: str | None) -> bool:
    """False only when this browser signed up with this address and someone else has signed up since."""
    claims = _read_cookie(request, SIGNUP_COOKIE)
    if not claims or not password_hash:
        return True
    return hmac.compare_digest(str(claims.get("made")), _keyed("signup", email.casefold(), password_hash))


# ── AI spending caps ────────────────────────────────────────────────────────
GUEST_DAILY_LIMIT = WindowLimiter(
    "chat-guest-day", max(1, _int("FIN_AI_GUEST_DAILY_MESSAGES", 40)), 24 * 3600,
    "You've reached today's guest limit. Sign in (it's free) to keep chatting.",
)
_budget = {"checked": 0.0, "used": 0, "alerted_day": ""}
_budget_lock = threading.Lock()


def daily_ai_token_limit() -> int:
    return max(0, _int("FIN_AI_DAILY_AI_TOKENS", 0))


def check_ai_budget() -> None:
    """Stop AI calls for the day once the whole service has used FIN_AI_DAILY_AI_TOKENS."""
    limit = daily_ai_token_limit()
    if limit <= 0:
        return
    now = time.time()
    with _budget_lock:
        if now - _budget["checked"] > 60:
            try:
                rows = db.execute(
                    "SELECT COALESCE(SUM(prompt_tokens + completion_tokens), 0) AS used FROM ai_usage "
                    "WHERE created_at >= UTC_DATE()", fetch=True)
                _budget["used"] = int(rows[0]["used"] or 0) if rows else 0
            except Exception:
                logger.warning("Could not read today's AI usage.")
            _budget["checked"] = now
        used = _budget["used"]
    if used >= limit:
        today = datetime.now(timezone.utc).date().isoformat()
        if _budget["alerted_day"] != today:
            _budget["alerted_day"] = today
            alert_admins("Finace AI daily limit reached",
                         [f"The service used {used:,} AI tokens today, over the limit of {limit:,}.",
                          "AI answers are paused until midnight UTC. Raise FIN_AI_DAILY_AI_TOKENS if this was real use."])
        raise HTTPException(503, detail="Finace's AI is resting for the day. Please try again tomorrow.")


# ── Security log, emails and alerts ─────────────────────────────────────────
SECURITY_EVENTS = (
    "login", "login_google", "login_2fa", "signup", "password_reset", "password_changed", "email_changed",
    "2fa_on", "2fa_off", "signed_out_others", "session_revoked", "session_reuse", "login_failed",
    "new_device", "reauth", "upi_changed", "data_export", "phone_linked", "phone_removed",
)


def client_ip(request: Request | None) -> str | None:
    return request.client.host if request is not None and request.client else None


def _device(request: Request | None) -> str:
    from .admin import device_label  # local import: admin imports auth
    return device_label(request.headers.get("user-agent") if request is not None else "")


def log_event(user_id: int | None, event: str, request: Request | None = None, detail: str = "") -> None:
    from .admin import record_event  # local import: admin imports auth
    parts = [p for p in (detail, _device(request) if request is not None else "", client_ip(request) or "") if p]
    record_event(user_id, event, " · ".join(parts)[:200] or None)


def purge_old_events() -> int:
    """Delete security/usage log rows older than the retention period (min. 180 days)."""
    days = max(180, _int("FIN_AI_LOG_RETENTION_DAYS", 365))
    try:
        return db.execute("DELETE FROM user_events WHERE created_at < NOW() - INTERVAL %s DAY", (days,)) or 0
    except Exception:
        logger.debug("event purge skipped", exc_info=True)
        return 0


def _mailer():
    try:
        from . import main  # local import: main imports this module
        return main.mailer
    except Exception:
        return None


def _send_async(recipients: list[str], subject: str, body: str) -> None:
    """Send an email without blocking the request (works from sync and async code)."""
    mailer = _mailer()
    if mailer is None or not recipients:
        logger.info("Security email not sent (mail is not configured): %s", subject)
        return
    from fastapi_mail import MessageSchema, MessageType

    async def send():
        await mailer.send_message(MessageSchema(subject=subject, recipients=recipients, body=body,
                                                subtype=MessageType.html))

    def run():
        try:
            asyncio.run(send())
        except Exception as exc:
            logger.warning("Security email failed (%s).", type(exc).__name__)

    threading.Thread(target=run, name="security-email", daemon=True).start()


def _email_html(name: str, heading: str, lines: list[str], footer: str) -> str:
    items = "".join(f'<p style="color:#444c5a;line-height:1.6;margin:0 0 12px">{html.escape(line)}</p>' for line in lines)
    return f"""
    <div style="font-family:Inter,Arial,sans-serif;max-width:480px;margin:auto;background:#f4f6fb;padding:28px;border-radius:16px">
      <div style="background:linear-gradient(135deg,#1f2530,#3a4352);border-radius:12px;padding:16px;text-align:center;margin-bottom:20px">
        <span style="font-size:1.3rem;font-weight:800;color:#fff">Finace</span>
      </div>
      <h2 style="color:#14181f;margin:0 0 14px">{html.escape(heading)}</h2>
      <p style="color:#444c5a;margin:0 0 12px">Hi {html.escape(name or 'there')},</p>
      {items}
      <p style="color:#8d96a5;font-size:.8rem;margin-top:18px">{html.escape(footer)}</p>
    </div>"""


NOTICES = {
    "failed_2fa": ("Your Finace password was used with a wrong code", "Password right, code wrong",
                   ["Someone entered your correct password but a wrong two-step code {detail} times in the last 15 minutes.",
                    "Latest try: {time} on {device} (network address {ip})."],
                   "If this wasn't you, your password is known to someone else: change it now from the sign-in page "
                   "(Forgot password) and check Profile > Security for devices you don't recognise."),
    "failed_logins": ("Someone tried to sign in to your Finace account", "Wrong password tried",
                      ["A wrong password was entered for your account {detail} times in the last 15 minutes.",
                       "Latest try: {time} on {device} (network address {ip})."],
                      "If this was you, there's nothing to do. If not, your account is still safe as long as the "
                      "password wasn't guessed: change it to one you don't use anywhere else and turn on two-step "
                      "sign-in in Profile > Security."),
    "passkey_added": ("A passkey was added to your Finace account", "New passkey",
                      ["The passkey \"{detail}\" was added at {time} on {device} (network address {ip}).",
                       "It opens your account with that device's fingerprint, face or PIN."],
                      "If this wasn't you, remove it in Profile > Security and change your password now."),
    "passkey_removed": ("A passkey was removed from your Finace account", "Passkey removed",
                        ["The passkey \"{detail}\" was removed at {time} on {device} (network address {ip})."],
                        "If this wasn't you, change your password now (Forgot password on the sign-in page)."),
    "phone_linked": ("A phone was linked to your Finace account", "Phone linked",
                     ["The Finace phone app on \"{detail}\" was linked to your account at {time}.",
                      "It can add the payments it reads from bank SMS and payment notifications, and show how much is left to spend. It can't read your transactions."],
                     "If this wasn't you, remove it in Profile > Phone app and change your password."),
    "new_device": ("New sign-in to your Finace account", "New sign-in",
                   ["Your account was just used to sign in on {device}.", "Time: {time}. Network address: {ip}."],
                   "If this wasn't you, change your password now and use Profile > Security > Sign out other devices."),
    "password_changed": ("Your Finace password was changed", "Password changed",
                         ["Your password was changed on {device} at {time}. Other devices were signed out."],
                         "If you didn't do this, reset your password from the sign-in page right away."),
    "password_reset": ("Your Finace password was reset", "Password reset",
                       ["Your password was reset at {time} and every device was signed out."],
                       "If you didn't do this, reset your password again and reply to this email."),
    "email_changed": ("Your Finace sign-in email was changed", "Sign-in email changed",
                      ["Your Finace account now signs in with {detail} (changed at {time} on {device})."],
                      "If you didn't do this, reply to this email at once so we can lock the account."),
    "2fa_off": ("Two-step sign-in was turned off", "Two-step sign-in is off",
                ["Two-step sign-in for your Finace account was turned off at {time} on {device}."],
                "If you didn't do this, change your password and turn two-step sign-in back on."),
    "2fa_on": ("Two-step sign-in is on", "Your account is safer",
               ["Two-step sign-in was turned on at {time}. Keep your recovery codes somewhere safe."],
               "If you didn't do this, change your password."),
    "session_reuse": ("We signed you out of Finace to keep you safe", "Possible stolen sign-in",
                      ["An old sign-in for your account was used again, which can mean someone copied it.",
                       "We ended those sessions at {time}. Sign in again, and change your password if anything looks wrong."],
                      "Finace will never ask for your password, OTP or UPI PIN by phone or chat."),
    "upi_changed": ("Your UPI ID in Finace was changed", "UPI ID changed",
                    ["The UPI ID that friends pay you with in Split was changed to {detail} at {time} on {device}."],
                    "If you didn't do this, change it back and change your password."),
}


def notify(user_id: int, kind: str, request: Request | None = None, detail: str = "",
           to_email: str | None = None) -> None:
    """Email the user about a security-relevant change (never blocks, never fails the request)."""
    template = NOTICES.get(kind)
    if template is None:
        return
    try:
        rows = db.execute("SELECT email, full_name FROM users WHERE id=%s", (user_id,), fetch=True)
    except Exception:
        rows = []
    if not rows and not to_email:
        return
    row = rows[0] if rows else {}
    subject, heading, lines, footer = template
    values = {"device": _device(request), "ip": client_ip(request) or "unknown",
              "time": datetime.now(timezone.utc).strftime("%d %b %Y, %H:%M UTC"), "detail": detail}
    body = _email_html((row.get("full_name") or "").split(" ")[0], heading,
                       [line.format(**values) for line in lines], footer)
    _send_async([to_email or row.get("email")], subject, body)


def admin_emails_from_env() -> list[str]:
    return [e.strip().lower() for e in os.getenv("FIN_AI_ADMIN_EMAILS", "").split(",") if e.strip()]


def admin_emails() -> list[str]:
    emails = set(admin_emails_from_env())
    try:
        emails.update(r["email"] for r in (db.execute("SELECT email FROM users WHERE is_admin=1", fetch=True) or []))
    except Exception:
        pass
    return sorted(emails)


def alert_admins(subject: str, lines: list[str]) -> None:
    logger.warning("Security alert: %s | %s", subject, " ".join(lines))
    _send_async(admin_emails(), "[Finace security] " + subject,
                _email_html("team", subject, lines, "Sent automatically by the Finace API."))


_spike = {"checked": 0.0, "alerted": 0.0}


def check_failed_login_spike() -> None:
    """Email admins (at most hourly) when failed sign-ins pile up across the service."""
    now = time.time()
    if now - _spike["checked"] < 60:
        return
    _spike["checked"] = now
    threshold = max(5, _int("FIN_AI_ALERT_FAILED_LOGINS", 50))
    try:
        rows = db.execute("SELECT COUNT(*) AS n FROM user_events WHERE event='login_failed' "
                          "AND created_at >= NOW() - INTERVAL 15 MINUTE", fetch=True)
        count = int(rows[0]["n"]) if rows else 0
    except Exception:
        return
    if count >= threshold and now - _spike["alerted"] > 3600:
        _spike["alerted"] = now
        alert_admins("Many failed sign-ins",
                     [f"{count} failed sign-ins in the last 15 minutes (alert level: {threshold}).",
                      "This can be password guessing. Check the admin dashboard's Security panel and the server logs."])


FAILED_LOGIN_ALERT_AT = 3          # wrong passwords within 15 minutes before the owner is emailed
FAILED_LOGIN_ALERT_EVERY = 60      # minutes between two such emails for one account


# failed event -> (event logged when the owner is emailed, email template)
_FAILED_ALERTS = {"login_failed": ("failed_login_alert", "failed_logins"),
                  "2fa_failed": ("failed_2fa_alert", "failed_2fa")}


def check_failed_logins_for_user(user_id: int, request: Request | None, event: str = "login_failed") -> bool:
    """Email the account owner when sign-in failed several times (wrong password, or right
    password with a wrong two-step code). At most one email per kind per hour. True if emailed."""
    alert_event, template = _FAILED_ALERTS[event]
    threshold = max(1, _int("FIN_AI_ALERT_USER_FAILED_LOGINS", FAILED_LOGIN_ALERT_AT))
    try:
        rows = db.execute(
            "SELECT SUM(event=%s AND created_at >= NOW() - INTERVAL 15 MINUTE) AS failed, "
            "SUM(event=%s) AS alerted "
            "FROM user_events WHERE user_id=%s AND event IN (%s,%s) "
            "AND created_at >= NOW() - INTERVAL %s MINUTE",
            (event, alert_event, user_id, event, alert_event, max(15, FAILED_LOGIN_ALERT_EVERY)), fetch=True)
    except Exception:
        logger.debug("failed-login check skipped", exc_info=True)
        return False
    row = rows[0] if rows else {}
    failed, alerted = int(row.get("failed") or 0), int(row.get("alerted") or 0)
    if failed < threshold or alerted:
        return False
    log_event(user_id, alert_event, request, detail=f"{failed} tries")
    notify(user_id, template, request, detail=str(failed))
    return True


def record_failed_2fa(user_id: int, request: Request) -> None:
    log_event(user_id, "2fa_failed", request)
    check_failed_logins_for_user(user_id, request, "2fa_failed")


def record_failed_login(user_id: int | None, request: Request) -> None:
    log_event(user_id, "login_failed", request)
    if user_id is not None:
        check_failed_logins_for_user(user_id, request)
    check_failed_login_spike()


def on_session_reuse(user_id: int) -> None:
    """A rotated refresh token came back: tell the user and the team."""
    log_event(user_id, "session_reuse")
    notify(user_id, "session_reuse")
    alert_admins("Stolen session suspected", [f"A reused sign-in token was detected for user #{user_id}. Their sessions were ended."])


def is_new_device(user_id: int, user_agent: str | None) -> bool:
    """True when the account has signed in before, but never from this kind of device."""
    from .admin import device_label  # local import: admin imports auth
    try:
        rows = db.execute("SELECT DISTINCT user_agent FROM refresh_tokens WHERE user_id=%s "
                          "AND created_at >= UTC_TIMESTAMP() - INTERVAL 180 DAY LIMIT 200", (user_id,), fetch=True) or []
    except Exception:
        return False
    if not rows:
        return False
    label = device_label(user_agent or "")
    return all(device_label(r.get("user_agent") or "") != label for r in rows)


def after_sign_in(user_id: int, request: Request, event: str) -> None:
    """Log the sign-in and email the user when it comes from a new kind of device."""
    new_device = is_new_device(user_id, request.headers.get("user-agent"))
    log_event(user_id, event, request)
    if new_device:
        log_event(user_id, "new_device", request)
        notify(user_id, "new_device", request)


# ── Security checkup (Profile) ──────────────────────────────────────────────
@router.get("/auth/security-checkup")
def security_checkup(current_user: dict = Depends(get_current_user)):
    import json
    user_id = current_user["id"]
    rows = db.execute("SELECT totp_enabled, totp_recovery, auth_provider, upi_id FROM users WHERE id=%s",
                      (user_id,), fetch=True) or [{}]
    row = rows[0]
    try:
        codes_left = len(json.loads(row.get("totp_recovery") or "[]"))
    except ValueError:
        codes_left = 0
    devices = db.execute(
        "SELECT COUNT(DISTINCT family_id) AS n FROM refresh_tokens WHERE user_id=%s AND revoked_at IS NULL "
        "AND expires_at > UTC_TIMESTAMP()", (user_id,), fetch=True) or [{"n": 0}]
    recent = db.execute(
        "SELECT event, COUNT(*) AS n FROM user_events WHERE user_id=%s AND event IN ('login_failed','2fa_failed','session_reuse') "
        "AND created_at >= NOW() - INTERVAL 30 DAY GROUP BY event", (user_id,), fetch=True) or []
    counts = {r["event"]: int(r["n"]) for r in recent}
    two_factor = bool(row.get("totp_enabled"))
    device_count = int(devices[0]["n"] or 0)
    items = [
        {"id": "email", "ok": True, "title": "Email verified", "text": "Codes and alerts reach your inbox."},
        {"id": "2fa", "ok": two_factor, "title": "Two-step sign-in",
         "text": "On: a code from your phone is needed to sign in." if two_factor
         else "Turn it on so a stolen password alone can't open your account."},
        {"id": "recovery", "ok": two_factor and codes_left >= 3, "title": "Recovery codes",
         "text": f"{codes_left} codes left for when your phone isn't with you." if two_factor
         else "You'll get 8 backup codes when you turn on two-step sign-in."},
        {"id": "devices", "ok": device_count <= 3, "title": "Signed-in devices",
         "text": f"{device_count} device{'s' if device_count != 1 else ''} signed in."
         + ("" if device_count <= 3 else " Sign out the ones you don't use.")},
        {"id": "activity", "ok": not counts.get("session_reuse") and counts.get("login_failed", 0) < 5
         and counts.get("2fa_failed", 0) < 3,
         "title": "Recent activity",
         "text": "Nothing unusual in the last 30 days." if not counts else
         f"{counts.get('login_failed', 0)} wrong-password tries"
         + (f", {counts['2fa_failed']} wrong two-step codes" if counts.get("2fa_failed") else "")
         + (" and a blocked stolen sign-in" if counts.get("session_reuse") else "") + " in the last 30 days."},
    ]
    return {"score": sum(1 for i in items if i["ok"]), "total": len(items), "items": items}

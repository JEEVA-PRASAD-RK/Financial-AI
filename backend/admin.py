"""Product metrics for the team, and sign-in activity for each user.

* record_event / record_activity: a light usage log (which features are
  used, which days each person is active). No transaction data is stored.
* GET /admin/metrics: active users, sign-ups, rolling retention by sign-up
  week, feature usage and AI spend. Only for admins: users.is_admin = 1 or
  an e-mail listed in FIN_AI_ADMIN_EMAILS.
* GET /auth/sessions: the user's signed-in devices and recent security
  events, with "sign out this device" and "sign out everywhere else".
"""

from __future__ import annotations

import hashlib
import logging
import os
import re
from datetime import date, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel

from . import db, sessions
from .auth import get_current_user

logger = logging.getLogger(__name__)
router = APIRouter()

SECURITY_EVENTS = ("login", "login_google", "login_2fa", "signup", "password_reset", "password_changed",
                   "email_changed", "2fa_on", "2fa_off", "signed_out_others", "session_revoked", "session_reuse",
                   "login_failed", "2fa_failed", "failed_login_alert", "failed_2fa_alert", "new_device", "upi_changed",
                   "data_export", "phone_linked", "phone_removed", "login_passkey", "passkey_added", "passkey_removed")
# Not product usage: kept out of the "features used" table.
NOT_FEATURES = SECURITY_EVENTS + ("reauth", "reauth_failed", "admin_view")
_active_seen: set[tuple[int, str]] = set()


def record_event(user_id: int | None, event: str, meta: str | None = None) -> None:
    try:
        db.execute("INSERT INTO user_events (user_id, event, meta) VALUES (%s,%s,%s)",
                   (user_id, event[:40], (meta or None) and str(meta)[:200]))
    except Exception:
        logger.debug("event %s not recorded", event, exc_info=True)


def record_activity(user_id: int) -> None:
    """Mark today as an active day for this user (once per process per day)."""
    key = (user_id, date.today().isoformat())
    if key in _active_seen:
        return
    try:
        db.execute("INSERT IGNORE INTO user_activity (user_id, day) VALUES (%s, CURDATE())", (user_id,))
        if len(_active_seen) > 50_000:
            _active_seen.clear()
        _active_seen.add(key)
    except Exception:
        logger.debug("activity not recorded", exc_info=True)


# ── Admin metrics ───────────────────────────────────────────────────────────
def is_admin(user: dict) -> bool:
    listed = {e.strip().lower() for e in os.getenv("FIN_AI_ADMIN_EMAILS", "").split(",") if e.strip()}
    if (user.get("email") or "").lower() in listed:
        return True
    rows = db.execute("SELECT is_admin FROM users WHERE id=%s", (user["id"],), fetch=True)
    return bool(rows and rows[0]["is_admin"])


def admin_needs_two_factor() -> bool:
    """Admins see data about every user, so a password alone is not enough (on by default)."""
    return os.getenv("FIN_AI_ADMIN_REQUIRE_2FA", "true").strip().lower() not in {"0", "false", "no", "off"}


def require_admin(request: Request, current_user: dict = Depends(get_current_user)) -> dict:
    if not is_admin(current_user):
        raise HTTPException(403, detail="This page is for the Finace team.")
    if admin_needs_two_factor():
        rows = db.execute("SELECT totp_enabled FROM users WHERE id=%s", (current_user["id"],), fetch=True)
        if not (rows and rows[0]["totp_enabled"]):
            raise HTTPException(403, detail="Turn on two-step sign-in (Profile > Security) to open the team dashboard.")
    # Audit trail: who looked at the team data, when, from where.
    ip = request.client.host if request.client else ""
    record_event(current_user["id"], "admin_view", f"{request.url.path} · {device_label(request.headers.get('user-agent'))} · {ip}")
    return current_user


def _count(sql: str, params=()) -> int:
    rows = db.execute(sql, params, fetch=True) or [{"n": 0}]
    return int(list(rows[0].values())[0] or 0)


def metrics(days: int = 30, today: date | None = None) -> dict:
    today = today or date.today()
    since = today - timedelta(days=days - 1)
    daily_active = {r["day"].isoformat(): r["n"] for r in (db.execute(
        "SELECT day, COUNT(*) AS n FROM user_activity WHERE day >= %s GROUP BY day", (since,), fetch=True) or [])}
    signups = {r["d"].isoformat(): r["n"] for r in (db.execute(
        "SELECT DATE(created_at) AS d, COUNT(*) AS n FROM users WHERE is_verified=1 AND created_at >= %s GROUP BY DATE(created_at)",
        (since,), fetch=True) or [])}
    series = []
    for i in range(days):
        d = (since + timedelta(days=i)).isoformat()
        series.append({"date": d, "active": daily_active.get(d, 0), "signups": signups.get(d, 0)})

    # Rolling retention: of the people who signed up in a week, how many came
    # back on day N or later (small user bases make exact-day numbers noisy).
    cohorts = []
    week_start = today - timedelta(days=today.weekday())
    for w in range(8, 0, -1):
        start = week_start - timedelta(weeks=w)
        end = start + timedelta(days=6)
        users = db.execute("SELECT id, DATE(created_at) AS d FROM users WHERE is_verified=1 AND DATE(created_at) BETWEEN %s AND %s",
                           (start, end), fetch=True) or []
        if not users:
            cohorts.append({"week": start.isoformat(), "users": 0, "d1": None, "d7": None, "d30": None})
            continue
        row = {"week": start.isoformat(), "users": len(users)}
        for n in (1, 7, 30):
            eligible = [u for u in users if u["d"] + timedelta(days=n) <= today]
            if not eligible:
                row[f"d{n}"] = None
                continue
            back = 0
            for u in eligible:
                back += 1 if _count("SELECT COUNT(*) AS n FROM user_activity WHERE user_id=%s AND day >= %s",
                                    (u["id"], u["d"] + timedelta(days=n))) else 0
            row[f"d{n}"] = round(back / len(eligible) * 100)
        cohorts.append(row)

    features = db.execute(
        "SELECT event, COUNT(*) AS uses, COUNT(DISTINCT user_id) AS people FROM user_events "
        "WHERE created_at >= %s AND event NOT IN (" + ",".join(["%s"] * len(NOT_FEATURES)) + ") "
        "GROUP BY event ORDER BY uses DESC LIMIT 30", (since, *NOT_FEATURES), fetch=True) or []
    cost_per_million = float(os.getenv("FIN_AI_COST_PER_MILLION_TOKENS_INR", "40"))
    ai_total = _count("SELECT COALESCE(SUM(prompt_tokens + completion_tokens), 0) AS n FROM ai_usage WHERE created_at >= %s", (since,))
    ai_users = db.execute(
        "SELECT a.user_id, COALESCE(SUM(a.prompt_tokens + a.completion_tokens), 0) AS tokens, COUNT(*) AS calls "
        "FROM ai_usage a WHERE a.created_at >= %s AND a.user_id IS NOT NULL GROUP BY a.user_id ORDER BY tokens DESC LIMIT 10",
        (since,), fetch=True) or []
    ai_people = _count("SELECT COUNT(DISTINCT user_id) AS n FROM ai_usage WHERE created_at >= %s AND user_id IS NOT NULL", (since,))
    return {
        "days": days,
        "totals": {
            "users": _count("SELECT COUNT(*) AS n FROM users WHERE is_verified=1"),
            "dau": daily_active.get(today.isoformat(), 0),
            "wau": _count("SELECT COUNT(DISTINCT user_id) AS n FROM user_activity WHERE day > %s", (today - timedelta(days=7),)),
            "mau": _count("SELECT COUNT(DISTINCT user_id) AS n FROM user_activity WHERE day > %s", (today - timedelta(days=30),)),
            "signups": sum(signups.values()),
            "push_subscribers": _count("SELECT COUNT(DISTINCT user_id) AS n FROM push_subscriptions"),
        },
        "series": series,
        "cohorts": cohorts,
        "features": [{"event": f["event"], "uses": int(f["uses"]), "people": int(f["people"])} for f in features],
        "ai": {
            "tokens": ai_total,
            "cost_inr": round(ai_total / 1e6 * cost_per_million, 2),
            "per_active_user_inr": round(ai_total / 1e6 * cost_per_million / max(1, ai_people), 2),
            "top_users": [{"user": f"user #{r['user_id']}", "tokens": int(r["tokens"]), "calls": int(r["calls"]),
                           "cost_inr": round(int(r["tokens"]) / 1e6 * cost_per_million, 2)} for r in ai_users],
        },
    }


def security_overview(days: int = 7) -> dict:
    """Counts of security events and the latest notable ones, for the team dashboard."""
    since = datetime.now() - timedelta(days=days)  # user_events.created_at is MySQL server time
    watched = ("login_failed", "2fa_failed", "session_reuse", "password_reset", "password_changed", "email_changed", "2fa_off",
               "new_device", "upi_changed", "data_export", "reauth_failed")
    counts = {r["event"]: int(r["n"]) for r in (db.execute(
        "SELECT event, COUNT(*) AS n FROM user_events WHERE created_at >= %s AND event IN ("
        + ",".join(["%s"] * len(watched)) + ") GROUP BY event", (since, *watched), fetch=True) or [])}
    recent = db.execute(
        "SELECT user_id, event, meta, created_at FROM user_events WHERE event IN ('session_reuse','2fa_off','email_changed','admin_view','upi_changed','data_export') "
        "ORDER BY id DESC LIMIT 25", fetch=True) or []
    top_failed = db.execute(
        "SELECT SUBSTRING_INDEX(meta, ' · ', -1) AS ip, COUNT(*) AS n FROM user_events WHERE event='login_failed' "
        "AND created_at >= %s GROUP BY ip ORDER BY n DESC LIMIT 5", (since,), fetch=True) or []
    return {
        "days": days,
        "counts": {k: counts.get(k, 0) for k in watched},
        "recent": [{"user": f"user #{r['user_id']}" if r["user_id"] else "unknown", "event": r["event"],
                    "detail": r["meta"] or "", "at": r["created_at"].isoformat()} for r in recent],
        "failed_by_ip": [{"ip": r["ip"] or "unknown", "count": int(r["n"])} for r in top_failed],
    }


@router.get("/admin/metrics")
def admin_metrics(days: int = Query(30, ge=7, le=90), _: dict = Depends(require_admin)):
    data = metrics(days)
    try:
        data["security"] = security_overview()
    except Exception:
        logger.warning("Security overview unavailable.", exc_info=True)
    try:
        from . import jobs, statement_jobs
        data["statements"] = statement_jobs.reading_stats(days)
        data["jobs"] = {"mode": jobs.mode(), "running": jobs.running() if jobs.mode() == "separate" else True}
    except Exception:
        logger.warning("Statement counts unavailable.", exc_info=True)
    return data


@router.get("/admin/me")
def admin_me(current_user: dict = Depends(get_current_user)):
    return {"admin": is_admin(current_user)}


# ── Signed-in devices ───────────────────────────────────────────────────────
def device_label(user_agent: str | None) -> str:
    ua = user_agent or ""
    browser = ("Edge" if "Edg/" in ua else "Chrome" if "Chrome/" in ua and "Chromium" not in ua else
               "Firefox" if "Firefox/" in ua else "Safari" if "Safari/" in ua else "Browser")
    system = ("Android" if "Android" in ua else "iPhone" if "iPhone" in ua else "iPad" if "iPad" in ua else
              "Windows" if "Windows" in ua else "Mac" if "Mac OS" in ua else "Linux" if "Linux" in ua else "")
    return f"{browser} on {system}" if system else browser


def _current_family(request: Request) -> str | None:
    raw = request.cookies.get(sessions.REFRESH_COOKIE)
    if not raw:
        return None
    rows = db.execute("SELECT family_id FROM refresh_tokens WHERE token_hash=%s",
                      (hashlib.sha256(raw.encode()).hexdigest(),), fetch=True)
    return rows[0]["family_id"] if rows else None


@router.get("/auth/sessions")
def list_sessions(request: Request, current_user: dict = Depends(get_current_user)):
    rows = db.execute(
        "SELECT family_id, MIN(created_at) AS started, MAX(created_at) AS last_active, "
        "SUBSTRING_INDEX(GROUP_CONCAT(user_agent ORDER BY created_at DESC SEPARATOR '\\n'), '\\n', 1) AS ua "
        "FROM refresh_tokens WHERE user_id=%s AND revoked_at IS NULL AND expires_at > UTC_TIMESTAMP() "
        "GROUP BY family_id ORDER BY last_active DESC LIMIT 20",
        (current_user["id"],), fetch=True) or []
    current = _current_family(request)
    events = db.execute(
        "SELECT event, created_at FROM user_events WHERE user_id=%s AND event IN (" + ",".join(["%s"] * len(SECURITY_EVENTS)) + ") "
        "ORDER BY id DESC LIMIT 15", (current_user["id"], *SECURITY_EVENTS), fetch=True) or []
    return {
        "sessions": [{"id": r["family_id"], "device": device_label(r["ua"]), "current": r["family_id"] == current,
                      "started": r["started"].isoformat() if r["started"] else None,
                      "last_active": r["last_active"].isoformat() if r["last_active"] else None} for r in rows],
        "events": [{"event": e["event"], "at": e["created_at"].isoformat()} for e in events],
    }


def _hash_ok(value: str) -> bool:
    return bool(re.fullmatch(r"[A-Za-z0-9_-]{8,64}", value or ""))


@router.post("/auth/sessions/{family_id}/revoke")
def revoke_session(family_id: str, current_user: dict = Depends(get_current_user)):
    if not _hash_ok(family_id):
        raise HTTPException(400, detail="Unknown session.")
    db.execute("UPDATE refresh_tokens SET revoked_at=UTC_TIMESTAMP() WHERE user_id=%s AND family_id=%s AND revoked_at IS NULL",
               (current_user["id"], family_id))
    record_event(current_user["id"], "session_revoked")
    return {"revoked": True}


@router.post("/auth/sessions/revoke-others")
def revoke_others(request: Request, current_user: dict = Depends(get_current_user)):
    current = _current_family(request)
    db.execute("UPDATE refresh_tokens SET revoked_at=UTC_TIMESTAMP() WHERE user_id=%s AND revoked_at IS NULL"
               + (" AND family_id<>%s" if current else ""),
               (current_user["id"], current) if current else (current_user["id"],))
    record_event(current_user["id"], "signed_out_others")
    return {"revoked": True, "note": "Other devices are signed out within 30 minutes, when their current sign-in expires."}

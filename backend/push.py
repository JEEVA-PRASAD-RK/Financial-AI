"""Phone and desktop notifications (Web Push).

Setup: generate a key pair once and put it in backend/.env:
    python -m backend.push keys
which prints FIN_AI_VAPID_PUBLIC_KEY / FIN_AI_VAPID_PRIVATE_KEY lines.
FIN_AI_VAPID_SUBJECT should be a contact, e.g. mailto:support@yourdomain.

What gets sent (at most 3 a day, between 9:00 and 21:00 server time, each
only once): a budget at 100% or 80%, a free trial about to end, a
subscription that costs more, bills due tomorrow, card payments due in 3 days
and tomorrow, challenges ending tomorrow, a paused streak (weekly), Wrapped
ready (start of month), advance-tax dates (if switched on), and, right away,
household challenge invitations and a budget that a new payment has just used up.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import sys
from datetime import date, datetime, timedelta
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from . import db
from .auth import get_current_user
from .rupees import inr

logger = logging.getLogger(__name__)
router = APIRouter()
DAILY_CAP = 3


def public_key() -> str:
    return os.getenv("FIN_AI_VAPID_PUBLIC_KEY", "").strip()


def configured() -> bool:
    return bool(public_key() and os.getenv("FIN_AI_VAPID_PRIVATE_KEY", "").strip())


def generate_keys() -> tuple[str, str]:
    from cryptography.hazmat.primitives import serialization
    from py_vapid import Vapid, b64urlencode

    v = Vapid()
    v.generate_keys()
    private = b64urlencode(v.private_key.private_numbers().private_value.to_bytes(32, "big"))
    public = b64urlencode(v.public_key.public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint))
    return public, private


# ── Sending ─────────────────────────────────────────────────────────────────
def send_to_user(user_id: int, title: str, body: str, url: str = "Home.html", tag: str = "finace",
                 key: str | None = None) -> int:
    """Send to every device the user subscribed. With ``key``, only once ever. Returns devices reached."""
    if not configured():
        return 0
    if key:
        try:
            db.execute("INSERT INTO push_log (user_id, push_key) VALUES (%s,%s)", (user_id, key[:120]))
        except Exception:
            return 0  # already sent
    subs = db.execute("SELECT id, endpoint, p256dh, auth FROM push_subscriptions WHERE user_id=%s", (user_id,), fetch=True) or []
    if not subs:
        return 0
    from pywebpush import WebPushException, webpush

    payload = json.dumps({"title": title[:80], "body": body[:180], "url": url, "tag": tag})
    reached = 0
    for s in subs:
        if not allowed_endpoint(s["endpoint"]):
            continue
        try:
            webpush(subscription_info={"endpoint": s["endpoint"], "keys": {"p256dh": s["p256dh"], "auth": s["auth"]}},
                    data=payload, vapid_private_key=os.getenv("FIN_AI_VAPID_PRIVATE_KEY", "").strip(),
                    vapid_claims={"sub": os.getenv("FIN_AI_VAPID_SUBJECT", "mailto:support@finace.app")}, ttl=12 * 3600)
            reached += 1
        except WebPushException as exc:
            status = getattr(exc.response, "status_code", None)
            if status in (404, 410):  # the browser dropped this subscription
                db.execute("DELETE FROM push_subscriptions WHERE id=%s", (s["id"],))
            else:
                logger.warning("Push failed (%s).", status)
        except Exception as exc:
            logger.warning("Push failed (%s).", type(exc).__name__)
    return reached


def notify_users(user_ids: list[int], title: str, body: str, url: str, key: str) -> None:
    for uid in user_ids:
        try:
            send_to_user(uid, title, body, url, key=f"{key}:{uid}")
        except Exception:
            logger.debug("push to %s skipped", uid, exc_info=True)


# ── What's worth a notification today ───────────────────────────────────────
def candidates(user_id: int, today: date) -> list[dict]:
    from . import engage, insights, spend, tax, tools
    budgets = spend.budget_alerts(user_id, today)
    # First come, first served (3 a day), so what costs money soonest comes first.
    out: list[dict] = [a for a in budgets if a["step"] == 100] + spend.subscription_alerts(user_id, today)
    for b in insights.recurring_bills(user_id, today):
        if b["days_left"] == 1:
            out.append({"key": f"bill:{b['key'][:40]}:{b['next_date']}", "title": f"{b['name']} renews tomorrow",
                        "body": f"About {inr(b['amount'])}. Keep it in the account, or cancel first if you don't use it.",
                        "url": "dashboard.html"})
    for c in tools.cards(user_id, today):
        if not c["paid"] and c["days_left"] in (3, 1) and c["current_due"] > 0:
            out.append({"key": f"card:{c['id']}:{c['cycle']}:{c['days_left']}",
                        "title": f"{c['name']} bill due {'tomorrow' if c['days_left'] == 1 else 'in 3 days'}",
                        "body": f"Pay {inr(c['current_due'])} in full to avoid about {inr(c['interest_if_min'])} interest.",
                        "url": "cards.html"})
    for c in engage.challenges(user_id, today)["active"]:
        if c["end_date"] == (today + timedelta(days=1)).isoformat():
            out.append({"key": f"ch_end:{c['id']}", "title": "Last day tomorrow", "body": f"{c['title']}. {c['note']}.",
                        "url": "challenges.html"})
    out += [a for a in budgets if a["step"] != 100]
    s = engage.streak(user_id, today)
    if s.get("has_data") and s["current"] >= 3 and s.get("lag_days", 0) >= 4:
        week = today.isocalendar()
        out.append({"key": f"streak_paused:{week[0]}-{week[1]}", "title": f"Your {s['current']}-day streak is waiting",
                    "body": "Paste today's bank SMS or add a statement to keep it moving.", "url": "transactions.html"})
    if today.day <= 3:
        prev = (today.replace(day=1) - timedelta(days=1)).strftime("%Y-%m")
        if s.get("has_data") and s.get("as_of", "") >= f"{prev}-28":
            out.append({"key": f"wrapped:{prev}", "title": "Your Finace Wrapped is ready ✨",
                        "body": "Your month in a picture. Percentages only, safe to share.", "url": "wrapped.html"})
    rows = db.execute("SELECT advance_tax_reminders FROM user_settings WHERE user_id=%s", (user_id,), fetch=True)
    if rows and rows[0]["advance_tax_reminders"]:
        adv = tax.advance_tax(today)
        if adv["next"] and adv["days_to_next"] in (7, 1):
            out.append({"key": f"tax:{adv['next']['date']}:{adv['days_to_next']}", "title": "Advance tax due soon",
                        "body": f"Pay {adv['next']['cumulative_pct']}% of this year's tax by {adv['next']['date']}.",
                        "url": "tax.html"})
    return out


def _room_today(user_id: int) -> int:
    rows = db.execute("SELECT COUNT(*) AS n FROM push_log WHERE user_id=%s AND DATE(sent_at)=CURDATE()", (user_id,), fetch=True)
    return DAILY_CAP - int((rows[0]["n"] if rows else 0) or 0)


def after_new_payment(user_id: int) -> int:
    """Right after a payment is saved: say so if it used up a budget (or 80% of one)."""
    if not configured():
        return 0
    from . import spend
    try:
        if not db.execute("SELECT id FROM push_subscriptions WHERE user_id=%s LIMIT 1", (user_id,), fetch=True):
            return 0
        sent, room = 0, _room_today(user_id)
        for a in sorted(spend.budget_alerts(user_id), key=lambda a: -a["step"]):
            if sent >= room:
                break
            if send_to_user(user_id, a["title"], a["body"], a["url"], tag="budget", key=a["key"]):
                sent += 1
        return sent
    except Exception:
        logger.warning("Budget alert skipped.", exc_info=True)
        return 0


def run_once(today: date | None = None) -> int:
    today = today or date.today()
    with db.connection() as conn:
        cur = conn.cursor(dictionary=True)
        cur.execute("SELECT GET_LOCK('finace_push_run', 0) AS got")
        if not (cur.fetchone() or {}).get("got"):
            return 0
        try:
            cur.execute("SELECT DISTINCT user_id FROM push_subscriptions")
            users = [r["user_id"] for r in cur.fetchall()]
        finally:
            cur.execute("SELECT RELEASE_LOCK('finace_push_run')")
            cur.fetchall()
    sent = 0
    for uid in users:
        try:
            room = _room_today(uid)
            for c in candidates(uid, today):
                if room <= 0:
                    break
                if send_to_user(uid, c["title"], c["body"], c["url"], tag=c["key"].split(":")[0], key=c["key"]):
                    sent += 1
                    room -= 1
        except Exception:
            logger.exception("Push run failed for a user.")
    return sent


async def push_loop(stop: asyncio.Event) -> None:
    while not stop.is_set():
        try:
            if configured() and 9 <= datetime.now().hour < 21:
                sent = await run_in_threadpool(run_once)
                if sent:
                    logger.info("Sent %s push notification(s).", sent)
        except Exception:
            logger.exception("Push loop failed.")
        try:
            await asyncio.wait_for(stop.wait(), timeout=1800)
        except asyncio.TimeoutError:
            pass


# ── Routes ──────────────────────────────────────────────────────────────────
class Keys(BaseModel):
    p256dh: str = Field(min_length=20, max_length=255)
    auth: str = Field(min_length=8, max_length=255)


class SubscriptionIn(BaseModel):
    endpoint: str = Field(min_length=20, max_length=2000, pattern=r"^https://")
    keys: Keys


# Browsers hand out addresses at these push services only. Anything else could
# point our server at a machine on its own network.
PUSH_HOSTS = ("fcm.googleapis.com", "android.googleapis.com", "jmt17.google.com", "push.services.mozilla.com",
              "push.apple.com", "notify.windows.com")


def allowed_endpoint(url: str) -> bool:
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        return False
    host = (parts.hostname or "").lower()
    return (parts.scheme == "https" and port in (None, 443) and not parts.username and not parts.password
            and any(host == h or host.endswith("." + h) for h in PUSH_HOSTS))


class EndpointIn(BaseModel):
    endpoint: str = Field(min_length=20, max_length=2000)


@router.get("/push/key")
def get_key():
    return {"public_key": public_key() or None, "configured": configured()}


@router.get("/push/status")
def status(current_user: dict = Depends(get_current_user)):
    n = db.execute("SELECT COUNT(*) AS n FROM push_subscriptions WHERE user_id=%s", (current_user["id"],), fetch=True)
    return {"devices": n[0]["n"] if n else 0, "configured": configured()}


@router.post("/push/subscribe")
def subscribe(body: SubscriptionIn, current_user: dict = Depends(get_current_user)):
    if not configured():
        raise HTTPException(503, detail="Notifications aren't set up on the server yet.")
    if not allowed_endpoint(body.endpoint):
        raise HTTPException(400, detail="This browser's notification service isn't supported.")
    h = hashlib.sha256(body.endpoint.encode()).hexdigest()
    db.execute("INSERT INTO push_subscriptions (user_id, endpoint_hash, endpoint, p256dh, auth) VALUES (%s,%s,%s,%s,%s) "
               "ON DUPLICATE KEY UPDATE user_id=VALUES(user_id), p256dh=VALUES(p256dh), auth=VALUES(auth)",
               (current_user["id"], h, body.endpoint, body.keys.p256dh, body.keys.auth))
    from .admin import record_event
    record_event(current_user["id"], "push_subscribed")
    return status(current_user)


@router.post("/push/unsubscribe")
def unsubscribe(body: EndpointIn, current_user: dict = Depends(get_current_user)):
    db.execute("DELETE FROM push_subscriptions WHERE user_id=%s AND endpoint_hash=%s",
               (current_user["id"], hashlib.sha256(body.endpoint.encode()).hexdigest()))
    return status(current_user)


@router.post("/push/test")
def test(current_user: dict = Depends(get_current_user)):
    reached = send_to_user(current_user["id"], "Finace notifications are on 🎉",
                           "You'll hear about budgets, bills, card dues and challenges here.", "Home.html", tag="test")
    if not reached:
        raise HTTPException(409, detail="No device is subscribed yet. Turn notifications on in this browser first.")
    return {"sent": reached}


if __name__ == "__main__" and sys.argv[1:] == ["keys"]:
    pub, priv = generate_keys()
    print(f"FIN_AI_VAPID_PUBLIC_KEY={pub}\nFIN_AI_VAPID_PRIVATE_KEY={priv}\nFIN_AI_VAPID_SUBJECT=mailto:support@finace.app")

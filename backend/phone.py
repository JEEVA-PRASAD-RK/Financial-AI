"""The Finace phone app: link a phone, then receive the payments it reads.

The Android app (android/ in this repository) reads new bank SMS and payment
notifications on the phone and sends only what it found (amount, debit or
credit, who, reference, account last 4, time), never the message itself.

Linking, so the phone never needs the user's password or two-step code:
  1. Signed in on the website, Profile > Phone app > "Link a phone" asks for
     "confirm it's you", then shows a code like K7PM-W2QX for 10 minutes.
  2. The app sends the code to POST /phone/link and gets its own phone key.
     The key can add transactions and read a few totals for the phone's own
     notifications and widget (what's left in a budget, safe to spend today).
     It can't read transactions or sign in, and "Show amounts on the phone" in
     Profile turns the totals off.
  3. Profile lists linked phones; removing one stops its key at once.

Rows go into manual_transactions (source phone_sms / phone_alert), so every
insight, the score and the Transactions page include them. The same payment
seen twice (the bank's SMS and the UPI app's notification) is kept once.
"""

from __future__ import annotations

import hashlib
import logging
import re
import secrets
from datetime import date, datetime, timedelta, timezone
from typing import Literal, Optional
from zoneinfo import ZoneInfo

from fastapi import APIRouter, BackgroundTasks, Depends, File, Header, HTTPException, Request, UploadFile
from pydantic import BaseModel, Field, field_validator

from . import db, insights, push, security, spend
from .auth import get_current_user
from .bank_parser import categorise
from .imports import _fingerprint, bank_of, log_import, save_manual
from .limits import WindowLimiter
from .rupees import inr

logger = logging.getLogger(__name__)
router = APIRouter()

IST = ZoneInfo("Asia/Kolkata")
TOKEN_PREFIX = "fpk_"
CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
CODE_MINUTES = 10
MAX_PHONES = 5
MAX_BATCH = 200
SAME_PAYMENT_SECONDS = 180  # an SMS and a notification for one payment arrive within a few minutes

CODE_LIMIT = WindowLimiter("phone_code", 10, 3600, "Too many link codes. Try again in a little while.")
LINK_LIMIT = WindowLimiter("phone_link", 10, 900, "Too many tries. Wait 15 minutes and make a new code.")
SYNC_LIMIT = WindowLimiter("phone_sync", 240, 3600, "The phone is sending too often. It will try again later.")
UPI_APPS = re.compile(r"google[.]android|gpay|google\s*pay|phonepe|paytm|bhim|(^|[^a-z])upi([^a-z]|$)", re.I)


def _hash(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _clean_code(code: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", (code or "").upper())


# ── Linking (on the website) ────────────────────────────────────────────────
@router.post("/phone/link-code")
def make_link_code(request: Request, current_user: dict = Depends(security.recent_auth)):
    uid = current_user["id"]
    CODE_LIMIT.hit(f"user:{uid}")
    linked = db.execute("SELECT COUNT(*) AS n FROM phone_devices WHERE user_id=%s", (uid,), fetch=True)
    if linked and int(linked[0]["n"]) >= MAX_PHONES:
        raise HTTPException(409, detail=f"You can link up to {MAX_PHONES} phones. Remove one first.")
    code = "".join(secrets.choice(CODE_ALPHABET) for _ in range(8))
    db.execute("DELETE FROM phone_link_codes WHERE user_id=%s OR expires_at < %s", (uid, _now()))
    db.execute("INSERT INTO phone_link_codes (code_hash, user_id, expires_at) VALUES (%s,%s,%s)",
               (_hash(code), uid, _now() + timedelta(minutes=CODE_MINUTES)))
    return {"code": f"{code[:4]}-{code[4:]}", "expires_in": CODE_MINUTES * 60}


@router.get("/phone/devices")
def list_phones(current_user: dict = Depends(get_current_user)):
    rows = db.execute("SELECT id, name, created_at, last_seen_at FROM phone_devices WHERE user_id=%s ORDER BY id",
                      (current_user["id"],), fetch=True) or []
    return {"devices": [{"id": r["id"], "name": r["name"],
                         "linked_at": r["created_at"].isoformat() if r.get("created_at") else None,
                         "last_seen_at": r["last_seen_at"].isoformat() if r.get("last_seen_at") else None}
                        for r in rows]}


@router.delete("/phone/devices/{device_id}")
def remove_phone(device_id: int, request: Request, current_user: dict = Depends(get_current_user)):
    db.execute("DELETE FROM phone_devices WHERE id=%s AND user_id=%s", (device_id, current_user["id"]))
    security.log_event(current_user["id"], "phone_removed", request, str(device_id))
    return {"removed": True}


# ── Linking (from the phone) ────────────────────────────────────────────────
class LinkIn(BaseModel):
    code: str = Field(min_length=8, max_length=12)
    device_name: str = Field(default="Android phone", max_length=60)


@router.post("/phone/link")
def link_phone(body: LinkIn, request: Request):
    LINK_LIMIT.hit(f"ip:{security.client_ip(request) or 'unknown'}")
    code = _clean_code(body.code)
    with db.transaction() as cursor:
        cursor.execute("SELECT user_id, expires_at FROM phone_link_codes WHERE code_hash=%s FOR UPDATE", (_hash(code),))
        row = cursor.fetchone()
        if row is not None:
            cursor.execute("DELETE FROM phone_link_codes WHERE code_hash=%s", (_hash(code),))  # one use only
    if row is None or row["expires_at"] < _now():
        raise HTTPException(400, detail="That code is wrong or has expired. Make a new one on the website.")
    uid = row["user_id"]
    token = TOKEN_PREFIX + secrets.token_urlsafe(32)
    name = re.sub(r"[^\w .,'()-]", "", body.device_name).strip()[:60] or "Android phone"
    device_id = db.execute("INSERT INTO phone_devices (user_id, name, token_hash, last_seen_at) VALUES (%s,%s,%s,%s)",
                           (uid, name, _hash(token), _now()))
    security.log_event(uid, "phone_linked", request, name)
    security.notify(uid, "phone_linked", request, name)
    user = db.execute("SELECT email FROM users WHERE id=%s", (uid,), fetch=True)
    return {"token": token, "device_id": device_id, "email": user[0]["email"] if user else None}


def current_phone(authorization: Optional[str] = Header(default=None)) -> dict:
    """The linked phone sending this request (its key, not a sign-in, is the proof)."""
    token = (authorization or "").removeprefix("Bearer ").strip()
    if not token.startswith(TOKEN_PREFIX) or len(token) > 100:
        raise HTTPException(401, detail="This phone isn't linked. Link it again from Profile on the website.")
    rows = db.execute("SELECT id, user_id, last_seen_at FROM phone_devices WHERE token_hash=%s", (_hash(token),), fetch=True)
    if not rows:
        raise HTTPException(401, detail="This phone isn't linked. Link it again from Profile on the website.")
    device = rows[0]
    if device["last_seen_at"] is None or _now() - device["last_seen_at"] > timedelta(minutes=5):
        db.execute("UPDATE phone_devices SET last_seen_at=%s WHERE id=%s", (_now(), device["id"]))
    return device


# ── Sync ────────────────────────────────────────────────────────────────────
class PhoneTxn(BaseModel):
    amount: float = Field(gt=0, le=1e8)
    txn_type: Literal["CREDIT", "DEBIT"]
    merchant: str = Field(default="", max_length=200)
    description: str = Field(default="", max_length=255)
    txn_date: datetime
    source: Literal["ANDROID_SMS", "ANDROID_NOTIFICATION"]
    sender: Optional[str] = Field(default=None, max_length=80)  # SMS sender id or the app's package name
    reference: Optional[str] = Field(default=None, max_length=80)
    status: Literal["SUCCESS", "PENDING", "FAILED", "REVERSED"] = "SUCCESS"
    account_mask: Optional[str] = Field(default=None, max_length=16)
    balance: Optional[float] = Field(default=None, ge=0, lt=1e11)
    bank: Optional[str] = Field(default=None, max_length=60)

    @field_validator("txn_date")
    @classmethod
    def as_india_time(cls, value: datetime) -> datetime:
        if value.tzinfo is not None:
            value = value.astimezone(IST).replace(tzinfo=None)
        return value


class SyncIn(BaseModel):
    transactions: list[PhoneTxn] = Field(min_length=1, max_length=MAX_BATCH)


def _row(t: PhoneTxn) -> dict:
    credit = t.txn_type == "CREDIT"
    name = re.sub(r"\s+", " ", re.sub(r"^VPA\s+", "", t.merchant.strip(), flags=re.I)).strip(" .,-")[:120]
    payee = name or ("Bank credit" if credit else "Bank debit")
    ref = re.sub(r"[^A-Za-z0-9]", "", t.reference or "")[:80]
    category = categorise(f"{name} {t.description}")
    if category == "Others" and (ref or UPI_APPS.search(f"{t.sender or ''} {t.description}")):
        category = "UPI Payment"
    digits = re.sub(r"\D", "", t.account_mask or "")
    sms = t.source == "ANDROID_SMS"
    return {
        "date": t.txn_date.date(),
        "at": t.txn_date.replace(second=0, microsecond=0),
        "description": (payee if not ref else f"{payee} (ref {ref[-6:]})")[:200],
        "amount": round(t.amount if credit else -t.amount, 2),
        "category": category,
        "ref": ref,
        "bank": (t.bank or (bank_of(t.description, t.sender) if sms else None) or "")[:60] or None,
        "account": f"XX{digits[-4:]}" if len(digits) >= 3 else None,
        "balance": t.balance,
        "source": "phone_sms" if sms else "phone_alert",
    }


def _same_payment(uid: int, r: dict) -> Optional[dict]:
    """A row already saved for this payment: same bank reference, or same amount within a few minutes."""
    if r["ref"]:
        rows = db.execute("SELECT id, source FROM manual_transactions WHERE user_id=%s AND fingerprint=%s",
                          (uid, _fingerprint(uid, r["date"], r["amount"], "", r["ref"])), fetch=True)
        if rows:
            return rows[0]
    window = timedelta(seconds=SAME_PAYMENT_SECONDS)
    rows = db.execute(
        "SELECT id, source, ref FROM manual_transactions WHERE user_id=%s AND amount=%s AND txn_at BETWEEN %s AND %s "
        "AND source IN ('phone_sms','phone_alert') AND (account_mask IS NULL OR %s IS NULL OR account_mask=%s) LIMIT 1",
        (uid, r["amount"], r["at"] - window, r["at"] + window, r["account"], r["account"]), fetch=True)
    if rows and (not r["ref"] or not rows[0]["ref"] or rows[0]["ref"] == r["ref"]):
        return rows[0]
    return None


# ── What the phone may show ─────────────────────────────────────────────────
SHORT_NAMES = {"Food & Dining": "food", "Shopping": "shopping", "Transport": "travel", "Entertainment": "fun",
               "Fuel & Energy": "fuel", "Healthcare": "health"}
MAX_MESSAGES = 5


def amounts_allowed(user_id: int) -> bool:
    rows = db.execute("SELECT phone_amounts FROM user_settings WHERE user_id=%s", (user_id,), fetch=True)
    return bool(rows[0].get("phone_amounts", 1)) if rows else True


def payment_messages(user_id: int, rows: list[dict], today: date, amounts: bool = True) -> list[dict]:
    """One short line per payment: "₹240 at Swiggy" / "₹1,160 left for food this month".

    With amounts turned off in Profile it says only that the payment arrived."""
    month = insights.month_key(today)
    budgets = {b["category"]: b for b in insights.budget_status(user_id) if b["month"] == month} if amounts else {}
    safe = None
    out = []
    for r in rows[-MAX_MESSAGES:]:
        name = re.sub(r" \(ref \w+\)$", "", r["description"])
        amount = inr(abs(r["amount"]))
        if r["amount"] > 0:
            out.append({"ref": r.get("client"), "title": f"{amount} received", "body": f"From {name}" if name != "Bank credit" else "",
                        "level": "good"})
            continue
        title = f"{amount} at {name}" if name not in ("Bank debit", "") else f"{amount} paid"
        if not amounts:
            out.append({"ref": r.get("client"), "title": title, "body": "Added to Finace", "level": "ok"})
            continue
        b = budgets.get(r["category"])
        if b and r["date"].strftime("%Y-%m") == month:
            left = b["limit"] - b["spent"]
            what = SHORT_NAMES.get(b["category"], b["category"])
            body = f"{inr(left)} left for {what} this month" if left > 0 else f"{inr(-left)} over your {what} budget"
            level = "over" if left <= 0 else "near" if b["pct"] >= 80 else "ok"
        else:
            if safe is None:
                safe = spend.safe_to_spend(user_id, today)
            if not safe["ready"]:
                body, level = "Added to Finace", "ok"
            elif safe["state"] == "over":
                body, level = "Nothing left to spend safely this month", "over"
            else:
                body = f"{inr(safe['today'])} safe to spend today" if safe["today"] else "That's today's safe amount used up"
                level = "ok" if safe["today"] else "near"
        out.append({"ref": r.get("client"), "title": title, "body": body, "level": level})
    return out


def phone_totals(user_id: int, today: date) -> dict:
    safe = spend.safe_to_spend(user_id, today)
    month = insights.month_key(today)
    spent = -sum(t["amount"] for t in insights.all_transactions(user_id)
                 if t["amount"] < 0 and insights.month_key(t["date"]) == month)
    budgets = [b for b in insights.budget_status(user_id) if b["month"] == month]
    limit = sum(b["limit"] for b in budgets)
    return {"ready": safe["ready"], "safe_today": safe.get("today"), "state": safe.get("state"), "spent_month": round(spent),
            "budget_pct": round(sum(b["spent"] for b in budgets) / limit * 100) if limit else None,
            "updated": datetime.now(IST).replace(tzinfo=None).isoformat(timespec="minutes")}


@router.get("/phone/summary")
def phone_summary(device: dict = Depends(current_phone)):
    """For the home screen widget."""
    uid = device["user_id"]
    SYNC_LIMIT.hit(f"user:{uid}")
    if not amounts_allowed(uid):
        return {"allowed": False}
    return {"allowed": True, **phone_totals(uid, datetime.now(IST).date())}


class AmountsIn(BaseModel):
    on: bool


@router.get("/phone/amounts")
def get_phone_amounts(current_user: dict = Depends(get_current_user)):
    return {"on": amounts_allowed(current_user["id"])}


@router.put("/phone/amounts")
def set_phone_amounts(body: AmountsIn, current_user: dict = Depends(get_current_user)):
    db.execute("INSERT INTO user_settings (user_id, phone_amounts) VALUES (%s,%s) "
               "ON DUPLICATE KEY UPDATE phone_amounts=VALUES(phone_amounts)", (current_user["id"], int(body.on)))
    return {"on": body.on}


@router.post("/phone/receipt")
async def phone_receipt(file: UploadFile = File(...), device: dict = Depends(current_phone)):
    """A receipt photo shared to the app. Read and saved like one added on the website."""
    from starlette.concurrency import run_in_threadpool

    from . import images, imports
    uid = device["user_id"]
    found = await imports.read_receipt(await file.read(images.MAX_IMAGE_BYTES + 1), uid)
    if not found.get("amount"):
        raise HTTPException(422, detail="We couldn't read the total on that receipt. Try a sharper photo.")
    today = datetime.now(IST).date()
    row = {"date": date.fromisoformat(found["date"]), "description": found["merchant"], "amount": -found["amount"],
           "category": found["category"]}
    result = await run_in_threadpool(save_manual, uid, [row], "receipt")
    if not result["added"]:
        return {"added": 0, "message": {"title": "Already in Finace", "body": f"{inr(-row['amount'])} at {row['description']}", "level": "ok"}}
    amounts = await run_in_threadpool(amounts_allowed, uid)
    message = (await run_in_threadpool(payment_messages, uid, [row], today, amounts))[0]
    return {"added": 1, "message": message}


@router.post("/phone/sync")
def phone_sync(body: SyncIn, background: BackgroundTasks, device: dict = Depends(current_phone)):
    uid = device["user_id"]
    SYNC_LIMIT.hit(f"user:{uid}")
    today = datetime.now(IST).date()
    added = duplicates = skipped = 0
    fresh: list[dict] = []
    for index, t in enumerate(body.transactions):
        # A failed or reversed payment didn't move money; a date far off is a misread.
        if t.status in ("FAILED", "REVERSED") or not (today - timedelta(days=400) <= t.txn_date.date() <= today + timedelta(days=1)):
            skipped += 1
            continue
        r = _row(t)
        existing = _same_payment(uid, r)
        if existing:
            duplicates += 1
            # The bank's SMS says more than the UPI app's notification: keep its details.
            if existing["source"] == "phone_alert" and r["source"] == "phone_sms":
                db.execute(
                    "UPDATE manual_transactions SET description=%s, category=%s, bank=%s, account_mask=%s, balance=%s, "
                    "source='phone_sms' WHERE id=%s AND user_id=%s",
                    (r["description"], r["category"], r["bank"], r["account"], r["balance"], existing["id"], uid))
            continue
        if not r["ref"]:
            basis = f"{uid}|phone|{r['bank'] or ''}|{r['account'] or ''}|{r['amount']:.2f}|{r['at']:%Y%m%d%H%M}"
            r["fingerprint"] = hashlib.sha1(basis.encode(), usedforsecurity=False).hexdigest()  # duplicate check, not security
        result = save_manual(uid, [r], r["source"])
        added += result["added"]
        duplicates += result["skipped"]
        if result["added"]:
            fresh.append({**r, "client": index})
    answer = {"received": len(body.transactions), "added": added, "duplicates": duplicates, "skipped": skipped}
    if added:
        log_import(uid, "phone", "ok", f"{added} added, {duplicates} already there")
        background.add_task(push.after_new_payment, uid)
        try:
            amounts = amounts_allowed(uid)
            answer["messages"] = payment_messages(uid, fresh, today, amounts)
            answer["summary"] = phone_totals(uid, today) if amounts else {"allowed": False}
        except Exception:  # the payments are saved; a missing message must not make the phone send them again
            logger.warning("Payment message skipped.", exc_info=True)
    return answer


@router.get("/phone/ping")
def phone_ping(device: dict = Depends(current_phone)):
    """Lets the app check that it is still linked."""
    return {"linked": True}


@router.post("/phone/unlink")
def phone_unlink(request: Request, device: dict = Depends(current_phone)):
    """Unlink from the phone itself (the app's Unlink button)."""
    db.execute("DELETE FROM phone_devices WHERE id=%s", (device["id"],))
    security.log_event(device["user_id"], "phone_removed", request, str(device["id"]))
    return {"removed": True}

"""Everyday money tools: credit card tracker, bill splitting, and personal
settings (UPI ID for collecting split money, app language).

Finace never moves money. Split reminders carry a standard UPI payment link
(upi://pay?...) that opens the friend's own UPI app to pay the user.
"""

from __future__ import annotations

import calendar
import re
from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, field_validator, model_validator

from . import db, insights
from .auth import get_current_user
from .checks import Words

router = APIRouter()

CARD_PAYMENT = re.compile(r"credit\s*card|cc\s*(?:payment|bill|pmt)|card\s*(?:payment|bill)|billdesk.*card|\bcred\b|cardpay", re.I)
MONTHLY_INTEREST = 0.036  # typical Indian card APR is ~42-45% a year
LANGUAGES = {"en": "English", "hi": "हिन्दी", "ta": "தமிழ்"}


# ── Credit cards ────────────────────────────────────────────────────────────
class CardIn(BaseModel):
    name: Words = Field(min_length=1, max_length=60)
    last4: str = Field(default="", max_length=4)
    statement_day: int = Field(ge=1, le=31)
    due_day: int = Field(ge=1, le=31)
    card_limit: float = Field(default=0, ge=0, le=1e9)
    current_due: float = Field(default=0, ge=0, le=1e9)
    min_due: float = Field(default=0, ge=0, le=1e9)

    @field_validator("last4")
    @classmethod
    def digits(cls, v: str) -> str:
        v = v.strip()
        if v and not re.fullmatch(r"\d{4}", v):
            raise ValueError("Last 4 digits only.")
        return v

    @model_validator(mode="after")
    def sensible_dues(self):
        if self.min_due > self.current_due:
            raise ValueError("The minimum due can't be more than the total due.")
        return self


def _on_day(year: int, month: int, day: int) -> date:
    return date(year, month, min(day, calendar.monthrange(year, month)[1]))


def next_due(statement_day: int, due_day: int, today: date) -> tuple[date, date]:
    """(cycle statement date, payment due date) for the bill the user is paying now."""
    stmt = _on_day(today.year, today.month, statement_day)
    if stmt > today:
        prev = today.replace(day=1) - timedelta(days=1)
        stmt = _on_day(prev.year, prev.month, statement_day)
    due = _on_day(stmt.year, stmt.month, due_day)
    if due <= stmt:
        nxt = (stmt.replace(day=1) + timedelta(days=32)).replace(day=1)
        due = _on_day(nxt.year, nxt.month, due_day)
    return stmt, due


def card_view(row: dict, txns: list[dict], today: date) -> dict:
    stmt, due = next_due(row["statement_day"], row["due_day"], today)
    cycle = stmt.strftime("%Y-%m")
    def pays_this_card(t: dict) -> bool:
        # A card payment in this cycle; when the narration names a card number, it must be this one.
        named = re.findall(r"\d{4}", t["desc"])
        return (t["amount"] < 0 and stmt <= t["date"] <= due + timedelta(days=3) and bool(CARD_PAYMENT.search(t["desc"]))
                and (not row["last4"] or not named or row["last4"] in named))
    paid_txn = next((t for t in txns if pays_this_card(t)), None)
    paid = row["paid_for_cycle"] == cycle or paid_txn is not None
    due_amt, min_amt = float(row["current_due"] or 0), float(row["min_due"] or 0)
    unpaid_if_min = max(0.0, due_amt - min_amt)
    limit = float(row["card_limit"] or 0)
    return {
        "id": row["id"], "name": row["name"], "last4": row["last4"], "statement_day": row["statement_day"],
        "due_day": row["due_day"], "card_limit": limit, "current_due": due_amt, "min_due": min_amt,
        "statement_date": stmt.isoformat(), "due_date": due.isoformat(), "days_left": (due - today).days,
        "paid": paid, "paid_detected": paid_txn is not None and row["paid_for_cycle"] != cycle, "cycle": cycle,
        "utilisation": round(due_amt / limit * 100) if limit else None,
        "interest_if_min": round(unpaid_if_min * MONTHLY_INTEREST),
    }


def cards(user_id: int, today: date | None = None) -> list[dict]:
    today = today or date.today()
    rows = db.execute("SELECT * FROM user_cards WHERE user_id=%s ORDER BY due_day", (user_id,), fetch=True) or []
    txns = insights.all_transactions(user_id) if rows else []
    return sorted((card_view(r, txns, today) for r in rows), key=lambda c: (c["paid"], c["days_left"]))


def _own(table: str, row_id: int, user_id: int, what: str) -> None:
    if not db.execute(f"SELECT id FROM {table} WHERE id=%s AND user_id=%s", (row_id, user_id), fetch=True):
        raise HTTPException(404, detail=f"{what} not found. It may already be deleted.")


@router.get("/cards")
def list_cards(current_user: dict = Depends(get_current_user)):
    return {"cards": cards(current_user["id"])}


@router.post("/cards")
def add_card(body: CardIn, current_user: dict = Depends(get_current_user)):
    count = db.execute("SELECT COUNT(*) AS n FROM user_cards WHERE user_id=%s", (current_user["id"],), fetch=True)
    if count and count[0]["n"] >= 12:
        raise HTTPException(409, detail="12 cards is the limit.")
    db.execute("INSERT INTO user_cards (user_id, name, last4, statement_day, due_day, card_limit, current_due, min_due) "
               "VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
               (current_user["id"], body.name.strip(), body.last4 or None, body.statement_day, body.due_day,
                body.card_limit, body.current_due, body.min_due))
    from .admin import record_event
    record_event(current_user["id"], "card_added")
    return list_cards(current_user)


@router.put("/cards/{card_id}")
def update_card(card_id: int, body: CardIn, current_user: dict = Depends(get_current_user)):
    _own("user_cards", card_id, current_user["id"], "Card")
    db.execute("UPDATE user_cards SET name=%s, last4=%s, statement_day=%s, due_day=%s, card_limit=%s, current_due=%s, "
               "min_due=%s WHERE id=%s AND user_id=%s",
               (body.name.strip(), body.last4 or None, body.statement_day, body.due_day, body.card_limit,
                body.current_due, body.min_due, card_id, current_user["id"]))
    return list_cards(current_user)


@router.post("/cards/{card_id}/paid")
def mark_paid(card_id: int, current_user: dict = Depends(get_current_user)):
    row = db.execute("SELECT * FROM user_cards WHERE id=%s AND user_id=%s", (card_id, current_user["id"]), fetch=True)
    if not row:
        raise HTTPException(404, detail="Card not found.")
    stmt, _ = next_due(row[0]["statement_day"], row[0]["due_day"], date.today())
    db.execute("UPDATE user_cards SET paid_for_cycle=%s WHERE id=%s", (stmt.strftime("%Y-%m"), card_id))
    return list_cards(current_user)


@router.delete("/cards/{card_id}")
def delete_card(card_id: int, current_user: dict = Depends(get_current_user)):
    _own("user_cards", card_id, current_user["id"], "Card")
    db.execute("DELETE FROM user_cards WHERE id=%s AND user_id=%s", (card_id, current_user["id"]))
    return list_cards(current_user)


# ── Bill splitting ──────────────────────────────────────────────────────────
class ShareIn(BaseModel):
    name: Words = Field(min_length=1, max_length=60)
    amount: float = Field(ge=0, le=1e8)
    is_me: bool = False


class SplitIn(BaseModel):
    title: Words = Field(min_length=1, max_length=80)
    total: float = Field(gt=0, le=1e8)
    shares: list[ShareIn] = Field(min_length=2, max_length=20)


def _split_rows(user_id: int) -> list[dict]:
    splits = db.execute("SELECT id, title, total, created_at FROM splits WHERE user_id=%s ORDER BY id DESC LIMIT 40",
                        (user_id,), fetch=True) or []
    out = []
    for s in splits:
        shares = db.execute("SELECT id, name, amount, is_me, settled_at FROM split_shares WHERE split_id=%s ORDER BY id",
                            (s["id"],), fetch=True) or []
        owed = [x for x in shares if not x["is_me"]]
        out.append({
            "id": s["id"], "title": s["title"], "total": float(s["total"]),
            "created_at": s["created_at"].isoformat() if s.get("created_at") else None,
            "shares": [{"id": x["id"], "name": x["name"], "amount": float(x["amount"]), "is_me": bool(x["is_me"]),
                        "settled": x["settled_at"] is not None} for x in shares],
            "outstanding": round(sum(float(x["amount"]) for x in owed if x["settled_at"] is None), 2),
            "settled": all(x["settled_at"] is not None for x in owed),
        })
    return out


def _me(user_id: int) -> dict:
    rows = db.execute("SELECT full_name, upi_id FROM users WHERE id=%s", (user_id,), fetch=True)
    return rows[0] if rows else {}


@router.get("/splits")
def list_splits(current_user: dict = Depends(get_current_user)):
    me = _me(current_user["id"])
    splits = _split_rows(current_user["id"])
    return {"splits": splits, "upi_id": me.get("upi_id"), "payee_name": (me.get("full_name") or "").strip(),
            "owed_to_you": round(sum(s["outstanding"] for s in splits), 2)}


@router.post("/splits")
def create_split(body: SplitIn, current_user: dict = Depends(get_current_user)):
    if abs(sum(s.amount for s in body.shares) - body.total) > 1:
        raise HTTPException(400, detail="The shares must add up to the total.")
    if sum(1 for s in body.shares if s.is_me) != 1:
        raise HTTPException(400, detail="Mark exactly one share as yours.")
    with db.transaction() as cur:
        cur.execute("INSERT INTO splits (user_id, title, total) VALUES (%s,%s,%s)",
                    (current_user["id"], body.title.strip(), round(body.total, 2)))
        split_id = cur.lastrowid
        for s in body.shares:
            cur.execute("INSERT INTO split_shares (split_id, name, amount, is_me, settled_at) VALUES (%s,%s,%s,%s,%s)",
                        (split_id, s.name.strip(), round(s.amount, 2), int(s.is_me), None))
    from .admin import record_event
    record_event(current_user["id"], "split_created", str(len(body.shares)))
    return list_splits(current_user)


def _owned_share(user_id: int, share_id: int) -> dict:
    rows = db.execute("SELECT sh.id, sh.settled_at FROM split_shares sh JOIN splits s ON s.id = sh.split_id "
                      "WHERE sh.id=%s AND s.user_id=%s", (share_id, user_id), fetch=True)
    if not rows:
        raise HTTPException(404, detail="Not found.")
    return rows[0]


@router.post("/splits/shares/{share_id}/settle")
def settle_share(share_id: int, current_user: dict = Depends(get_current_user)):
    row = _owned_share(current_user["id"], share_id)
    db.execute("UPDATE split_shares SET settled_at=%s WHERE id=%s",
               (None if row["settled_at"] else date.today(), share_id))
    return list_splits(current_user)


@router.delete("/splits/{split_id}")
def delete_split(split_id: int, current_user: dict = Depends(get_current_user)):
    _own("splits", split_id, current_user["id"], "Split")
    db.execute("DELETE FROM splits WHERE id=%s AND user_id=%s", (split_id, current_user["id"]))
    return list_splits(current_user)


# ── Personal settings ───────────────────────────────────────────────────────
class PrefsIn(BaseModel):
    upi_id: str | None = Field(default=None, max_length=60)
    language: str | None = Field(default=None, pattern="^(en|hi|ta)$")

    @field_validator("upi_id")
    @classmethod
    def vpa(cls, v):
        if v is None or v.strip() == "":
            return ""
        v = v.strip().lower()
        if not re.fullmatch(r"[a-z0-9.\-_]{2,49}@[a-z][a-z0-9.\-]{1,30}", v):
            raise ValueError("That doesn't look like a UPI ID (name@bank).")
        return v


def get_prefs(user_id: int) -> dict:
    rows = db.execute("SELECT upi_id, language FROM users WHERE id=%s", (user_id,), fetch=True)
    row = rows[0] if rows else {}
    return {"upi_id": row.get("upi_id") or "", "language": row.get("language") or "en", "languages": LANGUAGES}


@router.get("/prefs")
def read_prefs(current_user: dict = Depends(get_current_user)):
    return get_prefs(current_user["id"])


@router.put("/prefs")
def save_prefs(body: PrefsIn, request: Request, current_user: dict = Depends(get_current_user)):
    if body.upi_id is not None:
        current = (get_prefs(current_user["id"]).get("upi_id") or "")
        if body.upi_id and body.upi_id != current:
            # Friends pay this UPI ID from Split: a hijacker would redirect their money.
            from .security import log_event, notify, require_recent_auth  # local import: avoids a cycle
            require_recent_auth(request, current_user["id"])
            db.execute("UPDATE users SET upi_id=%s WHERE id=%s", (body.upi_id, current_user["id"]))
            log_event(current_user["id"], "upi_changed", request)
            if current:
                notify(current_user["id"], "upi_changed", request, detail=body.upi_id)
        elif not body.upi_id:
            db.execute("UPDATE users SET upi_id=NULL WHERE id=%s", (current_user["id"],))
    if body.language:
        db.execute("UPDATE users SET language=%s WHERE id=%s", (body.language, current_user["id"]))
    return get_prefs(current_user["id"])


def user_language(user_id: int | None) -> str:
    if not user_id:
        return "en"
    try:
        rows = db.execute("SELECT language FROM users WHERE id=%s", (user_id,), fetch=True)
        return (rows[0]["language"] if rows else "en") or "en"
    except Exception:
        return "en"

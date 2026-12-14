"""The daily 10-second check-in: sort yesterday's payments into categories.

GET  /checkin        up to 8 payments to look at, each with Finace's guess
POST /checkin/done   remember that today's check-in is finished

Sorting a card uses POST /transactions/category, the same correction as on
the Transactions page, so Finace remembers it for that shop.
"""

from __future__ import annotations

from datetime import date, timedelta

from fastapi import APIRouter, Depends

from . import db, features, insights
from .auth import get_current_user

router = APIRouter()

MAX_CARDS = 8
LOOK_BACK_DAYS = 7
# Categories that say how it was paid, not what for.
UNSORTED = {"Others", "UPI Payment", "Bank Transfer", "Cash / ATM", "Uncategorized", ""}
CHOICES = ["Food & Dining", "Shopping", "Transport", "Entertainment", "Healthcare", "Rent & Utilities", "Mobile & Internet",
           "Education", "Fuel & Energy", "Investment", "Insurance", "Loan / EMI", "Bank Transfer", "Others"]


def _last(user_id: int) -> date | None:
    rows = db.execute("SELECT last_checkin FROM user_settings WHERE user_id=%s", (user_id,), fetch=True)
    return rows[0].get("last_checkin") if rows else None


def todays_cards(user_id: int, today: date | None = None, last: date | None = None) -> list[dict]:
    """Payments since the last check-in: the ones Finace couldn't place first, one card per shop."""
    today = today or date.today()
    since = max(today - timedelta(days=LOOK_BACK_DAYS), last or date.min)
    groups: dict[str, dict] = {}
    for t in insights.all_transactions(user_id):
        if t["amount"] >= 0 or not since <= t["date"] <= today:
            continue
        # The day of the last check-in may have had payments after it; sorted ones were seen.
        if t["date"] == last and t["cat"] not in UNSORTED:
            continue
        key = features.merchant_key(t["desc"]) or t["desc"].lower()
        g = groups.setdefault(key, {"desc": t["desc"], "cat": t["cat"], "amount": 0.0, "count": 0, "date": t["date"]})
        g["amount"] += -t["amount"]
        g["count"] += 1
        g["date"] = max(g["date"], t["date"])
    cards = sorted(groups.values(), key=lambda g: (g["cat"] not in UNSORTED, -g["date"].toordinal(), -g["amount"]))
    return [{"desc": g["desc"], "category": g["cat"], "amount": round(g["amount"], 2), "count": g["count"],
             "date": g["date"].isoformat(), "sure": g["cat"] not in UNSORTED} for g in cards[:MAX_CARDS]]


@router.get("/checkin")
def get_checkin(current_user: dict = Depends(get_current_user)):
    uid, today = current_user["id"], date.today()
    last = _last(uid)
    if last == today:
        return {"done": True, "cards": [], "choices": CHOICES}
    return {"done": False, "cards": todays_cards(uid, today, last), "choices": CHOICES}


@router.post("/checkin/done")
def finish_checkin(current_user: dict = Depends(get_current_user)):
    db.execute("INSERT INTO user_settings (user_id, last_checkin) VALUES (%s, CURDATE()) "
               "ON DUPLICATE KEY UPDATE last_checkin=CURDATE()", (current_user["id"],))
    from .admin import record_event
    record_event(current_user["id"], "checkin_done")
    return {"done": True}

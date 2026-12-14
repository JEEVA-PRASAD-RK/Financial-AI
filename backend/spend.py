"""What can I still spend today, and what do my subscriptions really cost?

* Safe to spend: the month's money, minus what is already spent, the bills and
  card dues still to come, and what the goals need. What is left is shared
  over the days that remain. If the person's budgets leave less than that, the
  budgets decide.
* Budget alerts at 80% and 100% (sent by push.py, each once a month).
* Subscriptions: a price that went up, the cost per year, and free trials
  about to end. A trial can be typed in; a tiny first payment to a known
  service (the ₹2 a bank takes to set up autopay) is pointed out as a hint.

Nothing here is stored except the trials people type in.
"""

from __future__ import annotations

import calendar
import re
from datetime import date, timedelta
from statistics import median

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from . import db, engage, insights
from .auth import get_current_user
from .checks import Words
from .rupees import inr

router = APIRouter()

# Used with a different amount every month, so a higher payment is not a price rise.
METERED = {"Airtel", "Jio", "Vi", "BSNL", "ACT Fibernet", "Tata Play", "LIC premium", "Apple", "Google One"}
TRIAL_MAX = 5.0     # ₹: what a bank takes to check an autopay mandate
MAX_TRIALS = 30
BUDGET_STEPS = (100, 80)


def _month_end(day: date) -> date:
    return day.replace(day=calendar.monthrange(day.year, day.month)[1])


def _usual_income(user_id: int, txns: list[dict], today: date) -> float:
    """The middle value of the last three full months with income, else the profile's figure."""
    now = insights.month_key(today)
    totals: dict[str, float] = {}
    for t in txns:
        month = insights.month_key(t["date"])
        if t["amount"] > 0 and month < now:
            totals[month] = totals.get(month, 0.0) + t["amount"]
    recent = [totals[m] for m in sorted(totals)[-3:]]
    if recent:
        return float(median(recent))
    rows = db.execute("SELECT monthly_income FROM user_profiles WHERE user_id=%s", (user_id,), fetch=True) or []
    return float((rows[0].get("monthly_income") if rows else 0) or 0)


def _goal_money(user_id: int, today: date) -> float:
    rows = db.execute("SELECT name, target, saved, target_date FROM user_goals WHERE user_id=%s", (user_id,), fetch=True) or []
    total = 0.0
    for g in rows:
        plan = insights.goal_plan(float(g["target"] or 0), float(g["saved"] or 0), g.get("target_date"), today)
        if plan.get("monthly") and not plan.get("overdue"):
            total += float(plan["monthly"])
    return total


def safe_to_spend(user_id: int, today: date | None = None, txns: list[dict] | None = None) -> dict:
    """How much is fine to spend today, and the sum behind it."""
    from . import tools  # local import: tools imports insights too
    today = today or date.today()
    txns = insights.all_transactions(user_id) if txns is None else txns
    month = insights.month_key(today)
    this_month = [t for t in txns if insights.month_key(t["date"]) == month and t["date"] <= today]
    if not this_month:
        return {"ready": False, "reason": "month", "month": month}

    bills = insights.recurring_bills(user_id, today, txns=txns)
    bill_keys = {b["key"] for b in bills}
    end = _month_end(today)
    days_left = (end - today).days + 1

    def everyday(t) -> bool:
        return t["amount"] < 0 and t["cat"] not in engage.MONTHLY_COSTS and not insights._is_recurring(t, bill_keys)

    received = sum(t["amount"] for t in this_month if t["amount"] > 0)
    usual = _usual_income(user_id, txns, today)
    income = max(received, usual)
    spent = -sum(t["amount"] for t in this_month if t["amount"] < 0)
    spent_today = -sum(t["amount"] for t in this_month if everyday(t) and t["date"] == today)

    cards = [c for c in tools.cards(user_id, today) if not c["paid"] and c["current_due"] > 0
             and c.get("due_date") and date.fromisoformat(str(c["due_date"])[:10]) <= end]
    cards_left = sum(float(c["current_due"]) for c in cards)
    bills_left = 0.0
    for b in bills:
        already_paid = insights.month_key(date.fromisoformat(b["last_date"])) == month
        if already_paid or date.fromisoformat(b["next_date"]) > end:
            continue
        if cards and tools.CARD_PAYMENT.search(b["name"]):
            continue  # the card's own due above already counts this
        bills_left += b["amount"]
    # Goals can ask for more than a month has. They get up to half of what is
    # left, or the answer would be ₹0 every day and nobody would look at it.
    wanted = _goal_money(user_id, today)
    goals = min(wanted, max(0.0, (income - spent - bills_left - cards_left) / 2))
    by_income = income - spent - bills_left - cards_left - goals if income > 0 else None

    budgets = [b for b in insights.budget_status(user_id, txns) if b["category"] not in engage.MONTHLY_COSTS and b["month"] == month]
    budget_left = None
    if budgets:
        # A ₹5,000 food budget says nothing about the rest of the money, so the
        # budgets decide only when they cover most everyday spending.
        covered = {b["category"] for b in budgets}
        since = today - timedelta(days=60)
        recent = [t for t in txns if everyday(t) and t["date"] >= since]
        total = sum(-t["amount"] for t in recent)
        inside = sum(-t["amount"] for t in recent if t["cat"] in covered)
        if not total or inside >= total * 0.6:
            budget_left = sum(max(0.0, b["limit"] - b["spent"]) for b in budgets)

    choices = [(v, k) for v, k in ((by_income, "income"), (budget_left, "budgets")) if v is not None]
    if not choices:
        return {"ready": False, "reason": "income", "month": month}
    left, limited_by = min(choices)
    # What was already spent today is put back first, so the figure counts
    # down during the day instead of starting again after every payment.
    per_day = max(0.0, left + spent_today) / days_left
    today_left = per_day - spent_today
    return {
        "ready": True, "month": month, "today": round(max(0.0, today_left)), "per_day": round(per_day),
        "spent_today": round(spent_today), "left": round(left), "days_left": days_left,
        "over_today": round(max(0.0, -today_left)), "limited_by": limited_by,
        "state": "over" if left <= 0 else "tight" if today_left <= 0 else "ok",
        "parts": {"income": round(income), "income_usual": received < usual, "spent": round(spent),
                  "bills": round(bills_left), "cards": round(cards_left), "goals": round(goals), "goals_wanted": round(wanted),
                  "budget_left": None if budget_left is None else round(budget_left)},
    }


@router.get("/insights/safe-to-spend")
def get_safe_to_spend(current_user: dict = Depends(get_current_user)):
    return safe_to_spend(current_user["id"])


# ── Budget alerts ───────────────────────────────────────────────────────────
def budget_alerts(user_id: int, today: date | None = None, txns: list[dict] | None = None) -> list[dict]:
    """Alerts for budgets past 80% or 100% this calendar month."""
    today = today or date.today()
    month = insights.month_key(today)
    out = []
    for b in insights.budget_status(user_id, txns):
        step = next((s for s in BUDGET_STEPS if b["spent"] >= b["limit"] * s / 100), None)
        if not step or b["month"] != month:
            continue
        left = b["limit"] - b["spent"]
        days = (_month_end(today) - today).days
        if step == 100:
            title = f"{b['category']} budget used up"
            body = (f"{inr(b['spent'])} of {inr(b['limit'])} spent" +
                    (f", {inr(-left)} over." if left < -0.5 else ".") + (f" {days} days to go this month." if days > 1 else ""))
        else:
            title = f"{b['category']}: {b['pct']}% of the budget used"
            body = f"{inr(left)} left for {days} more day{'s' if days != 1 else ''}." if days else f"{inr(left)} left for today."
        out.append({"key": f"budget:{b['category'][:40]}:{month}:{step}", "title": title, "body": body,
                    "url": "dashboard.html", "step": step, "category": b["category"]})
    return out


# ── Subscriptions ───────────────────────────────────────────────────────────
def _yearly(amount: float, interval: int) -> float:
    return round(amount * 365 / max(1, interval), 0) if interval > 45 else round(amount * 12, 0)


def subscription_watch(user_id: int, today: date | None = None, txns: list[dict] | None = None) -> dict:
    today = today or date.today()
    txns = insights.all_transactions(user_id) if txns is None else txns
    paid: dict[str, list[dict]] = {}
    for t in txns:
        name = insights._subscription_name(t["desc"]) if t["amount"] < 0 else None
        if name:
            paid.setdefault(name, []).append(t)
    active = {b["name"]: b for b in insights.recurring_bills(user_id, today, txns=txns) if b["kind"] == "subscription"}
    items, hints = [], []
    for name, rows in paid.items():
        rows = sorted(rows, key=lambda t: t["date"])
        last = rows[-1]
        amount = -last["amount"]
        if amount <= TRIAL_MAX:
            if (today - last["date"]).days <= 60:
                hints.append({"name": name, "amount": round(amount, 2), "date": last["date"].isoformat()})
            continue
        bill = active.get(name)
        if not bill:
            continue
        real = [t for t in rows if -t["amount"] > TRIAL_MAX]
        before = real[-2] if len(real) > 1 else None
        gap = (last["date"] - before["date"]).days if before else 30
        yearly_plan = 330 <= gap <= 400
        old = -before["amount"] if before else None
        steady = len(real) < 3 or abs(real[-3]["amount"] - real[-2]["amount"]) < 1  # the price really was the price
        rose = bool(old and name not in METERED and steady and (20 <= gap <= 45 or yearly_plan)
                    and amount >= old + 5 and amount >= old * 1.02)
        items.append({"key": bill["key"], "name": name, "amount": round(amount, 2), "next_date": bill["next_date"],
                      "days_left": bill["days_left"], "per_year": _yearly(amount, 365 if yearly_plan else 30),
                      "price_up": rose, "old_amount": round(old, 2) if rose else None,
                      "extra_per_year": _yearly(amount - old, 365 if yearly_plan else 30) if rose else None,
                      "since": last["date"].isoformat()})
    items.sort(key=lambda s: -s["per_year"])
    saved = trials(user_id, today)
    known = {t["name"].casefold() for t in saved}
    return {"subscriptions": items, "per_year": round(sum(s["per_year"] for s in items)), "trials": saved,
            "trial_hints": [h for h in hints if h["name"].casefold() not in known]}


def trials(user_id: int, today: date | None = None) -> list[dict]:
    today = today or date.today()
    rows = db.execute("SELECT id, name, ends_on, price, cycle FROM user_trials WHERE user_id=%s ORDER BY ends_on",
                      (user_id,), fetch=True) or []
    return [{"id": r["id"], "name": r["name"], "ends_on": r["ends_on"].isoformat(), "price": float(r["price"] or 0),
             "cycle": r["cycle"], "days_left": (r["ends_on"] - today).days} for r in rows if (today - r["ends_on"]).days <= 7]


def subscription_alerts(user_id: int, today: date | None = None, txns: list[dict] | None = None) -> list[dict]:
    today = today or date.today()
    watch = subscription_watch(user_id, today, txns)
    out = []
    for t in watch["trials"]:
        if t["days_left"] in (3, 2, 1, 0):
            when = "today" if t["days_left"] == 0 else "tomorrow" if t["days_left"] == 1 else f"in {t['days_left']} days"
            step = "last" if t["days_left"] <= 1 else "soon"
            price = f" Then it costs {inr(t['price'])} a {t['cycle']}." if t["price"] else ""
            out.append({"key": f"trial:{t['id']}:{step}", "title": f"{t['name']} trial ends {when}",
                        "body": f"Cancel it now if you don't want to pay.{price}", "url": "dashboard.html"})
    for s in watch["subscriptions"]:
        if s["price_up"] and (today - date.fromisoformat(s["since"])).days <= 14:
            out.append({"key": f"price:{s['name'][:40]}:{s['since'][:7]}", "title": f"{s['name']} costs more now",
                        "body": f"{inr(s['old_amount'])} became {inr(s['amount'])}. That's {inr(s['extra_per_year'])} more a year.",
                        "url": "dashboard.html"})
    return out


class TrialIn(BaseModel):
    name: Words = Field(min_length=2, max_length=60)
    ends_on: date
    price: float = Field(default=0, ge=0, le=1_000_000)
    cycle: str = Field(default="month", pattern=r"^(month|year)$")


@router.get("/subscriptions")
def get_subscriptions(current_user: dict = Depends(get_current_user)):
    return subscription_watch(current_user["id"])


@router.post("/subscriptions/trials")
def add_trial(body: TrialIn, current_user: dict = Depends(get_current_user)):
    uid, today = current_user["id"], date.today()
    if not today <= body.ends_on <= today + timedelta(days=400):
        raise HTTPException(400, detail="Choose the day the trial ends, from today up to a year ahead.")
    have = db.execute("SELECT COUNT(*) AS n FROM user_trials WHERE user_id=%s", (uid,), fetch=True)
    if have and int(have[0]["n"]) >= MAX_TRIALS:
        raise HTTPException(409, detail=f"{MAX_TRIALS} trials is the limit. Remove one first.")
    db.execute("INSERT INTO user_trials (user_id, name, ends_on, price, cycle) VALUES (%s,%s,%s,%s,%s)",
               (uid, re.sub(r"\s+", " ", body.name).strip(), body.ends_on, round(body.price, 2), body.cycle))
    return subscription_watch(uid)


@router.delete("/subscriptions/trials/{trial_id}")
def remove_trial(trial_id: int, current_user: dict = Depends(get_current_user)):
    db.execute("DELETE FROM user_trials WHERE id=%s AND user_id=%s", (trial_id, current_user["id"]))
    return subscription_watch(current_user["id"])

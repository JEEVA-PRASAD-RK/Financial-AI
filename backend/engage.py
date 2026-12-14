"""Habits that bring people back, and a share loop that brings new people.

* Daily streak: a day counts when spending stays inside the daily allowance
  (monthly budgets / days, or a little under the user's own usual day when
  no budgets are set). An over-budget day doesn't reset the streak; it cools
  it (halves it). A streak freeze, earned by inviting friends, absorbs one
  over-budget day, from the day it was earned. Days no statement covers are
  neither good nor bad: they are left out. Badges at 7, 30 and 100 days.
* Weekly challenges picked from the user's own habits ("No food delivery
  this weekend; you'd save about ₹1,400"). Checked against statement data
  when it covers the challenge window; after the window ends the user may
  also check in themselves. Household members can take one on together.
* Finace Wrapped: a month in percentages and counts only (never amounts),
  made to be shared, with the user's personal invite link.
* Invites: a friend who signs up with the link starts with a challenge, and
  both get a streak freeze.

Streak and challenge results are recomputed from the saved transactions, so
they stay right when a late statement arrives.
"""

from __future__ import annotations

import json
import re
import secrets
from datetime import date, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from . import db, insights
from .auth import get_current_user
from .rupees import inr

router = APIRouter()

BADGES = (7, 30, 100)
MAX_FREEZES = 50
STREAK_WINDOW_DAYS = 730  # long enough that a badge, once earned, stays
MEASURED_DAYS = 30  # "inside your daily budget X% of recent days"
# Paid once a month, whatever you do that day: not part of a daily budget.
MONTHLY_COSTS = insights.FIXED_CATEGORIES | {"Housing", "Rent"}
DELIVERY = re.compile(r"swiggy|zomato|eatsure|domino|pizza\s*hut|kfc|mcdonald|faasos|box8|behrouz|zepto\s*cafe|blinkit", re.I)
WATCH_CATEGORIES = ("Shopping", "Food & Dining", "Entertainment", "Transport")


def _inr(value: float) -> str:
    return inr(value)


def _round_to(value: float, step: int = 50) -> int:
    return int(max(step, round(value / step) * step))


# ── Shared data prep ────────────────────────────────────────────────────────
def _context(user_id: int) -> dict:
    txns = insights.all_transactions(user_id)
    bills = insights.recurring_bills(user_id, txns=txns) if txns else []
    bill_keys = {b["key"] for b in bills}
    debits = [t for t in txns if t["amount"] < 0 and t["cat"] not in MONTHLY_COSTS
              and not insights._is_recurring(t, bill_keys)]
    return {
        "txns": txns,
        "debits": debits,  # day-to-day spending: rent, loans and subscriptions left out
        "gaps": insights.data_gaps(user_id, txns) if txns else [],
        "data_end": max((t["date"] for t in txns), default=None),
        "data_start": min((t["date"] for t in txns), default=None),
    }


def _in_gap(day: date, gaps) -> bool:
    return any(a <= day <= b for a, b in gaps)


def _measured_days(ctx: dict, start: date, end: date) -> int:
    """Days between two dates that the statements really cover."""
    if end < start:
        return 0
    hidden = sum(max(0, (min(b, end) - max(a, start)).days + 1) for a, b in ctx.get("gaps") or [])
    return (end - start).days + 1 - hidden


def _budget_rows(user_id: int) -> list[dict]:
    return db.execute("SELECT category, amount FROM user_budgets WHERE user_id=%s", (user_id,), fetch=True) or []


def daily_allowance(user_id: int, ctx: dict) -> tuple[float, set | None, str]:
    """(allowance per day, categories that count or None for all, how it was set)."""
    budgets = [b for b in _budget_rows(user_id) if float(b["amount"] or 0) > 0 and b["category"] not in MONTHLY_COSTS]
    if budgets:
        return (sum(float(b["amount"]) for b in budgets) / 30.44,
                {b["category"] for b in budgets}, "budgets")
    if not ctx["debits"]:
        return 0.0, None, "none"
    span = max(7, _measured_days(ctx, ctx["data_start"], ctx["data_end"]))
    usual = sum(-t["amount"] for t in ctx["debits"]) / span
    # A touch under the usual day: reachable, but still a nudge.
    return max(100.0, round(usual * 0.95, 0)), None, "usual"


def _daily_spend(debits: list[dict], categories: set | None) -> dict[date, float]:
    out: dict[date, float] = {}
    for t in debits:
        if categories is None or t["cat"] in categories:
            out[t["date"]] = out.get(t["date"], 0.0) - t["amount"]
    return out


# ── Streak ──────────────────────────────────────────────────────────────────
def replay_streak(daily: dict[date, float], start: date, end: date, allowance: float, freezes, gaps=()) -> dict:
    """freezes: how many there are, or the days they were earned on."""
    earned = [date.min] * freezes if isinstance(freezes, int) else sorted(freezes)
    current = best = used = 0
    days: list[dict] = []
    best_by_month: dict[str, int] = {}
    day = start
    while day <= end:
        spent = round(daily.get(day, 0.0), 2)
        if _in_gap(day, gaps):
            days.append({"date": day.isoformat(), "spent": 0.0, "state": "unknown"})
            day += timedelta(days=1)
            continue
        if spent <= allowance:
            current += 1
            state = "under"
        elif used < len(earned) and earned[used] <= day:
            used += 1
            state = "frozen"  # a freeze kept the streak safe
        else:
            current //= 2
            state = "over"   # cools, doesn't reset
        best = max(best, current)
        key = day.strftime("%Y-%m")
        best_by_month[key] = max(best_by_month.get(key, 0), current)
        days.append({"date": day.isoformat(), "spent": spent, "state": state})
        day += timedelta(days=1)
    return {"current": current, "best": best, "freezes_used": used, "days": days, "best_by_month": best_by_month}


def _freezes(user_id: int) -> list[date]:
    """The days this person earned a streak freeze."""
    rows = db.execute("SELECT freeze_dates FROM user_settings WHERE user_id=%s", (user_id,), fetch=True)
    return sorted(date.fromisoformat(d) for d in str(rows[0]["freeze_dates"] or "").split(",") if d) if rows else []


def streak(user_id: int, today: date | None = None, ctx: dict | None = None) -> dict:
    today = today or date.today()
    ctx = ctx or _context(user_id)
    allowance, categories, basis = daily_allowance(user_id, ctx)
    earned = _freezes(user_id) or []
    freezes, gaps = len(earned), ctx.get("gaps") or []
    if not ctx["txns"] or basis == "none":
        return {"has_data": False, "current": 0, "best": 0, "freezes_left": freezes,
                "badges": [{"days": d, "earned": False} for d in BADGES], "next_badge": BADGES[0], "days": []}
    end = ctx["data_end"]
    start = max(ctx["data_start"], end - timedelta(days=STREAK_WINDOW_DAYS - 1))
    result = replay_streak(_daily_spend(ctx["debits"], categories), start, end, allowance, earned, gaps)
    measured = [d for d in result["days"] if d["state"] != "unknown"][-MEASURED_DAYS:]
    last_gap = max(gaps, default=None)
    last_state = result["days"][-1]["state"] if result["days"] else "under"
    next_badge = next((d for d in BADGES if result["best"] < d), None)
    return {
        "has_data": True,
        "current": result["current"],
        "best": result["best"],
        "status": {"under": "growing", "over": "cooling", "frozen": "frozen"}[last_state],
        "as_of": end.isoformat(),
        "lag_days": max(0, (today - end).days),
        "allowance": round(allowance, 2),
        "basis": basis,
        "freezes_left": max(0, freezes - result["freezes_used"]),
        "badges": [{"days": d, "earned": result["best"] >= d} for d in BADGES],
        "next_badge": next_badge,
        "days": result["days"][-14:],
        "measured_days": len(measured),
        "inside_rate": sum(d["state"] != "over" for d in measured) / len(measured) if measured else None,
        # Days with no statement: not counted, and worth asking for.
        "missing": {"from": last_gap[0].isoformat(), "to": last_gap[1].isoformat(),
                    "days": (last_gap[1] - last_gap[0]).days + 1} if last_gap else None,
        "best_by_month": result["best_by_month"],
    }


# ── Challenges ──────────────────────────────────────────────────────────────
def _window(kind: str, today: date) -> tuple[date, date]:
    if kind == "weekend":
        if today.weekday() == 6:          # Sunday: just today
            return today, today
        start = today if today.weekday() == 5 else today + timedelta(days=5 - today.weekday())
        return start, start + timedelta(days=1)
    return today, today + timedelta(days=6)


def suggestions(user_id: int, today: date | None = None, ctx: dict | None = None) -> list[dict]:
    today = today or date.today()
    ctx = ctx or _context(user_id)
    debits = ctx["debits"]
    ideas: list[dict] = []
    if debits:
        end = ctx["data_end"]
        recent = [t for t in debits if (end - t["date"]).days < 56]
        span_days = max(7, _measured_days(ctx, max(ctx["data_start"], end - timedelta(days=55)), end))
        weeks = span_days / 7
        delivery = [t for t in recent if DELIVERY.search(t["desc"])]
        weekend_delivery = sum(-t["amount"] for t in delivery if t["date"].weekday() >= 5) / weeks
        week_delivery = sum(-t["amount"] for t in delivery) / weeks
        if weekend_delivery >= 150:
            ideas.append({"template": "no_delivery_weekend", "window": "weekend",
                          "title": "No food delivery this weekend",
                          "detail": f"You usually spend about {_inr(weekend_delivery)} on delivery apps at weekends.",
                          "saving": _round_to(weekend_delivery), "rule": {"type": "merchant_zero", "pattern": DELIVERY.pattern}})
        if week_delivery >= 400:
            cap = _round_to(week_delivery * 0.5)
            ideas.append({"template": f"delivery_cap_{cap}", "window": "week",
                          "title": f"Food delivery under {_inr(cap)} this week",
                          "detail": f"Half your usual {_inr(week_delivery)} a week on Swiggy, Zomato and co.",
                          "saving": _round_to(week_delivery - cap), "rule": {"type": "merchant_cap", "pattern": DELIVERY.pattern, "cap": cap}})
        for cat in WATCH_CATEGORIES:
            weekly = sum(-t["amount"] for t in recent if t["cat"] == cat) / weeks
            if weekly >= 500:
                cap = _round_to(weekly * 0.7, 100)
                ideas.append({"template": f"cap_{re.sub(r'[^a-z]+', '_', cat.lower())}_{cap}", "window": "week",
                              "title": f"Keep {cat} under {_inr(cap)} this week",
                              "detail": f"That's 30% below your usual {_inr(weekly)} a week.",
                              "saving": _round_to(weekly - cap), "rule": {"type": "category_cap", "category": cat, "cap": cap}})
        usual_day = sum(-t["amount"] for t in recent) / span_days
    else:
        usual_day = 0
    ideas.append({"template": "no_spend_days_2", "window": "week", "title": "Two no-spend days this week",
                  "detail": "Pick any two days and spend nothing beyond bills. Packed lunch, home coffee, no carts.",
                  "saving": _round_to(usual_day * 2) if usual_day else 0,
                  "rule": {"type": "no_spend_days", "target": 2}})
    taken = {r["template"] for r in (db.execute(
        "SELECT template FROM user_challenges WHERE user_id=%s AND status IN ('active','invited')", (user_id,), fetch=True) or [])}
    out = []
    for idea in sorted(ideas, key=lambda i: -i["saving"]):
        if idea["template"] in taken:
            continue
        start, end = _window(idea["window"], today)
        out.append({**idea, "start_date": start.isoformat(), "end_date": end.isoformat()})
    return out[:4]


def evaluate(row: dict, ctx: dict, today: date) -> dict:
    """Progress for one challenge row, plus its resolved status."""
    rule = json.loads(row["rule_json"] or "{}")
    start, end = row["start_date"], row["end_date"]
    data_end, gaps = ctx["data_end"], ctx.get("gaps") or []
    # The result is only known when the statements cover every day of it...
    covered = bool(data_end and data_end >= end and _measured_days(ctx, start, end) == (end - start).days + 1)
    window = [t for t in ctx["debits"] if start <= t["date"] <= end]
    kind = rule.get("type")
    if kind == "merchant_zero":
        spent = sum(-t["amount"] for t in window if re.search(rule["pattern"], t["desc"], re.I))
        ok, progress = spent == 0, 1.0 if spent == 0 else 0.0
        note = "Nothing on delivery apps yet" if spent == 0 else f"{_inr(spent)} on delivery"
    elif kind in ("merchant_cap", "category_cap"):
        if kind == "merchant_cap":
            spent = sum(-t["amount"] for t in window if re.search(rule["pattern"], t["desc"], re.I))
        else:
            spent = sum(-t["amount"] for t in window if t["cat"] == rule["category"])
        cap = float(rule.get("cap") or 1)
        ok, progress = spent <= cap, min(1.0, spent / cap)
        note = f"{_inr(spent)} of {_inr(cap)}"
    else:  # no_spend_days
        target = int(rule.get("target") or 2)
        spend_days = {t["date"] for t in window}
        last = min(end, data_end) if data_end else start - timedelta(days=1)
        days = [start + timedelta(days=i) for i in range(max(0, (last - start).days + 1))]
        count = sum(1 for d in days if d not in spend_days and not _in_gap(d, gaps))
        ok, progress = count >= target, min(1.0, count / target)
        note = f"{count} of {target} no-spend days"
    # ...unless the days that are covered settle it already.
    settled = covered or (ok if kind == "no_spend_days" else not ok)
    status = row["status"]
    if status in ("active", "invited"):
        if today < start:
            status = "upcoming" if row["status"] == "active" else status
        elif data_end and data_end >= end and settled and row["status"] == "active":
            status = "completed" if ok else "failed"
        elif today > end and row["status"] == "active":
            status = "awaiting"
    return {"ok": ok, "progress": round(progress, 3), "note": note, "status": status,
            "covered_until": data_end.isoformat() if data_end else None}


def _row_payload(row: dict, ev: dict) -> dict:
    return {
        "id": row["id"], "title": row["title"], "template": row["template"], "saving": float(row["saving"] or 0),
        "start_date": row["start_date"].isoformat(), "end_date": row["end_date"].isoformat(),
        "status": ev["status"], "progress": ev["progress"], "note": ev["note"], "covered_until": ev["covered_until"],
        "self_reported": bool(row.get("self_reported")), "group_id": row.get("group_id"),
        "household": bool(row.get("household_id")),
    }


def challenges(user_id: int, today: date | None = None, ctx: dict | None = None) -> dict:
    today = today or date.today()
    ctx = ctx or _context(user_id)
    rows = db.execute(
        "SELECT * FROM user_challenges WHERE user_id=%s ORDER BY end_date DESC, id DESC LIMIT 60", (user_id,), fetch=True) or []
    active, invites, history = [], [], []
    for row in rows:
        ev = evaluate(row, ctx, today)
        if row["status"] == "active" and ev["status"] in ("completed", "failed"):
            db.execute("UPDATE user_challenges SET status=%s, resolved_at=NOW() WHERE id=%s AND status='active'",
                       (ev["status"], row["id"]))
        item = _row_payload(row, ev)
        if row.get("group_id"):
            item["members"] = [{"name": (m["full_name"] or "Member").split(" ")[0], "status": m["status"], "is_you": m["user_id"] == user_id}
                               for m in (db.execute(
                                   "SELECT c.user_id, c.status, u.full_name FROM user_challenges c JOIN users u ON u.id = c.user_id "
                                   "WHERE c.group_id=%s ORDER BY c.id", (row["group_id"],), fetch=True) or [])]
        if row["status"] == "invited":
            invites.append(item)
        elif ev["status"] in ("active", "upcoming", "awaiting"):
            active.append(item)
        elif row["status"] not in ("declined",):
            history.append(item)
    done = [h for h in history if h["status"] == "completed"]
    return {
        "active": active, "invites": invites, "history": history[:12],
        "suggestions": suggestions(user_id, today, ctx),
        "completed_count": len(done), "saved_total": round(sum(h["saving"] for h in done), 2),
    }


def reopen_challenges(user_id: int) -> None:
    """Judge again what was judged from wrong amounts; what the person checked in stays."""
    db.execute("UPDATE user_challenges SET status='active', resolved_at=NULL "
               "WHERE user_id=%s AND self_reported=0 AND status IN ('completed','failed')", (user_id,))
    idea = next((i for i in suggestions(user_id) if i["template"] == "no_spend_days_2"), None)
    ctx = _context(user_id)
    start = ctx["data_start"]
    if start and ctx["debits"]:
        usual_day = sum(-t["amount"] for t in ctx["debits"]) / max(7, _measured_days(ctx, start, ctx["data_end"]))
        db.execute("UPDATE user_challenges SET saving=%s WHERE user_id=%s AND template='no_spend_days_2' AND self_reported=0",
                   (idea["saving"] if idea else _round_to(usual_day * 2), user_id))


def _household_members(user_id: int) -> tuple[int | None, list[int]]:
    rows = db.execute("SELECT household_id FROM household_members WHERE user_id=%s", (user_id,), fetch=True)
    if not rows:
        return None, []
    hid = rows[0]["household_id"]
    others = [r["user_id"] for r in (db.execute(
        "SELECT user_id FROM household_members WHERE household_id=%s AND user_id<>%s", (hid, user_id), fetch=True) or [])]
    return hid, others


def start_challenge(user_id: int, idea: dict, with_household: bool = False) -> int:
    group_id = household_id = None
    others: list[int] = []
    if with_household:
        household_id, others = _household_members(user_id)
        if household_id is None:
            raise HTTPException(400, detail="Join or create a household first.")
        group_id = secrets.token_hex(8)
    with db.transaction() as cur:
        for uid, status in [(user_id, "active")] + [(o, "invited") for o in others]:
            cur.execute(
                "INSERT INTO user_challenges (user_id, group_id, household_id, template, title, rule_json, saving, "
                "start_date, end_date, status) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                (uid, group_id, household_id, idea["template"], idea["title"][:120], json.dumps(idea["rule"]),
                 idea["saving"], idea["start_date"], idea["end_date"], status))
            if uid == user_id:
                new_id = cur.lastrowid
    from .admin import record_event
    record_event(user_id, "challenge_accepted", idea["template"][:40])
    if others:
        try:
            from . import push
            name = (db.execute("SELECT full_name FROM users WHERE id=%s", (user_id,), fetch=True) or [{}])[0].get("full_name") or "Someone"
            push.notify_users(others, f"{name.split(' ')[0]} started a household challenge",
                              f"{idea['title']}. Join in?", "challenges.html", key=f"hh_invite:{group_id}")
        except Exception:
            pass
    return new_id


def _owned(user_id: int, challenge_id: int) -> dict:
    rows = db.execute("SELECT * FROM user_challenges WHERE id=%s AND user_id=%s", (challenge_id, user_id), fetch=True)
    if not rows:
        raise HTTPException(404, detail="Challenge not found.")
    return rows[0]


# ── Wrapped ─────────────────────────────────────────────────────────────────
def _month_key(d: date) -> str:
    return d.strftime("%Y-%m")


def wrapped(user_id: int, month: str | None = None, today: date | None = None, first_name: str = "") -> dict:
    today = today or date.today()
    ctx = _context(user_id)
    txns = ctx["txns"]
    if not txns:
        return {"available": False}
    data_end = ctx["data_end"]
    months = sorted({_month_key(t["date"]) for t in txns})
    if month and month not in months:
        raise HTTPException(404, detail="No statement data for that month.")
    if not month:
        # Latest month the data fully covers; otherwise the latest month.
        complete = [m for m in months if _month_end(m) <= data_end]
        month = complete[-1] if complete else months[-1]
    y, m = (int(x) for x in month.split("-"))
    prev = f"{y - (m == 1)}-{12 if m == 1 else m - 1:02d}"
    this = [t for t in txns if _month_key(t["date"]) == month]
    before = [t for t in txns if _month_key(t["date"]) == prev]
    income = sum(t["amount"] for t in this if t["amount"] > 0)
    spent = sum(-t["amount"] for t in this if t["amount"] < 0)
    stats: list[dict] = []
    if income > 0:
        rate = round((income - spent) / income * 100)
        stats.append({"big": f"{rate}%", "text": "of my income saved" if rate >= 0 else "more spent than earned"})

    def by_cat(rows, delivery=False):
        out: dict[str, float] = {}
        for t in rows:
            if t["amount"] < 0:
                key = "food delivery" if delivery and DELIVERY.search(t["desc"]) else t["cat"]
                out[key] = out.get(key, 0) - t["amount"]
        return out
    now_c, prev_c = by_cat(this, True), by_cat(before, True)
    drops = [(k, (now_c.get(k, 0) - v) / v * 100) for k, v in prev_c.items() if v >= 500]
    drops = [d for d in drops if d[1] <= -5]
    if drops:
        cat, change = min(drops, key=lambda d: d[1])
        stats.append({"big": f"{abs(round(change))}%", "text": f"less on {cat.lower() if cat == 'food delivery' else cat}"})
    s = streak(user_id, today, ctx)
    best_in_month = s.get("best_by_month", {}).get(month, 0) if s.get("has_data") else 0
    if best_in_month:
        stats.append({"big": str(best_in_month), "text": "day budget streak"})
    spend_days = {t["date"] for t in ctx["debits"] if _month_key(t["date"]) == month}
    last_day = min(_month_end(month), data_end)
    first_day = date(y, m, 1)
    no_spend = sum(1 for i in range((last_day - first_day).days + 1)
                   if first_day + timedelta(days=i) not in spend_days
                   and first_day + timedelta(days=i) >= ctx["data_start"]
                   and not _in_gap(first_day + timedelta(days=i), ctx.get("gaps") or []))
    if no_spend:
        stats.append({"big": str(no_spend), "text": "no-spend days"})
    done = db.execute(
        "SELECT COUNT(*) AS n FROM user_challenges WHERE user_id=%s AND status='completed' AND DATE_FORMAT(end_date,'%%Y-%%m')=%s",
        (user_id, month), fetch=True)
    if done and done[0]["n"]:
        stats.append({"big": str(done[0]["n"]), "text": "challenges completed"})
    # Day-to-day spending only: rent and subscriptions are fixed, not a story.
    daily_c = by_cat([t for t in ctx["debits"] if _month_key(t["date"]) == month], True)
    daily_total = sum(daily_c.values())
    if daily_total and daily_c:
        top, value = max(daily_c.items(), key=lambda kv: kv[1])
        stats.append({"big": f"{round(value / daily_total * 100)}%", "text": f"of everyday spending went to {top.lower() if top == 'food delivery' else top}"})
    headline = ("Saved like a pro" if income and (income - spent) / income >= 0.3 else
                "Spending under control" if drops else "Every month counts")
    return {
        "available": True, "month": month, "label": date(y, m, 1).strftime("%B %Y"), "name": first_name,
        "headline": headline, "stats": stats[:4], "months": months, "invite_code": ensure_referral_code(user_id),
    }


def _month_end(month: str) -> date:
    y, m = (int(x) for x in month.split("-"))
    return date(y + (m == 12), m % 12 + 1, 1) - timedelta(days=1)


# ── Invites ─────────────────────────────────────────────────────────────────
CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def ensure_referral_code(user_id: int) -> str:
    rows = db.execute("SELECT referral_code FROM users WHERE id=%s", (user_id,), fetch=True)
    if rows and rows[0]["referral_code"]:
        return rows[0]["referral_code"]
    for _ in range(5):
        code = "".join(secrets.choice(CODE_ALPHABET) for _ in range(8))
        try:
            db.execute("UPDATE users SET referral_code=%s WHERE id=%s AND referral_code IS NULL", (code, user_id))
        except Exception:
            continue  # rare collision with another user's code
        rows = db.execute("SELECT referral_code FROM users WHERE id=%s", (user_id,), fetch=True)
        if rows and rows[0]["referral_code"]:
            return rows[0]["referral_code"]
    raise HTTPException(500, detail="Could not create an invite code. Please try again.")


def referrer_for(code: str | None) -> int | None:
    if not isinstance(code, str):
        return None
    code = code.strip().upper()
    if not re.fullmatch(r"[A-Z0-9]{6,12}", code):
        return None
    rows = db.execute("SELECT id FROM users WHERE referral_code=%s AND is_verified=1", (code,), fetch=True)
    return rows[0]["id"] if rows else None


def _grant_freeze(user_id: int) -> None:
    db.execute("INSERT INTO user_settings (user_id, streak_freezes, freeze_dates) VALUES (%s, 1, CURDATE()) "
               "ON DUPLICATE KEY UPDATE freeze_dates=IF(streak_freezes >= %s, freeze_dates, "
               "CONCAT_WS(',', NULLIF(freeze_dates, ''), CURDATE())), streak_freezes=LEAST(streak_freezes + 1, %s)",
               (user_id, MAX_FREEZES, MAX_FREEZES))


def on_account_verified(user_id: int, today: date | None = None) -> None:
    """Invite rewards once a referred account proves its email (or signs up with Google)."""
    rows = db.execute("SELECT referred_by, referral_rewarded FROM users WHERE id=%s", (user_id,), fetch=True)
    if not rows or not rows[0]["referred_by"] or rows[0]["referral_rewarded"]:
        return
    with db.transaction() as cur:  # claim once, even if two requests race
        cur.execute("UPDATE users SET referral_rewarded=1 WHERE id=%s AND referral_rewarded=0", (user_id,))
        claimed = cur.rowcount == 1
    if not claimed:
        return
    _grant_freeze(user_id)
    _grant_freeze(rows[0]["referred_by"])
    starter = next(i for i in suggestions(user_id, today) if i["template"] == "no_spend_days_2")
    start_challenge(user_id, starter)


# ── Routes ──────────────────────────────────────────────────────────────────
class AcceptIn(BaseModel):
    template: str
    with_household: bool = False


@router.get("/streak")
def get_streak(current_user: dict = Depends(get_current_user)):
    return streak(current_user["id"])


@router.get("/challenges")
def get_challenges(current_user: dict = Depends(get_current_user)):
    ctx = _context(current_user["id"])
    hid, _ = _household_members(current_user["id"])
    return {**challenges(current_user["id"], ctx=ctx), "in_household": hid is not None}


@router.post("/challenges")
def accept_challenge(body: AcceptIn, current_user: dict = Depends(get_current_user)):
    # Recompute the offer on the server: the client only names which one.
    idea = next((i for i in suggestions(current_user["id"]) if i["template"] == body.template), None)
    if idea is None:
        raise HTTPException(404, detail="That challenge isn't available any more. Pick another one.")
    active = db.execute("SELECT COUNT(*) AS n FROM user_challenges WHERE user_id=%s AND status='active'",
                        (current_user["id"],), fetch=True)
    if active and active[0]["n"] >= 3:
        raise HTTPException(409, detail="Three challenges at once is the limit. Finish one first.")
    start_challenge(current_user["id"], idea, body.with_household)
    return get_challenges(current_user)


@router.post("/challenges/{challenge_id}/join")
def join_challenge(challenge_id: int, current_user: dict = Depends(get_current_user)):
    row = _owned(current_user["id"], challenge_id)
    if row["status"] != "invited":
        raise HTTPException(409, detail="You're already in this challenge.")
    db.execute("UPDATE user_challenges SET status='active' WHERE id=%s", (challenge_id,))
    return get_challenges(current_user)


@router.post("/challenges/{challenge_id}/decline")
def decline_challenge(challenge_id: int, current_user: dict = Depends(get_current_user)):
    row = _owned(current_user["id"], challenge_id)
    if row["status"] != "invited":
        raise HTTPException(409, detail="Only invitations can be declined.")
    db.execute("UPDATE user_challenges SET status='declined', resolved_at=NOW() WHERE id=%s", (challenge_id,))
    return get_challenges(current_user)


@router.post("/challenges/{challenge_id}/done")
def self_check_in(challenge_id: int, current_user: dict = Depends(get_current_user)):
    row = _owned(current_user["id"], challenge_id)
    if row["status"] != "active":
        raise HTTPException(409, detail="This challenge is already settled.")
    if date.today() <= row["end_date"]:
        raise HTTPException(409, detail="You can check in once the challenge has ended.")
    db.execute("UPDATE user_challenges SET status='completed', self_reported=1, resolved_at=NOW() WHERE id=%s", (challenge_id,))
    return get_challenges(current_user)


@router.post("/challenges/{challenge_id}/abandon")
def abandon_challenge(challenge_id: int, current_user: dict = Depends(get_current_user)):
    row = _owned(current_user["id"], challenge_id)
    if row["status"] not in ("active", "invited"):
        raise HTTPException(409, detail="This challenge is already settled.")
    db.execute("UPDATE user_challenges SET status='abandoned', resolved_at=NOW() WHERE id=%s", (challenge_id,))
    return get_challenges(current_user)


@router.get("/wrapped")
def get_wrapped(month: str | None = Query(default=None, pattern=r"^\d{4}-\d{2}$"),
                current_user: dict = Depends(get_current_user)):
    return wrapped(current_user["id"], month, first_name=(current_user.get("full_name") or "").split(" ")[0])


@router.get("/invite")
def get_invite(current_user: dict = Depends(get_current_user)):
    code = ensure_referral_code(current_user["id"])
    invited = db.execute("SELECT COUNT(*) AS n FROM users WHERE referred_by=%s AND is_verified=1",
                         (current_user["id"],), fetch=True)
    return {"code": code, "invited": invited[0]["n"] if invited else 0, "freezes": len(_freezes(current_user["id"]))}

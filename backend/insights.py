"""Read-side helpers over a user's saved data.

* Monthly income/expense totals across every saved statement (charts).
* Budget status for the latest statement (alerts).
* A compact plain-text summary of the user's finances that the AI Advisor
  gets in its system prompt, so it can answer "how am I doing?" with real
  numbers.
"""

from __future__ import annotations

import json
import logging
import re
from datetime import date, datetime, timedelta

from . import crypto, db

logger = logging.getLogger(__name__)

MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], start=1)}

# Saved statements, newest *period* first. A statement is as recent as the last
# transaction on it, not as recent as its upload: an old January–March statement
# uploaded today must not push April–June aside. Statements with no readable
# dates fall back to the day they were uploaded.
LATEST_FIRST = "ORDER BY COALESCE(period_end, DATE(uploaded_at)) DESC, uploaded_at DESC, id DESC"
KEEP_STATEMENTS = 12


def parse_txn_date(raw, fallback_year: int) -> date | None:
    """Parse the date formats our parsers and CSV pastes produce."""
    text = str(raw or "").strip()
    if not text:
        return None
    m = re.match(r"^(\d{4})-(\d{1,2})-(\d{1,2})", text)
    if m:
        y, mo, d = map(int, m.groups())
    else:
        m = re.match(r"^(\d{1,2})[/\-.](\d{1,2})[/\-.](\d{2,4})", text)
        if m:
            d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
            y = y + 2000 if y < 100 else y
        else:
            m = re.match(r"^(\d{1,2})[\s\-]([A-Za-z]{3})[A-Za-z]*[\s\-,']*(\d{2,4})?", text)
            if not m or m.group(2).lower() not in MONTHS:
                return None
            d, mo = int(m.group(1)), MONTHS[m.group(2).lower()]
            y = int(m.group(3)) if m.group(3) else fallback_year
            y = y + 2000 if y < 100 else y
    try:
        return date(y, mo, d)
    except ValueError:
        return None


def _upload_day(uploaded) -> date:
    if isinstance(uploaded, datetime):
        return uploaded.date()
    if isinstance(uploaded, date):
        return uploaded
    return date.today()


def statement_txn_date(raw, uploaded=None) -> date | None:
    """The date of a statement row. A date written without a year ("05 Mar")
    belongs to the latest such day on or before the upload, so a December
    statement uploaded in January lands in December of the year before."""
    day = _upload_day(uploaded)
    when = parse_txn_date(raw, day.year)
    if when and when > day + timedelta(days=1):
        earlier = parse_txn_date(raw, day.year - 1)
        if earlier and earlier != when:  # only years we guessed move back
            when = earlier
    return when


def statement_period(transactions, uploaded=None) -> tuple[date | None, date | None]:
    """First and last transaction day on a statement. Days after the upload
    (misread dates) don't count: they would make an old statement look new."""
    latest_possible = _upload_day(uploaded) + timedelta(days=1)
    days = [d for d in (statement_txn_date(t.get("date"), uploaded) for t in transactions or [] if isinstance(t, dict))
            if d and d <= latest_possible]
    return (min(days), max(days)) if days else (None, None)


def store_statement(cur, user_id: int, *, label: str, total_income, total_expense, transactions: list,
                    cat_totals_json: str, source: str = "upload") -> dict:
    """Insert a statement, then keep the KEEP_STATEMENTS with the newest
    periods. Returns {id, kept, period_start, period_end}; kept is False when
    the statement is older than every one already saved and the history is full."""
    start, end = statement_period(transactions)
    cur.execute(
        "INSERT INTO user_statements (user_id, period_label, total_income, total_expense, transactions_json,"
        " cat_totals_json, source, period_start, period_end) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)",
        (user_id, label, total_income, total_expense, crypto.seal(json.dumps(transactions)),
         cat_totals_json, source, start, end),
    )
    new_id = cur.lastrowid
    cur.execute(
        "DELETE FROM user_statements WHERE user_id=%s AND id NOT IN ("
        f" SELECT id FROM (SELECT id FROM user_statements WHERE user_id=%s {LATEST_FIRST} LIMIT %s) keep)",
        (user_id, user_id, KEEP_STATEMENTS),
    )
    kept = True
    if cur.rowcount:
        cur.execute("SELECT id FROM user_statements WHERE id=%s", (new_id,))
        kept = bool(cur.fetchall())
    return {"id": new_id, "kept": kept, "period_start": start, "period_end": end}


def backfill_statement_periods(batch: int = 200) -> int:
    """Work out period_start/period_end for statements saved before those
    columns existed. Safe to rerun; rows with no readable dates stay empty."""
    done, last_id = 0, 0
    while True:
        rows = db.execute(
            "SELECT id, uploaded_at, transactions_json FROM user_statements "
            "WHERE period_end IS NULL AND id > %s ORDER BY id LIMIT %s",
            (last_id, batch), fetch=True,
        ) or []
        if not rows:
            break
        for row in rows:
            last_id = row["id"]
            start, end = statement_period(_transactions(row), row.get("uploaded_at"))
            if end:
                db.execute("UPDATE user_statements SET period_start=%s, period_end=%s WHERE id=%s",
                           (start, end, row["id"]))
                done += 1
    if done:
        logger.info("Worked out the dates of %s saved statement(s).", done)
    return done


def _statements(user_id: int, limit: int = KEEP_STATEMENTS) -> list[dict]:
    return db.execute(
        "SELECT id, uploaded_at, period_label, period_start, period_end, transactions_json, cat_totals_json,"
        f" total_income, total_expense FROM user_statements WHERE user_id=%s {LATEST_FIRST} LIMIT %s",
        (user_id, limit), fetch=True,
    ) or []


def _transactions(row: dict) -> list[dict]:
    try:
        items = crypto.open_json(row.get("transactions_json"), [])
    except ValueError:
        return []
    return [t for t in items if isinstance(t, dict)]


def _signed_amount(txn: dict) -> float:
    try:
        amount = float(txn.get("amount", 0) or 0)
    except (TypeError, ValueError):
        amount = 0.0
    kind = str(txn.get("type") or "").lower()
    if kind == "debit" and amount > 0:
        amount = -amount
    if kind == "credit" and amount < 0:
        amount = -amount
    return amount


def monthly_totals(user_id: int, months: int = 6) -> list[dict]:
    """Income/expense per calendar month across statements and manual entries."""
    buckets: dict[str, dict] = {}
    for txn in all_transactions(user_id):
        bucket = buckets.setdefault(txn["date"].strftime("%Y-%m"), {"income": 0.0, "expense": 0.0, "count": 0})
        if txn["amount"] >= 0:
            bucket["income"] += txn["amount"]
        else:
            bucket["expense"] += -txn["amount"]
        bucket["count"] += 1
    ordered = sorted(buckets.items())[-months:]
    return [{"month": k, "income": round(v["income"], 2), "expense": round(v["expense"], 2), "count": v["count"]}
            for k, v in ordered]


def latest_category_totals(user_id: int) -> dict[str, float]:
    rows = _statements(user_id, limit=1)
    if not rows:
        return {}
    try:
        totals = json.loads(rows[0].get("cat_totals_json") or "{}")
    except ValueError:
        return {}
    return {str(k): float(v or 0) for k, v in totals.items() if isinstance(v, (int, float, str))}


def budget_status(user_id: int) -> list[dict]:
    budgets = db.execute("SELECT category, amount FROM user_budgets WHERE user_id=%s", (user_id,), fetch=True) or []
    spent = latest_category_totals(user_id)
    status = []
    for row in budgets:
        limit = float(row["amount"] or 0)
        if limit <= 0:
            continue
        used = float(spent.get(row["category"], 0) or 0)
        status.append({"category": row["category"], "limit": limit, "spent": round(used, 2),
                       "pct": round(used / limit * 100) if limit else 0})
    return sorted(status, key=lambda s: -s["pct"])


def _inr(value) -> str:
    try:
        return f"₹{float(value):,.0f}"
    except (TypeError, ValueError):
        return "unknown"


def financial_context(user_id: int) -> str:
    """Plain-text snapshot of the user's saved finances for the AI prompt."""
    lines: list[str] = []
    statements = _statements(user_id, limit=1)
    if statements:
        s = statements[0]
        if s.get("period_end"):
            when = f"{s['period_start'].strftime('%d %b %Y')} to {s['period_end'].strftime('%d %b %Y')}"
        else:
            when = f"uploaded {s['uploaded_at'].strftime('%d %b %Y')}" if s.get("uploaded_at") else "date unknown"
        lines.append(
            f"Latest bank statement ({s.get('period_label') or 'uploaded'}, {when}): "
            f"credits {_inr(s.get('total_income'))}, debits {_inr(s.get('total_expense'))}."
        )
        top = sorted(latest_category_totals(user_id).items(), key=lambda kv: -kv[1])[:6]
        if top:
            lines.append("Top spending categories: " + ", ".join(f"{k} {_inr(v)}" for k, v in top) + ".")
    trend = monthly_totals(user_id, months=3)
    if len(trend) > 1:
        lines.append("Recent months (income/expense): " + "; ".join(
            f"{m['month']} {_inr(m['income'])}/{_inr(m['expense'])}" for m in trend) + ".")
    budgets = budget_status(user_id)
    if budgets:
        lines.append("Budgets (spent of limit): " + ", ".join(
            f"{b['category']} {_inr(b['spent'])} of {_inr(b['limit'])} ({b['pct']}%)" for b in budgets[:8]) + ".")
    nw = db.execute(
        "SELECT entry_type, category, name, current_value, raw_meta FROM assets_liabilities WHERE user_id=%s",
        (user_id,), fetch=True,
    ) or []
    if nw:
        assets = sum(float(r["current_value"] or 0) for r in nw if r["entry_type"] == "asset")
        debts = [r for r in nw if r["entry_type"] == "liability"]
        liabilities = sum(float(r["current_value"] or 0) for r in debts)
        lines.append(f"Net worth: assets {_inr(assets)}, liabilities {_inr(liabilities)}, net {_inr(assets - liabilities)}.")
        emis = []
        for r in sorted(debts, key=lambda r: -float(r["current_value"] or 0))[:5]:
            try:
                emi = float(json.loads(r.get("raw_meta") or "{}").get("emi_amount") or 0)
            except (ValueError, TypeError, AttributeError):
                emi = 0
            emis.append(f"{r['name']} ({r['category']}) outstanding {_inr(r['current_value'])}"
                        + (f", EMI {_inr(emi)}/month" if emi else ""))
        if emis:
            lines.append("Loans and dues: " + "; ".join(emis) + ".")
    goals = db.execute("SELECT name, target, saved FROM user_goals WHERE user_id=%s ORDER BY sort_order LIMIT 6",
                       (user_id,), fetch=True) or []
    if goals:
        lines.append("Savings goals: " + ", ".join(
            f"{g['name']} {_inr(g['saved'])} of {_inr(g['target'])}" for g in goals) + ".")
    return "\n".join(f"- {line}" for line in lines)


# ── Transactions across statements ──────────────────────────────────────────
def all_transactions(user_id: int) -> list[dict]:
    """Every saved transaction once (statements overlap), oldest first.

    Each item: {date, desc, amount (signed), cat}.
    """
    seen: set[tuple] = set()
    out: list[dict] = []
    for row in _statements(user_id):
        for txn in _transactions(row):
            when = statement_txn_date(txn.get("date"), row.get("uploaded_at"))
            if when is None:
                continue
            amount = _signed_amount(txn)
            desc = str(txn.get("desc") or txn.get("description") or "").strip()
            key = (when.isoformat(), desc[:60], round(amount, 2))
            if key in seen or not amount:
                continue
            seen.add(key)
            out.append({"date": when, "desc": desc, "amount": amount, "cat": str(txn.get("cat") or "Others"),
                        "source": "statement"})
    # SMS, receipts, manual and e-mail-alert rows. A row the statement already
    # has (same amount within a day) is the same payment: count it once.
    on_statement = {(t["date"].toordinal() + shift, round(t["amount"], 2)) for t in out for shift in (-1, 0, 1)}
    for row in _manual_rows(user_id):
        amount = round(float(row["amount"]), 2)
        if (row["txn_date"].toordinal(), amount) in on_statement:
            continue
        out.append({"date": row["txn_date"], "desc": row["description"], "amount": amount,
                    "cat": row["category"] or "Others", "source": row["source"], "manual_id": row["id"]})
    return sorted(out, key=lambda t: t["date"])


def _manual_rows(user_id: int) -> list[dict]:
    try:
        return db.execute(
            "SELECT id, txn_date, description, amount, category, source FROM manual_transactions "
            "WHERE user_id=%s ORDER BY txn_date DESC LIMIT 2000", (user_id,), fetch=True) or []
    except Exception:  # table not there yet (older schema)
        return []


# ── Bills and subscriptions ─────────────────────────────────────────────────
SUBSCRIPTION_HINTS = {
    "netflix": "Netflix", "spotify": "Spotify", "hotstar": "Disney+ Hotstar", "jiohotstar": "JioHotstar",
    "prime": "Amazon Prime", "youtube": "YouTube Premium", "zee5": "ZEE5", "sonyliv": "SonyLIV",
    "apple": "Apple", "google": "Google One", "airtel": "Airtel", "jio": "Jio", "vodafone": "Vi",
    "bsnl": "BSNL", "act": "ACT Fibernet", "tatasky": "Tata Play", "tata play": "Tata Play",
    "swiggy one": "Swiggy One", "zomato gold": "Zomato Gold", "cult": "cult.fit", "lic": "LIC premium",
}
_NOISE = {"upi", "dr", "cr", "neft", "imps", "rtgs", "pos", "ach", "nach", "by", "to", "from", "transfer",
          "payment", "ref", "txn", "trf", "ecs", "mb", "ib", "inb", "debit", "credit", "card", "the", "and",
          "ltd", "pvt", "limited", "india", "private", "bill", "online",
          # month names, so "RENT SEPT" and "RENT OCT" are the same payee
          "jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "sept", "oct", "nov", "dec",
          "january", "february", "march", "april", "june", "july", "august", "september", "october",
          "november", "december"}


def merchant_of(desc: str) -> str:
    words = [w for w in re.split(r"[^a-z]+", (desc or "").lower()) if len(w) >= 3 and w not in _NOISE]
    return " ".join(words[:2])


def _subscription_name(desc: str) -> str | None:
    text = (desc or "").lower()
    for hint, name in SUBSCRIPTION_HINTS.items():
        if re.search(r"\b" + re.escape(hint) + r"\b", text):
            return name
    return None


def recurring_bills(user_id: int, today: date | None = None) -> list[dict]:
    """Debits that repeat every month (or are known subscriptions), with the next due date."""
    today = today or date.today()
    groups: dict[str, list[dict]] = {}
    for txn in all_transactions(user_id):
        if txn["amount"] >= 0:
            continue
        name = _subscription_name(txn["desc"])
        key = ("sub:" + name) if name else merchant_of(txn["desc"])
        if key:
            groups.setdefault(key, []).append({**txn, "name": name})
    bills = []
    for key, items in groups.items():
        items.sort(key=lambda t: t["date"])
        amounts = [-t["amount"] for t in items]
        last = items[-1]
        known = key.startswith("sub:")
        gaps = [(b["date"] - a["date"]).days for a, b in zip(items, items[1:])]
        monthly_gaps = [g for g in gaps if 25 <= g <= 35]
        similar = max(amounts) <= min(amounts) * 1.2 if amounts else False
        if not known and not (monthly_gaps and similar and len(items) >= 2):
            continue
        interval = round(sum(monthly_gaps) / len(monthly_gaps)) if monthly_gaps else 30
        next_date = last["date"]
        while next_date < today:
            next_date = date.fromordinal(next_date.toordinal() + interval)
        if (next_date - last["date"]).days > 100:
            continue  # stopped paying a while ago
        label = last["name"] or " ".join(w.capitalize() for w in key.split()) or "Bill"
        bills.append({
            "key": key,
            "name": label,
            "category": last["cat"],
            "amount": round(amounts[-1], 2),
            "last_date": last["date"].isoformat(),
            "next_date": next_date.isoformat(),
            "days_left": (next_date - today).days,
            "kind": "subscription" if known else "bill",
            "seen": len(items),
        })
    return sorted(bills, key=lambda b: (b["days_left"], -b["amount"]))


# ── Forecast ────────────────────────────────────────────────────────────────
def _days_in_month(d: date) -> int:
    nxt = date(d.year + (d.month == 12), d.month % 12 + 1, 1)
    return (nxt - date(d.year, d.month, 1)).days


def spending_forecast(user_id: int) -> dict | None:
    """'At this pace you'll spend ₹X this month', for the latest month in the data."""
    txns = all_transactions(user_id)
    if not txns:
        return None
    last_day = max(t["date"] for t in txns)
    month = (last_day.year, last_day.month)
    in_month = [t for t in txns if (t["date"].year, t["date"].month) == month]
    spent = sum(-t["amount"] for t in in_month if t["amount"] < 0)
    income = sum(t["amount"] for t in in_month if t["amount"] > 0)
    days = _days_in_month(last_day)
    elapsed = max(1, last_day.day)
    projected = spent if elapsed >= days else spent / elapsed * days
    prev = (month[0] - (month[1] == 1), 12 if month[1] == 1 else month[1] - 1)
    prev_spent = sum(-t["amount"] for t in txns if (t["date"].year, t["date"].month) == prev and t["amount"] < 0)
    return {
        "month": f"{month[0]}-{month[1]:02d}",
        "spent": round(spent, 2),
        "income": round(income, 2),
        "projected": round(projected, 2),
        "day": elapsed,
        "days_in_month": days,
        "complete": elapsed >= days - 1,
        "last_month": round(prev_spent, 2) if prev_spent else None,
    }


# ── Goals: what to save to get there on time ───────────────────────────────
def goal_plan(target: float, saved: float, target_date: date | None, today: date | None = None) -> dict:
    today = today or date.today()
    remaining = max(0.0, float(target or 0) - float(saved or 0))
    plan = {"remaining": round(remaining, 2), "done": remaining <= 0 and float(target or 0) > 0}
    if target_date and remaining > 0:
        days = (target_date - today).days
        months = max(1.0, days / 30.44)
        weeks = max(1.0, days / 7)
        plan.update({
            "days_left": days,
            "monthly": round(remaining / months, 0),
            "weekly": round(remaining / weeks, 0),
            "overdue": days < 0,
        })
    return plan


# ── Festival-season saving tips (dates are the usual observance dates) ────
FESTIVALS = [
    ("2026-01-14", "Pongal & Makar Sankranti"), ("2026-03-04", "Holi"), ("2026-03-20", "Eid al-Fitr"),
    ("2026-04-20", "Akshaya Tritiya"), ("2026-08-26", "Onam"), ("2026-08-28", "Raksha Bandhan"),
    ("2026-09-14", "Ganesh Chaturthi"), ("2026-10-20", "Dussehra"), ("2026-11-08", "Diwali"),
    ("2026-12-25", "Christmas"), ("2027-01-14", "Pongal & Makar Sankranti"), ("2027-03-10", "Eid al-Fitr"),
    ("2027-03-22", "Holi"), ("2027-05-09", "Akshaya Tritiya"), ("2027-08-17", "Raksha Bandhan"),
    ("2027-09-04", "Ganesh Chaturthi"), ("2027-10-09", "Dussehra"), ("2027-10-29", "Diwali"),
    ("2027-12-25", "Christmas"),
]
FESTIVAL_TIPS = {
    "Diwali": "Gifts, sweets, travel and sales add up fast. Start a small Diwali fund now so it doesn't land on a credit card.",
    "Akshaya Tritiya": "Thinking of gold? Compare digital gold or a Sovereign Gold Bond with jewellery making charges first.",
    "Christmas": "Year-end sales and trips are tempting. Set a gift and party budget before the season starts.",
    "Dussehra": "Navratri shopping and travel pile up. Decide a festival budget now and stick to UPI so you can track it.",
}


def festival_tip(monthly_spend: float, today: date | None = None) -> dict | None:
    today = today or date.today()
    for raw, name in FESTIVALS:
        day = date.fromisoformat(raw)
        days = (day - today).days
        if 0 <= days <= 45:
            weekly = max(100, round(monthly_spend * 0.08 / max(1, days / 7), -1)) if monthly_spend else 500
            tip = FESTIVAL_TIPS.get(name, f"{name} usually means extra spending on gifts, food and travel. Plan a small budget for it now.")
            return {"festival": name, "date": raw, "days": days, "weekly": weekly, "tip": tip}
    return None


# ── Home "money pulse" ──────────────────────────────────────────────────────
def _is_recurring(txn: dict, bill_keys: set[str]) -> bool:
    name = _subscription_name(txn["desc"])
    return (("sub:" + name) if name else merchant_of(txn["desc"])) in bill_keys


def _week_category_change(txns: list[dict], bill_keys: set[str] | None = None) -> dict | None:
    """Biggest category change, last 7 days vs the 7 before (within the data).

    Monthly bills are left out: rent landing in one week and not the other is
    not a change in habits.
    """
    if bill_keys:
        txns = [t for t in txns if not _is_recurring(t, bill_keys)]
    if not txns:
        return None
    end = max(t["date"] for t in txns)
    cut1 = end.toordinal() - 7
    cut2 = cut1 - 7
    now_week: dict[str, float] = {}
    prev_week: dict[str, float] = {}
    for t in txns:
        if t["amount"] >= 0:
            continue
        o = t["date"].toordinal()
        bucket = now_week if o > cut1 else prev_week if o > cut2 else None
        if bucket is not None:
            bucket[t["cat"]] = bucket.get(t["cat"], 0) + -t["amount"]
    best = None
    for cat, before in prev_week.items():
        if before < 200:
            continue
        after = now_week.get(cat, 0.0)
        change = (after - before) / before * 100
        if best is None or abs(change) > abs(best["change"]):
            best = {"category": cat, "change": round(change), "this_week": round(after, 2), "last_week": round(before, 2)}
    return best


def money_pulse(user_id: int, first_name: str = "") -> dict:
    txns = all_transactions(user_id)
    forecast = spending_forecast(user_id)
    budgets = budget_status(user_id)
    limit_total = sum(b["limit"] for b in budgets)
    spent_total = sum(b["spent"] for b in budgets)
    all_bills = recurring_bills(user_id)
    bills = [b for b in all_bills if b["days_left"] <= 10]
    goals = db.execute("SELECT name, target, saved, target_date FROM user_goals WHERE user_id=%s ORDER BY sort_order LIMIT 6",
                       (user_id,), fetch=True) or []
    cards: list[dict] = []

    change = _week_category_change(txns, {b["key"] for b in all_bills})
    if change and abs(change["change"]) >= 10:
        less = change["change"] < 0
        cards.append({
            "kind": "good" if less else "watch", "icon": "📉" if less else "📈",
            "title": f"{abs(change['change'])}% {'less' if less else 'more'} on {change['category']}",
            "body": f"{_inr(change['this_week'])} in the last week vs {_inr(change['last_week'])} the week before.",
        })
    if bills:
        b = bills[0]
        when = "today" if b["days_left"] == 0 else "tomorrow" if b["days_left"] == 1 else f"in {b['days_left']} days"
        cards.append({"kind": "info", "icon": "🔔", "title": f"{b['name']} renews {when}",
                      "body": f"About {_inr(b['amount'])}. " + (f"{len(bills) - 1} more bill(s) due soon." if len(bills) > 1 else "")})
    monthly_spend = forecast["projected"] if forecast else 0
    festival = festival_tip(monthly_spend)
    if festival:
        cards.append({"kind": "festive", "icon": "🪔" if festival["festival"] == "Diwali" else "🎉",
                      "title": f"{festival['festival']} is {festival['days']} days away",
                      "body": f"{festival['tip']} Try {_inr(festival['weekly'])} a week."})
    for g in goals:
        plan = goal_plan(float(g["target"] or 0), float(g["saved"] or 0), g.get("target_date"))
        if plan.get("monthly"):
            cards.append({"kind": "info", "icon": "🎯", "title": f"{_inr(plan['monthly'])}/month for {g['name']}",
                          "body": f"That's about {_inr(plan['weekly'])} a week to reach {_inr(g['target'])} on time."})
            break
    if forecast and not forecast["complete"] and forecast["spent"] > 0:
        over = forecast["last_month"] and forecast["projected"] > forecast["last_month"] * 1.05
        cards.append({
            "kind": "watch" if over else "info", "icon": "🔮",
            "title": f"On pace for {_inr(forecast['projected'])} this month",
            "body": (f"{_inr(forecast['spent'])} spent by day {forecast['day']}"
                     + (f"; last month was {_inr(forecast['last_month'])}." if forecast["last_month"] else ".")),
        })
    if not cards:
        cards.append({"kind": "info", "icon": "📄", "title": "Add a bank statement",
                      "body": "Upload a statement on the Dashboard and Finace will spot trends, bills and savings for you."})
    return {
        "name": first_name,
        "month": forecast["month"] if forecast else None,
        "income": forecast["income"] if forecast else 0,
        "spent": forecast["spent"] if forecast else 0,
        "net": round((forecast["income"] - forecast["spent"]), 2) if forecast else 0,
        "budget": {"limit": round(limit_total, 2), "spent": round(spent_total, 2),
                   "pct": round(spent_total / limit_total * 100) if limit_total else None},
        "forecast": forecast,
        "cards": cards[:3],
        "has_data": bool(txns),
    }

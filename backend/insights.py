"""Read-side helpers over a user's saved data.

* Monthly income/expense totals across every saved statement (charts).
* Budget status for the latest statement (alerts).
* A compact plain-text summary of the user's finances that the AI Advisor
  gets in its system prompt, so it can answer "how am I doing?" with real
  numbers.
"""

from __future__ import annotations

import json
import re
from datetime import date, datetime

from . import db

MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], start=1)}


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


def _statements(user_id: int, limit: int = 12) -> list[dict]:
    return db.execute(
        "SELECT id, uploaded_at, period_label, transactions_json, cat_totals_json, total_income, total_expense "
        "FROM user_statements WHERE user_id=%s ORDER BY uploaded_at DESC, id DESC LIMIT %s",
        (user_id, limit), fetch=True,
    ) or []


def _transactions(row: dict) -> list[dict]:
    try:
        items = json.loads(row.get("transactions_json") or "[]")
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
    """Income/expense per calendar month across saved statements (deduplicated)."""
    seen: set[tuple] = set()
    buckets: dict[str, dict] = {}
    for row in _statements(user_id):
        fallback_year = (row.get("uploaded_at") or datetime.now()).year
        for txn in _transactions(row):
            when = parse_txn_date(txn.get("date"), fallback_year)
            if when is None:
                continue
            amount = _signed_amount(txn)
            key = (when.isoformat(), str(txn.get("desc") or "")[:60], round(amount, 2))
            if key in seen:
                continue  # the same transaction appears in overlapping statements
            seen.add(key)
            bucket = buckets.setdefault(when.strftime("%Y-%m"), {"income": 0.0, "expense": 0.0, "count": 0})
            if amount >= 0:
                bucket["income"] += amount
            else:
                bucket["expense"] += -amount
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
        lines.append(
            f"Latest bank statement ({s.get('period_label') or 'uploaded'}, "
            f"{s['uploaded_at'].strftime('%d %b %Y') if s.get('uploaded_at') else 'date unknown'}): "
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

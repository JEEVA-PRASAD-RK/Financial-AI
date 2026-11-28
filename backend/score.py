"""Finace Score: one number (300-900) for financial health.

Five parts, each scored 0-1 and weighted:
  savings rate          25%   0% saved → 0, 30%+ → full
  emergency fund        20%   liquid savings ÷ monthly spending; 6+ months → full
  debt load             20%   EMIs ÷ income; ≤10% → full, ≥50% → 0
  insurance             15%   health + life cover (profile answer, premiums seen)
  spending consistency  20%   share of days inside the daily allowance (streak data)

score = 300 + 600 × weighted total. "Fix first" is the part with the most
points still available, with the action and roughly how many points it adds.
A snapshot per month gives "+12 since last month".
"""

from __future__ import annotations

import json
import re
from datetime import date

from fastapi import APIRouter, Depends

from . import db, engage, insights
from .auth import get_current_user

router = APIRouter()

WEIGHTS = {"savings": 0.25, "emergency": 0.20, "debt": 0.20, "insurance": 0.15, "consistency": 0.20}
LIQUID = re.compile(r"cash|saving|bank|fixed deposit|\bfd\b|liquid|recurring", re.I)
INSURANCE_TXN = re.compile(r"insurance|lic\b|star health|care health|niva bupa|hdfc ergo|icici lombard|tata aig|max life|policy ?bazaar|premium", re.I)
BANDS = [(800, "Excellent"), (700, "Good"), (580, "Fair"), (0, "Needs work")]


def _clamp(x: float) -> float:
    return max(0.0, min(1.0, x))


def _profile(user_id: int) -> dict:
    rows = db.execute("SELECT * FROM user_profiles WHERE user_id=%s", (user_id,), fetch=True)
    return rows[0] if rows else {}


def components(user_id: int, today: date | None = None) -> dict:
    today = today or date.today()
    profile = _profile(user_id)
    txns = insights.all_transactions(user_id)
    months = insights.monthly_totals(user_id, months=4)
    complete = [m for m in months if m["month"] < today.strftime("%Y-%m")] or months
    income = sum(m["income"] for m in complete) / len(complete) if complete else 0
    spend = sum(m["expense"] for m in complete) / len(complete) if complete else 0
    income = income or float(profile.get("monthly_income") or 0)
    spend = spend or float(profile.get("monthly_expense") or 0)
    parts: dict[str, dict] = {}

    rate = (income - spend) / income if income else None
    parts["savings"] = {
        "value": _clamp((rate or 0) / 0.30) if rate is not None else 0.0,
        "detail": f"Saving {round(rate * 100)}% of income" if rate is not None else "Add income and spending to see this",
        "action": "Move a fixed amount to savings on payday so you aim for 20–30% of income.",
        "known": rate is not None,
    }

    nw = db.execute("SELECT entry_type, category, name, current_value, raw_meta FROM assets_liabilities WHERE user_id=%s",
                    (user_id,), fetch=True) or []
    liquid = sum(float(r["current_value"] or 0) for r in nw if r["entry_type"] == "asset" and LIQUID.search(f"{r['category']} {r['name']}"))
    months_cover = liquid / spend if spend else None
    if months_cover is None or (not liquid and profile.get("emergency_fund")):
        answer = str(profile.get("emergency_fund") or "").lower()
        months_cover = 7 if "6+" in answer else 4.5 if "3-6" in answer else 1.5 if "working" in answer else 0 if answer else None
    parts["emergency"] = {
        "value": _clamp((months_cover or 0) / 6),
        "detail": f"{months_cover:.1f} months of spending put aside" if months_cover is not None else "Add savings in Net Worth",
        "action": "Build an emergency fund of 6 months' spending in a savings account or liquid fund.",
        "known": months_cover is not None,
    }

    emi = 0.0
    for r in nw:
        if r["entry_type"] == "liability":
            try:
                emi += float(json.loads(r.get("raw_meta") or "{}").get("emi_amount") or 0)
            except (ValueError, TypeError, AttributeError):
                pass
    if not emi and txns:
        recent = [t for t in txns if t["amount"] < 0 and t["cat"] == "Loan / EMI" and (txns[-1]["date"] - t["date"]).days < 31]
        emi = sum(-t["amount"] for t in recent)
    ratio = emi / income if income else None
    parts["debt"] = {
        "value": 1.0 if ratio is not None and ratio <= 0.10 else _clamp((0.50 - (ratio or 0)) / 0.40) if ratio is not None else 0.6,
        "detail": f"EMIs take {round(ratio * 100)}% of income" if ratio is not None else "No income data yet",
        "action": "Keep EMIs under 30% of income: prepay the costliest loan first and avoid new EMIs.",
        "known": ratio is not None,
    }

    answer = str(profile.get("has_insurance") or "").lower()
    paid = any(INSURANCE_TXN.search(t["desc"]) for t in txns if t["amount"] < 0)
    cover = 1.0 if "both" in answer else 0.6 if "yes" in answer else 0.0 if answer == "no" else 0.4 if paid else 0.0
    if paid and cover < 1.0:
        cover = min(1.0, cover + 0.3)
    parts["insurance"] = {
        "value": cover,
        "detail": {1.0: "Health and life cover", 0.6: "One kind of cover", 0.0: "No cover recorded"}.get(round(cover, 1), "Some cover seen"),
        "action": "Get health insurance (₹5–10 lakh family floater) and term life cover of about 10× yearly income.",
        "known": bool(answer) or paid,
    }

    streak = engage.streak(user_id, today)
    days = streak.get("days") or []
    if days:
        under = sum(1 for d in days if d["state"] != "over") / len(days)
    else:
        under = None
    parts["consistency"] = {
        "value": under if under is not None else 0.5,
        "detail": f"Inside your daily budget {round(under * 100)}% of recent days" if under is not None else "Add statements to measure",
        "action": "Set budgets and keep your streak going: steady days count more than one perfect week.",
        "known": under is not None,
    }
    return parts


def band(score: int) -> str:
    return next(name for floor, name in BANDS if score >= floor)


def compute(user_id: int, today: date | None = None) -> dict:
    today = today or date.today()
    parts = components(user_id, today)
    total = sum(WEIGHTS[k] * parts[k]["value"] for k in WEIGHTS)
    score = int(round(300 + 600 * total))
    gaps = sorted(((k, WEIGHTS[k] * (1 - parts[k]["value"]) * 600) for k in WEIGHTS), key=lambda kv: -kv[1])
    fix_key, gain = gaps[0]
    month = today.strftime("%Y-%m")
    payload = {k: {"points": round(WEIGHTS[k] * parts[k]["value"] * 600), "max": round(WEIGHTS[k] * 600),
                   "detail": parts[k]["detail"], "known": parts[k]["known"]} for k in WEIGHTS}
    try:
        db.execute("INSERT INTO finace_scores (user_id, month, score, components_json) VALUES (%s,%s,%s,%s) "
                   "ON DUPLICATE KEY UPDATE score=VALUES(score), components_json=VALUES(components_json)",
                   (user_id, month, score, json.dumps(payload)))
        prev = db.execute("SELECT score FROM finace_scores WHERE user_id=%s AND month<%s ORDER BY month DESC LIMIT 1",
                          (user_id, month), fetch=True)
    except Exception:
        prev = None
    return {
        "score": score, "band": band(score), "month": month,
        "change": score - prev[0]["score"] if prev else None,
        "parts": payload,
        "fix_first": {"part": fix_key, "action": parts[fix_key]["action"], "gain": int(round(gain / 5) * 5)} if gain >= 5 else None,
        "data_complete": all(parts[k]["known"] for k in WEIGHTS),
    }


@router.get("/score")
def get_score(current_user: dict = Depends(get_current_user)):
    return compute(current_user["id"])

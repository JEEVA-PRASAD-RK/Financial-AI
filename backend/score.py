"""Finace Score: one number (300-900) for financial health.

Five parts, each scored 0-1 and weighted:
  savings rate          25%   0% saved → 0, 30%+ → full
  emergency fund        20%   liquid savings ÷ monthly spending; 6+ months → full
  debt load             20%   EMIs ÷ income; ≤10% → full, ≥50% → 0
  insurance             15%   health cover 60% of it, life cover 40% (answers, premiums seen)
  spending consistency  20%   share of days inside the daily allowance (streak data)

score = 300 + 600 × weighted total, always over all five parts: no savings and no
insurance keep the score down until that changes, because they are what protects
people. `steps` says what to do next, insurance and savings first, with the
points each step is worth. Without any income or spending there is no score yet.
A snapshot per month gives "+12 since last month".
"""

from __future__ import annotations

import json
import math
import re
from datetime import date

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from . import db, engage, insights
from .auth import get_current_user

router = APIRouter()

WEIGHTS = {"savings": 0.25, "emergency": 0.20, "debt": 0.20, "insurance": 0.15, "consistency": 0.20}
LIQUID = re.compile(r"cash|saving|bank|fixed deposit|\bfd\b|liquid|recurring", re.I)
HEALTH_TXN = re.compile(r"health ins|mediclaim|star health|care health|niva bupa|aditya birla health|manipal ?cigna", re.I)
LIFE_TXN = re.compile(r"\blic\b|life insurance|term (?:plan|insurance)|max life|hdfc life|sbi life|icici pru", re.I)
# Scores saved by another version were worked out differently: don't compare with them.
VERSION = 3
MIN_DAYS = 7
BANDS = [(800, "Excellent"), (700, "Good"), (580, "Fair"), (0, "Needs work")]


def _clamp(x: float) -> float:
    return max(0.0, min(1.0, x))


def _inr(amount: float) -> str:
    """₹37 lakh, ₹1,200: round enough to remember."""
    if amount >= 1e7:
        return f"₹{amount / 1e7:.1f} crore".replace(".0 ", " ")
    if amount >= 1e5:
        return f"₹{round(amount / 1e5)} lakh"
    step = 500 if amount >= 10000 else 100 if amount >= 1000 else 50
    return f"₹{max(step, math.ceil(round(amount / step, 4)) * step):,}"


def _step(part: str, adds: float, title: str, detail: str, *actions: dict) -> dict:
    """adds: how much of the part (0-1) the step brings."""
    return {"part": part, "gain": round(WEIGHTS[part] * 600 * adds), "title": title, "detail": detail, "actions": list(actions)}


HOW_TO_CHOOSE = {"label": "How to choose", "href": "investment-detail.html?type=insurance"}


def _profile(user_id: int) -> dict:
    rows = db.execute("SELECT * FROM user_profiles WHERE user_id=%s", (user_id,), fetch=True)
    return rows[0] if rows else {}


def components(user_id: int, today: date | None = None) -> dict:
    today = today or date.today()
    profile = _profile(user_id)
    txns = insights.all_transactions(user_id)
    months = insights.monthly_totals(user_id, months=4, txns=txns)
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
        "known": rate is not None,
        "steps": [],
    }
    if rate is not None and rate < 0.30:
        goal = next(g for g in (0.10, 0.20, 0.30) if g > rate + 0.005 or g == 0.30)
        parts["savings"]["steps"].append(_step(
            "savings", goal / 0.30 - parts["savings"]["value"], f"Save {_inr((goal - rate) * income)} more a month",
            f"That makes it {round(goal * 100)}% of your income. Move it the day money comes in.",
            {"label": "Take a savings challenge", "href": "challenges.html"}))

    nw = db.execute("SELECT entry_type, category, name, current_value, raw_meta FROM assets_liabilities WHERE user_id=%s",
                    (user_id,), fetch=True) or []
    liquid = sum(float(r["current_value"] or 0) for r in nw if r["entry_type"] == "asset" and LIQUID.search(f"{r['category']} {r['name']}"))
    months_cover = liquid / spend if spend else None
    if months_cover is not None and not any(r["entry_type"] == "asset" for r in nw):
        months_cover = None  # no savings added is not the same as no savings
    if months_cover is None or (not liquid and profile.get("emergency_fund")):
        answer = str(profile.get("emergency_fund") or "").lower()
        months_cover = 7 if "6+" in answer else 4.5 if "3-6" in answer else 1.5 if "working" in answer else 0 if answer else None
    parts["emergency"] = {
        "value": _clamp((months_cover or 0) / 6),
        "detail": f"{months_cover:.1f} months of spending put aside" if months_cover is not None else "Add savings in Net Worth",
        "known": months_cover is not None,
        "steps": [],
    }
    have = months_cover or 0
    if have < 6:
        goal = next(g for g in (1, 3, 6) if g > have)
        parts["emergency"]["steps"].append(_step(
            "emergency", (goal - have) / 6,
            f"Put aside {_inr((goal - have) * spend / 26)} a week" if spend else "Start an emergency fund",
            f"In six months that covers {goal} month{'s' if goal > 1 else ''} of spending if money stops coming in. "
            "Already have savings? Add them.",
            {"label": "Add my savings", "href": "networth.html#add-savings"}))

    emi = 0.0
    for r in nw:
        if r["entry_type"] == "liability":
            try:
                emi += float(json.loads(r.get("raw_meta") or "{}").get("emi_amount") or 0)
            except (ValueError, TypeError, AttributeError):
                pass
    if not emi and txns:  # the same months as the income, so the two can be compared
        used = {m["month"] for m in complete}
        emi = sum(-t["amount"] for t in txns if t["amount"] < 0 and t["cat"] == "Loan / EMI"
                  and insights.month_key(t["date"]) in used) / max(1, len(complete))
    ratio = emi / income if income else None
    parts["debt"] = {
        "value": 1.0 if ratio is not None and ratio <= 0.10 else _clamp((0.50 - (ratio or 0)) / 0.40) if ratio is not None else 0.6,
        "detail": f"EMIs take {round(ratio * 100)}% of income" if ratio is not None else "No income data yet",
        "known": ratio is not None,
        "steps": [_step("debt", 0.5 - _clamp((0.50 - ratio) / 0.40), "Bring your EMIs under 30% of income",
                        "Pay off the costliest loan first and take no new EMI.",
                        {"label": "Plan it", "href": "calculators.html"})] if ratio is not None and ratio > 0.30 else [],
    }

    answer = str(profile.get("has_insurance") or "").lower()
    paid = [t["desc"] for t in txns if t["amount"] < 0]
    health = "both" in answer or "health" in answer or any(HEALTH_TXN.search(d) for d in paid)
    life = ("both" in answer or "life" in answer or any(LIFE_TXN.search(d) for d in paid)
            or any(r["entry_type"] == "asset" and r["category"] == "Insurance" for r in nw))
    no_need = profile.get("needs_life_cover") == 0  # nobody depends on this income
    names = [name for name, has in (("health", health), ("life", life)) if has]
    parts["insurance"] = {
        "value": 0.6 * health + 0.4 * (life or no_need),
        "detail": f"{' and '.join(names).capitalize()} cover" if names else "No cover recorded",
        "known": bool(answer or names),
        "steps": [],
    }
    if not health:
        parts["insurance"]["steps"].append(_step(
            "insurance", 0.6, "Get health cover",
            "One hospital bill can undo years of saving. Many families start with ₹5–10 lakh of cover.",
            {"label": "I have it", "cover": {"health": True}}, HOW_TO_CHOOSE))
    if not life and not no_need:
        parts["insurance"]["steps"].append(_step(
            "insurance", 0.4, "Get term life cover",
            "For anyone whose family depends on their income. A common guide is 10 times yearly income"
            + (f": about {_inr(income * 120)}." if income else "."),
            {"label": "I have it", "cover": {"life": True}}, {"label": "Nobody depends on me", "cover": {"needs_life": False}},
            HOW_TO_CHOOSE))

    streak = engage.streak(user_id, today)
    under = streak.get("inside_rate") if (streak.get("measured_days") or 0) >= MIN_DAYS else None
    parts["consistency"] = {
        "value": under if under is not None else 0.5,
        "detail": f"Inside your daily budget {round(under * 100)}% of the last {streak['measured_days']} days with data" if under is not None else "Add statements to measure",
        "known": under is not None,
        "steps": [_step("consistency", 1 - under, "Stay inside your daily budget",
                        "Steady days count more than one perfect week.",
                        {"label": "See my streak", "href": "challenges.html"})] if under is not None and under < 0.8 else [],
    }
    return parts


def band(score: int) -> str:
    return next(name for floor, name in BANDS if score >= floor)


STEP_ORDER = ("insurance", "emergency", "savings", "debt", "consistency")


def next_steps(parts: dict) -> list[dict]:
    """Protection first: health cover, an emergency fund, life cover, then the rest."""
    cover = parts["insurance"].get("steps", [])
    rest = [s for k in STEP_ORDER[1:] for s in parts[k].get("steps", [])]
    return [s for s in cover[:1] + rest[:1] + cover[1:] + rest[1:] if s["gain"] > 0]


def compute(user_id: int, today: date | None = None) -> dict:
    today = today or date.today()
    parts = components(user_id, today)
    month = today.strftime("%Y-%m")
    payload = {k: {"points": round(w * parts[k]["value"] * 600), "max": round(w * 600), "detail": parts[k]["detail"],
                   "known": parts[k]["known"]} for k, w in WEIGHTS.items()}
    result = {"month": month, "parts": payload, "steps": next_steps(parts),
              "data_complete": all(parts[k]["known"] for k in WEIGHTS)}
    if not parts["savings"]["known"]:  # no income or spending yet
        return {**result, "score": None, "band": "Not enough data yet", "change": None}
    score = int(round(300 + 600 * sum(w * parts[k]["value"] for k, w in WEIGHTS.items())))
    try:
        db.execute("INSERT INTO finace_scores (user_id, month, score, components_json) VALUES (%s,%s,%s,%s) "
                   "ON DUPLICATE KEY UPDATE score=VALUES(score), components_json=VALUES(components_json)",
                   (user_id, month, score, json.dumps({**payload, "version": VERSION})))
        prev = db.execute("SELECT score, components_json FROM finace_scores WHERE user_id=%s AND month<%s ORDER BY month DESC LIMIT 1",
                          (user_id, month), fetch=True)
        if prev and json.loads(prev[0]["components_json"] or "{}").get("version") != VERSION:
            prev = None
    except Exception:
        prev = None
    return {**result, "score": score, "band": band(score), "change": score - prev[0]["score"] if prev else None}


class CoverIn(BaseModel):
    health: bool | None = None
    life: bool | None = None
    needs_life: bool | None = None


@router.get("/score")
def get_score(current_user: dict = Depends(get_current_user)):
    return compute(current_user["id"])


@router.post("/score/cover")
def set_cover(body: CoverIn, current_user: dict = Depends(get_current_user)):
    """Record what the person says about their insurance; the rest of the profile stays."""
    profile = _profile(current_user["id"])
    answer = str(profile.get("has_insurance") or "").lower()
    health = body.health if body.health is not None else "both" in answer or "health" in answer
    life = body.life if body.life is not None else "both" in answer or "life" in answer
    said = "Both" if health and life else "Yes — Health" if health else "Yes — Life" if life else profile.get("has_insurance") or ""
    needs = body.needs_life if body.needs_life is not None else profile.get("needs_life_cover") != 0
    db.execute("INSERT INTO user_profiles (user_id, has_insurance, needs_life_cover) VALUES (%s,%s,%s) "
               "ON DUPLICATE KEY UPDATE has_insurance=VALUES(has_insurance), needs_life_cover=VALUES(needs_life_cover)",
               (current_user["id"], said, needs))
    return compute(current_user["id"])

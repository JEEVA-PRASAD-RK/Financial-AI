"""Tax helper (India, individual, below 60): old vs new regime with the
user's own numbers, deductions found in their transactions, and advance-tax
dates.

RULES is keyed by tax year, so a later Budget only adds an entry; until then
the latest known rules are used and the page says which year's rules they are.
Budget 2026 changed no slab, rebate or limit used here, so 2026-27 has the
same numbers as 2025-26. What did change on 1 April 2026 is the law itself:
the Income-tax Act, 2025 calls it a "tax year" and gives the sections new
numbers (SECTION_NAMES).
This is an estimate to help people plan, not tax filing advice.
"""

from __future__ import annotations

import json
import re
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import AfterValidator, BaseModel, Field

from . import db, insights
from .auth import get_current_user
from .rupees import inr

router = APIRouter()

RULES = {
    "2025-26": {
        "new": {"slabs": [(400000, 0), (800000, .05), (1200000, .10), (1600000, .15), (2000000, .20), (2400000, .25), (None, .30)],
                "std": 75000, "rebate_limit": 1200000, "rebate_max": 60000, "surcharge_cap": .25, "marginal_relief": True},
        "old": {"slabs": [(250000, 0), (500000, .05), (1000000, .20), (None, .30)],
                "std": 50000, "rebate_limit": 500000, "rebate_max": 12500, "surcharge_cap": .37},
        "caps": {"80C": 150000, "80CCD1B": 50000, "80D": 25000, "80D_parents": 50000, "24b": 200000},
    },
}
RULES["2026-27"] = RULES["2025-26"]
SOURCES = {"2025-26": "Budget 2025", "2026-27": "Budget 2026"}
# The section people know → its number in the Income-tax Act, 2025.
NEW_SECTIONS = {"80C": "123", "80CCD1B": "124", "80D": "126"}
FIRST_NEW_ACT_YEAR = "2026-27"
SURCHARGE = [(50_000_000, .37), (20_000_000, .25), (10_000_000, .15), (5_000_000, .10)]
CESS = 0.04
DETECT = {
    "80C": re.compile(r"\belss\b|tax\s*saver|\bppf\b|public provident|\blic\b|life insurance|sukanya|\bssy\b|\bnsc\b|"
                      r"tuition|school fee|term (?:plan|insurance)|ulip", re.I),
    "80CCD1B": re.compile(r"\bnps\b|pran|national pension|protean|nsdl e-?gov", re.I),
    "80D": re.compile(r"star health|care health|niva bupa|max bupa|hdfc ergo|icici lombard|aditya birla health|"
                      r"health insurance|mediclaim|manipal ?cigna|bajaj allianz health", re.I),
}
ADVANCE_DATES = [((6, 15), 15), ((9, 15), 45), ((12, 15), 75), ((3, 15), 100)]


def fy_for(d: date) -> str:
    start = d.year if d.month >= 4 else d.year - 1
    return f"{start}-{str(start + 1)[2:]}"


def fy_bounds(fy: str) -> tuple[date, date]:
    start = int(fy[:4])
    return date(start, 4, 1), date(start + 1, 3, 31)


def valid_fy(fy: str) -> str:
    """"2026-27": a year and the one after it."""
    if not re.fullmatch(r"20\d{2}-\d{2}", fy or "") or int(fy[5:]) != (int(fy[2:4]) + 1) % 100:
        raise ValueError("The tax year must look like 2026-27.")
    return fy


def rules_for(fy: str) -> tuple[str, dict]:
    if fy in RULES:
        return fy, RULES[fy]
    latest = max(RULES)
    return latest, RULES[latest]


def slab_tax(income: float, slabs) -> float:
    tax, lower = 0.0, 0.0
    for upper, rate in slabs:
        top = income if upper is None else min(income, upper)
        if top > lower:
            tax += (top - lower) * rate
        if upper is None or income <= upper:
            break
        lower = upper
    return tax


def regime_tax(taxable: float, regime: dict) -> dict:
    taxable = max(0.0, taxable)
    base = slab_tax(taxable, regime["slabs"])
    rebate = 0.0
    if taxable <= regime["rebate_limit"]:
        rebate = min(base, regime["rebate_max"])
    elif regime.get("marginal_relief"):
        # Marginal relief: tax can't exceed the income above the rebate limit.
        excess = taxable - regime["rebate_limit"]
        if base > excess:
            rebate = base - excess
    after = base - rebate
    rate = next((r for limit, r in SURCHARGE if taxable > limit), 0.0)
    surcharge = after * min(rate, regime["surcharge_cap"])
    total = (after + surcharge) * (1 + CESS)
    return {"taxable": round(taxable), "slab_tax": round(base), "rebate": round(rebate),
            "surcharge": round(surcharge), "cess": round((after + surcharge) * CESS), "total": round(total)}


def compare(inputs: dict, detected: dict, fy: str) -> dict:
    rules_fy, rules = rules_for(fy)
    caps = rules["caps"]
    gross = float(inputs.get("gross_income") or 0) + float(inputs.get("other_income") or 0)
    salaried = inputs.get("salaried", True)
    sec80c = min(caps["80C"], detected["80C"] + float(inputs.get("extra_80c") or 0))
    nps = min(caps["80CCD1B"], detected["80CCD1B"] + float(inputs.get("extra_nps") or 0))
    sec80d = min(caps["80D"], detected["80D"] + float(inputs.get("extra_80d") or 0))
    parents = min(caps["80D_parents"], float(inputs.get("parents_80d") or 0))
    home = min(caps["24b"], float(inputs.get("home_loan_interest") or 0))
    hra = float(inputs.get("hra_exemption") or 0)
    old_deductions = (rules["old"]["std"] if salaried else 0) + sec80c + nps + sec80d + parents + home + hra
    new_deductions = rules["new"]["std"] if salaried else 0
    old = regime_tax(gross - old_deductions, rules["old"])
    new = regime_tax(gross - new_deductions, rules["new"])
    better = "new" if new["total"] <= old["total"] else "old"
    room = max(0, caps["80C"] - sec80c)
    return {
        "rules_year": rules_fy, "gross": round(gross),
        "deductions": {"80C": round(sec80c), "80CCD1B": round(nps), "80D": round(sec80d), "80D_parents": round(parents),
                       "24b": round(home), "hra": round(hra), "standard_old": rules["old"]["std"] if salaried else 0,
                       "standard_new": rules["new"]["std"] if salaried else 0},
        "old": old, "new": new, "better": better, "saving": abs(old["total"] - new["total"]),
        "tips": _tips(better, room, nps, caps, sec80d, old, new),
    }


def _tips(better, room_80c, nps, caps, sec80d, old, new) -> list[str]:
    tips = []
    if better == "old" and room_80c > 0:
        tips.append(f"{inr(room_80c)} of 80C room is unused: ELSS, PPF or your EPF top-up count.")
    if better == "old" and nps < caps["80CCD1B"]:
        tips.append(f"NPS under 80CCD(1B) can cut up to {inr(caps['80CCD1B'] - nps)} more from taxable income (old regime).")
    if sec80d == 0:
        tips.append("Health insurance premiums count under 80D in the old regime, and protect you either way.")
    if better == "new":
        tips.append("The new regime ignores most deductions, so don't buy tax-saving products just for tax this year.")
    if abs(old["total"] - new["total"]) < 5000:
        tips.append("Both regimes come out close. Pick the one that keeps your plans simple.")
    return tips[:4]


def detect(user_id: int, fy: str) -> tuple[dict, list[dict]]:
    start, end = fy_bounds(fy)
    found = {"80C": 0.0, "80CCD1B": 0.0, "80D": 0.0}
    items = []
    for t in insights.all_transactions(user_id):
        if not (start <= t["date"] <= end) or t["amount"] >= 0:
            continue
        for section, pattern in DETECT.items():
            if pattern.search(t["desc"]) or (section == "80C" and t["cat"] == "Investment" and re.search(r"sip|mutual", t["desc"], re.I) and re.search(r"elss|tax", t["desc"], re.I)):
                found[section] += -t["amount"]
                items.append({"date": t["date"].isoformat(), "desc": t["desc"], "amount": -t["amount"], "section": section})
                break
    return found, items


def advance_tax(today: date) -> dict:
    fy = fy_for(today)
    start = int(fy[:4])
    dates = []
    for (m, d), pct in ADVANCE_DATES:
        due = date(start + (1 if m < 4 else 0), m, d)
        dates.append({"date": due.isoformat(), "cumulative_pct": pct, "past": due < today})
    upcoming = next((x for x in dates if not x["past"]), None)
    return {"dates": dates, "next": upcoming,
            "days_to_next": (date.fromisoformat(upcoming["date"]) - today).days if upcoming else None}


class TaxInputs(BaseModel):
    fy: Annotated[str, AfterValidator(valid_fy)]
    gross_income: float = Field(default=0, ge=0, le=1e10)
    other_income: float = Field(default=0, ge=0, le=1e10)
    hra_exemption: float = Field(default=0, ge=0, le=1e9)
    home_loan_interest: float = Field(default=0, ge=0, le=1e9)
    extra_80c: float = Field(default=0, ge=0, le=1e9)
    extra_nps: float = Field(default=0, ge=0, le=1e9)
    extra_80d: float = Field(default=0, ge=0, le=1e9)
    parents_80d: float = Field(default=0, ge=0, le=1e9)
    salaried: bool = True


def _inputs(user_id: int, fy: str) -> dict:
    rows = db.execute("SELECT data_json FROM tax_profiles WHERE user_id=%s AND fy=%s", (user_id, fy), fetch=True)
    if rows:
        try:
            return json.loads(rows[0]["data_json"])
        except ValueError:
            pass
    profile = db.execute("SELECT monthly_income FROM user_profiles WHERE user_id=%s", (user_id,), fetch=True)
    monthly = float(profile[0]["monthly_income"] or 0) if profile else 0
    return {"fy": fy, "gross_income": round(monthly * 12), "salaried": True, "prefilled": True}


def summary(user_id: int, fy: str | None = None, today: date | None = None) -> dict:
    today = today or date.today()
    fy = fy or fy_for(today)
    inputs = _inputs(user_id, fy)
    found, items = detect(user_id, fy)
    reminders = db.execute("SELECT advance_tax_reminders FROM user_settings WHERE user_id=%s", (user_id,), fetch=True)
    new_act = fy >= FIRST_NEW_ACT_YEAR
    return {"fy": fy, "inputs": inputs, "new_act": new_act, "sections": NEW_SECTIONS if new_act else {},
            "rules_source": SOURCES.get(rules_for(fy)[0], ""), "detected": {k: round(v) for k, v in found.items()}, "items": items[:40],
            "result": compare(inputs, found, fy), "advance_tax": advance_tax(today),
            "reminders": bool(reminders and reminders[0]["advance_tax_reminders"])}


@router.get("/tax")
def get_tax(fy: Annotated[str, AfterValidator(valid_fy)] | None = None, current_user: dict = Depends(get_current_user)):
    from .admin import record_event
    record_event(current_user["id"], "tax_viewed")
    return summary(current_user["id"], fy)


@router.put("/tax")
def save_tax(body: TaxInputs, current_user: dict = Depends(get_current_user)):
    data = body.model_dump()
    db.execute("INSERT INTO tax_profiles (user_id, fy, data_json) VALUES (%s,%s,%s) "
               "ON DUPLICATE KEY UPDATE data_json=VALUES(data_json)", (current_user["id"], body.fy, json.dumps(data)))
    return summary(current_user["id"], body.fy)


class ReminderIn(BaseModel):
    on: bool


@router.put("/tax/reminders")
def tax_reminders(body: ReminderIn, current_user: dict = Depends(get_current_user)):
    db.execute("INSERT INTO user_settings (user_id, advance_tax_reminders) VALUES (%s,%s) "
               "ON DUPLICATE KEY UPDATE advance_tax_reminders=VALUES(advance_tax_reminders)", (current_user["id"], int(body.on)))
    return {"reminders": body.on}

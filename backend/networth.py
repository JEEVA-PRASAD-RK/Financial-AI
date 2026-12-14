"""
networth.py  —  Fixed Assets & Liabilities / Net Worth Tracker
Bug fixes:
    1. calc_loan_outstanding: return statement was inside the if block only
    2. update_entry: return statement was inside try block (wrong indentation)
    3. init_networth_tables: print/migration code was inside except block
    4. get_detail: indentation bugs fixed — item/detail code was inside if block
    5. Asset value logic: paid amount = asset value, outstanding = liability
    6. _sync_attached_loan: fixed to properly create/update linked liability
    """

from __future__ import annotations
import json, logging, math
from datetime import datetime, date
from typing import Optional
from fastapi import APIRouter, HTTPException, Form, Query, Depends

from . import checks, db, limits, llm
from .auth import get_current_user, require_user_id

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/networth", tags=["Net Worth"])

MAX_META_CHARS = 100_000
ENTRY_TYPES = ("asset", "liability")

# ──────────────────────────────────────────────────────────────────────────────
#  DB HELPER
# ──────────────────────────────────────────────────────────────────────────────
def db_exec(sql: str, params=None, fetch: bool = False):
    """Rows when ``fetch`` is true, otherwise the statement's lastrowid."""
    return db.execute(sql, params, fetch=fetch)

# ──────────────────────────────────────────────────────────────────────────────
#  TABLE DEFINITIONS
# ──────────────────────────────────────────────────────────────────────────────
_TABLES = [
    """CREATE TABLE IF NOT EXISTS assets_liabilities (
        id             INT AUTO_INCREMENT PRIMARY KEY,
        user_id        INT           NOT NULL,
        entry_type     VARCHAR(20)   NOT NULL COMMENT 'asset | liability',
        category       VARCHAR(80)   NOT NULL,
        name           VARCHAR(180)  NOT NULL,
        current_value  DECIMAL(18,2) NOT NULL DEFAULT 0,
        raw_meta       MEDIUMTEXT    COMMENT 'Full JSON of user inputs',
        start_date     DATE,
        end_date       DATE,
        linked_liab_id INT           DEFAULT NULL COMMENT 'Auto-created liability row id',
        created_at     DATETIME      DEFAULT CURRENT_TIMESTAMP,
        updated_at     DATETIME      DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
        INDEX idx_al_user (user_id),
        INDEX idx_al_type (entry_type)
    )""",

    """CREATE TABLE IF NOT EXISTS nw_gold (
        id          INT AUTO_INCREMENT PRIMARY KEY,
        entry_id    INT NOT NULL UNIQUE,
        metal_type  VARCHAR(30),
        karat       VARCHAR(10),
        weight_g    DECIMAL(10,3),
        rate_per_g  DECIMAL(10,2),
        FOREIGN KEY (entry_id) REFERENCES assets_liabilities(id) ON DELETE CASCADE
    )""",

    """CREATE TABLE IF NOT EXISTS nw_real_estate (
        id             INT AUTO_INCREMENT PRIMARY KEY,
        entry_id       INT NOT NULL UNIQUE,
        property_type  VARCHAR(60),
        area_sqft      DECIMAL(12,2),
        purchase_price DECIMAL(18,2),
        current_price  DECIMAL(18,2),
        purchase_date  DATE,
        FOREIGN KEY (entry_id) REFERENCES assets_liabilities(id) ON DELETE CASCADE
    )""",

    """CREATE TABLE IF NOT EXISTS nw_vehicle (
        id                INT AUTO_INCREMENT PRIMARY KEY,
        entry_id          INT NOT NULL UNIQUE,
        vehicle_type      VARCHAR(60),
        make_model        VARCHAR(120),
        purchase_price    DECIMAL(14,2),
        purchase_date     DATE,
        depreciation_rate DECIMAL(6,3),
        computed_value    DECIMAL(14,2),
        FOREIGN KEY (entry_id) REFERENCES assets_liabilities(id) ON DELETE CASCADE
    )""",

    """CREATE TABLE IF NOT EXISTS nw_deposit (
        id             INT AUTO_INCREMENT PRIMARY KEY,
        entry_id       INT NOT NULL UNIQUE,
        deposit_type   VARCHAR(20),
        principal      DECIMAL(14,2),
        interest_rate  DECIMAL(7,4),
        compounding    VARCHAR(20),
        start_date     DATE,
        maturity_date  DATE,
        maturity_value DECIMAL(14,2),
        FOREIGN KEY (entry_id) REFERENCES assets_liabilities(id) ON DELETE CASCADE
    )""",

    """CREATE TABLE IF NOT EXISTS nw_investment (
        id              INT AUTO_INCREMENT PRIMARY KEY,
        entry_id        INT NOT NULL UNIQUE,
        inv_type        VARCHAR(40),
        fund_name       VARCHAR(180),
        payment_mode    VARCHAR(20),
        invested_amount DECIMAL(14,2),
        current_value   DECIMAL(14,2),
        expected_return DECIMAL(7,4),
        start_date      DATE,
        FOREIGN KEY (entry_id) REFERENCES assets_liabilities(id) ON DELETE CASCADE
    )""",

    """CREATE TABLE IF NOT EXISTS nw_loan (
        id                    INT AUTO_INCREMENT PRIMARY KEY,
        entry_id              INT NOT NULL UNIQUE,
        loan_type             VARCHAR(60),
        principal_original    DECIMAL(14,2),
        principal_paid        DECIMAL(14,2) DEFAULT 0,
        principal_outstanding DECIMAL(14,2),
        interest_rate         DECIMAL(7,4),
        rate_period           VARCHAR(10),
        interest_type         VARCHAR(10),
        loan_status           VARCHAR(10),
        start_date            DATE,
        end_date              DATE,
        emi_amount            DECIMAL(14,2),
        asset_entry_id        INT DEFAULT NULL,
        FOREIGN KEY (entry_id) REFERENCES assets_liabilities(id) ON DELETE CASCADE
    )""",

    """CREATE TABLE IF NOT EXISTS nw_credit_card (
        id            INT AUTO_INCREMENT PRIMARY KEY,
        entry_id      INT NOT NULL UNIQUE,
        bank_name     VARCHAR(80),
        outstanding   DECIMAL(14,2),
        min_due       DECIMAL(14,2),
        due_date      DATE,
        interest_rate DECIMAL(7,4),
        FOREIGN KEY (entry_id) REFERENCES assets_liabilities(id) ON DELETE CASCADE
    )""",

    """CREATE TABLE IF NOT EXISTS nw_emi (
        id           INT AUTO_INCREMENT PRIMARY KEY,
        entry_id     INT NOT NULL UNIQUE,
        provider     VARCHAR(80),
        item_name    VARCHAR(120),
        total_amount DECIMAL(14,2),
        paid_amount  DECIMAL(14,2) DEFAULT 0,
        emi_amount   DECIMAL(14,2),
        months_total INT,
        months_paid  INT DEFAULT 0,
        start_date   DATE,
        end_date     DATE,
        FOREIGN KEY (entry_id) REFERENCES assets_liabilities(id) ON DELETE CASCADE
    )""",

    """CREATE TABLE IF NOT EXISTS nw_mortgage (
        id                    INT AUTO_INCREMENT PRIMARY KEY,
        entry_id              INT NOT NULL UNIQUE,
        collateral_type       VARCHAR(80),
        collateral_value      DECIMAL(18,2),
        loan_amount           DECIMAL(14,2),
        principal_paid        DECIMAL(14,2) DEFAULT 0,
        principal_outstanding DECIMAL(14,2),
        interest_rate         DECIMAL(7,4),
        rate_period           VARCHAR(10),
        interest_type         VARCHAR(10),
        start_date            DATE,
        end_date              DATE,
        emi_amount            DECIMAL(14,2),
        lender_name           VARCHAR(120),
        FOREIGN KEY (entry_id) REFERENCES assets_liabilities(id) ON DELETE CASCADE
    )""",
]


# ──────────────────────────────────────────────────────────────────────────────
#  MATH HELPERS
# ──────────────────────────────────────────────────────────────────────────────
def calc_fd_maturity(principal, rate, start, maturity, compounding):
    years = (maturity - start).days / 365.0
    r = rate / 100.0
    if compounding == "simple":
        return round(principal * (1 + r * years), 2)
    n = {"monthly": 12, "quarterly": 4, "annually": 1}.get(compounding, 4)
    return round(principal * ((1 + r / n) ** (n * years)), 2)


def calc_vehicle_depreciation(purchase_price, purchase_date, dep_rate):
    years   = (date.today() - purchase_date).days / 365.0
    current = purchase_price * ((1 - dep_rate / 100) ** years)
    return round(max(current, purchase_price * 0.05), 2)


# FIX 1: calc_loan_outstanding — return now always at function level
def calc_loan_outstanding(principal, rate, rate_period, interest_type, principal_paid=0):
    outstanding  = max(principal - principal_paid, 0)
    monthly_rate = rate / 100 / (12 if rate_period == "annual" else 1)
    if interest_type == "flat":
        monthly_interest = principal * monthly_rate
    else:
        monthly_interest = outstanding * monthly_rate
    return {
        "outstanding": round(outstanding, 2),
        "monthly_interest": round(monthly_interest, 2),
    }


def calc_emi(principal, annual_rate, months):
    if annual_rate == 0 or months == 0:
        return round(principal / months, 2) if months else 0
    r = annual_rate / 100 / 12
    return round(principal * r * (1 + r)**months / ((1 + r)**months - 1), 2)


# ──────────────────────────────────────────────────────────────────────────────
#  AI CLASSIFY
# ──────────────────────────────────────────────────────────────────────────────
async def ai_classify_other(description: str) -> dict:
    prompt = (
        'You are a financial data classifier for an Indian personal-finance app.\n'
        f'Description: "{description}"\n'
        'Respond ONLY with valid JSON (no markdown):\n'
        '{"entry_type":"asset or liability","category":"<name>","suggested_name":"<short name>","notes":"<1-2 sentences>"}\n'
        'Asset cats: Gold & Jewellery, Real Estate, Vehicle, Fixed Deposit, Market Investments, '
        'Retirement Fund, Cash & Savings, Insurance, Business / Equity, Other Asset\n'
        'Liability cats: Home Loan, Personal Loan, Vehicle Loan, Education Loan, '
        'Credit Card Due, EMI / BNPL, Mortgage Loan, Other Liability'
    )
    fallback = {"entry_type": "asset", "category": "Other Asset",
                "suggested_name": description[:60],
                "notes": "Could not auto-classify. Please review manually."}
    try:
        parsed = llm.parse_json_reply(
            await llm.chat([{"role": "user", "content": prompt}], temperature=0)
        )
    except (HTTPException, ValueError) as exc:
        logger.info("AI classification fell back to defaults (%s).", type(exc).__name__)
        return fallback
    entry_type = str(parsed.get("entry_type", "")).strip().lower()
    return {
        "entry_type": entry_type if entry_type in ENTRY_TYPES else "asset",
        "category": str(parsed.get("category") or fallback["category"])[:80],
        "suggested_name": str(parsed.get("suggested_name") or fallback["suggested_name"])[:120],
        "notes": str(parsed.get("notes") or "")[:400],
    }


# ──────────────────────────────────────────────────────────────────────────────
#  DETAIL SAVERS
# ──────────────────────────────────────────────────────────────────────────────
def _upsert_gold(eid, m):
    db_exec("DELETE FROM nw_gold WHERE entry_id=%s", (eid,))
    db_exec("INSERT INTO nw_gold (entry_id,metal_type,karat,weight_g,rate_per_g) VALUES(%s,%s,%s,%s,%s)",
    (eid, m.get("metal_type"), m.get("karat"), m.get("weight_g", 0), m.get("rate_per_g", 0)))


def _upsert_real_estate(eid, m):
    db_exec("DELETE FROM nw_real_estate WHERE entry_id=%s", (eid,))
    db_exec("INSERT INTO nw_real_estate (entry_id,property_type,area_sqft,purchase_price,current_price,purchase_date) VALUES(%s,%s,%s,%s,%s,%s)",
    (eid, m.get("property_type"), m.get("area_sqft", 0), m.get("purchase_price", 0),
    m.get("current_price", 0), m.get("purchase_date") or None))


def _upsert_vehicle(eid, m):
    db_exec("DELETE FROM nw_vehicle WHERE entry_id=%s", (eid,))
    db_exec("INSERT INTO nw_vehicle (entry_id,vehicle_type,make_model,purchase_price,purchase_date,depreciation_rate,computed_value) VALUES(%s,%s,%s,%s,%s,%s,%s)",
    (eid, m.get("vehicle_type"), m.get("make_model"), m.get("purchase_price", 0),
    m.get("purchase_date") or None, m.get("depreciation_rate", 15), m.get("computed_value", 0)))


def _upsert_deposit(eid, m):
    db_exec("DELETE FROM nw_deposit WHERE entry_id=%s", (eid,))
    db_exec("INSERT INTO nw_deposit (entry_id,deposit_type,principal,interest_rate,compounding,start_date,maturity_date,maturity_value) VALUES(%s,%s,%s,%s,%s,%s,%s,%s)",
    (eid, m.get("deposit_type", "FD"), m.get("principal", 0), m.get("interest_rate", 0),
    m.get("compounding", "quarterly"), m.get("start_date") or None,
    m.get("maturity_date") or None, m.get("maturity_value", 0)))


def _upsert_investment(eid, m):
    db_exec("DELETE FROM nw_investment WHERE entry_id=%s", (eid,))
    db_exec("INSERT INTO nw_investment (entry_id,inv_type,fund_name,payment_mode,invested_amount,current_value,expected_return,start_date) VALUES(%s,%s,%s,%s,%s,%s,%s,%s)",
    (eid, m.get("inv_type"), m.get("fund_name", ""), m.get("payment_mode", "SIP"),
    m.get("invested_amount", 0), m.get("current_value", 0),
    m.get("expected_return", 0), m.get("start_date") or None))


def _upsert_loan(eid, m, asset_entry_id=None):
    db_exec("DELETE FROM nw_loan WHERE entry_id=%s", (eid,))
    db_exec("""INSERT INTO nw_loan
    (entry_id,loan_type,principal_original,principal_paid,principal_outstanding,
    interest_rate,rate_period,interest_type,loan_status,start_date,end_date,
    emi_amount,asset_entry_id)
    VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
    (eid, m.get("loan_type", "General Loan"), m.get("principal_original", 0),
    m.get("principal_paid", 0), m.get("principal_outstanding", 0),
    m.get("interest_rate", 0), m.get("rate_period", "annual"),
    m.get("interest_type", "reducing"), m.get("loan_status", "current"),
    m.get("start_date") or None, m.get("end_date") or None,
    m.get("emi_amount", 0), asset_entry_id))


def _upsert_credit_card(eid, m):
    db_exec("DELETE FROM nw_credit_card WHERE entry_id=%s", (eid,))
    db_exec("INSERT INTO nw_credit_card (entry_id,bank_name,outstanding,min_due,due_date,interest_rate) VALUES(%s,%s,%s,%s,%s,%s)",
    (eid, m.get("bank_name", ""), m.get("outstanding", 0),
    m.get("min_due", 0), m.get("due_date") or None, m.get("interest_rate", 36)))


def _upsert_emi(eid, m):
    db_exec("DELETE FROM nw_emi WHERE entry_id=%s", (eid,))
    db_exec("INSERT INTO nw_emi (entry_id,provider,item_name,total_amount,paid_amount,emi_amount,months_total,months_paid,start_date,end_date) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
    (eid, m.get("provider", ""), m.get("item_name", ""), m.get("total_amount", 0),
    m.get("paid_amount", 0), m.get("emi_amount", 0), m.get("months_total", 0),
    m.get("months_paid", 0), m.get("start_date") or None, m.get("end_date") or None))


def _upsert_mortgage(eid, m):
    db_exec("DELETE FROM nw_mortgage WHERE entry_id=%s", (eid,))
    db_exec("""INSERT INTO nw_mortgage
    (entry_id,collateral_type,collateral_value,loan_amount,principal_paid,
    principal_outstanding,interest_rate,rate_period,interest_type,
    start_date,end_date,emi_amount,lender_name)
    VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
    (eid, m.get("collateral_type", ""), m.get("collateral_value", 0),
    m.get("loan_amount", 0), m.get("principal_paid", 0),
    m.get("principal_outstanding", 0), m.get("interest_rate", 0),
    m.get("rate_period", "annual"), m.get("interest_type", "reducing"),
    m.get("start_date") or None, m.get("end_date") or None,
    m.get("emi_amount", 0), m.get("lender_name", "")))


_DETAIL_SAVERS = {
    "Gold & Jewellery":   _upsert_gold,
    "Real Estate":        _upsert_real_estate,
    "Vehicle":            _upsert_vehicle,
    "Fixed Deposit":      _upsert_deposit,
    "Market Investments": _upsert_investment,
    "Home Loan":          _upsert_loan,
    "Personal Loan":      _upsert_loan,
    "Vehicle Loan":       _upsert_loan,
    "Education Loan":     _upsert_loan,
    "Loan":               _upsert_loan,
    "Credit Card Due":    _upsert_credit_card,
    "EMI / BNPL":         _upsert_emi,
    "Mortgage Loan":      _upsert_mortgage,
}


# ──────────────────────────────────────────────────────────────────────────────
#  AUTO-CREATE / UPDATE LINKED LIABILITY
#  FIX 2: Properly compute outstanding and create liability
# ──────────────────────────────────────────────────────────────────────────────
def _sync_attached_loan(user_id: int, asset_entry_id: int, asset_name: str,
                        loan_meta: dict) -> Optional[int]:
    # FIX: handle both field naming conventions
    outstanding = float(
        loan_meta.get("loan_pending_amount") or
        loan_meta.get("principal_outstanding") or
        0
    )
    if outstanding <= 0:
        return None

    liab_name  = f"Loan on {asset_name}"
    liab_cat   = loan_meta.get("loan_category") or loan_meta.get("loan_type") or "Personal Loan"
    start_date = loan_meta.get("loan_start_date") or loan_meta.get("start_date") or None
    end_date   = loan_meta.get("loan_end_date") or loan_meta.get("end_date") or None

    existing = db_exec(
        "SELECT linked_liab_id FROM assets_liabilities WHERE id=%s AND user_id=%s",
        (asset_entry_id, user_id), fetch=True)
    linked_id = existing[0]["linked_liab_id"] if existing else None
    if linked_id and not db_exec(
        "SELECT id FROM assets_liabilities WHERE id=%s AND user_id=%s",
        (linked_id, user_id), fetch=True,
    ):
        linked_id = None  # the linked liability was deleted on its own; recreate it

    loan_detail = {
        "loan_type":             liab_cat,
        "principal_original":    float(loan_meta.get("loan_total_amount") or outstanding),
        "principal_paid":        float(loan_meta.get("loan_paid_amount") or loan_meta.get("principal_paid") or 0),
        "principal_outstanding": outstanding,
        "interest_rate":         float(loan_meta.get("loan_interest_rate") or loan_meta.get("interest_rate") or 0),
        "rate_period":           loan_meta.get("loan_rate_period") or loan_meta.get("rate_period") or "annual",
        "interest_type":         loan_meta.get("loan_interest_type") or loan_meta.get("interest_type") or "reducing",
        "loan_status":           "current",
        "start_date":            start_date,
        "end_date":              end_date,
        "emi_amount":            float(loan_meta.get("loan_emi") or loan_meta.get("emi_amount") or 0),
    }
    meta_json = json.dumps({"name": liab_name, **loan_detail,
        "auto_generated": True, "asset_entry_id": asset_entry_id})

    if linked_id:
        db_exec("""UPDATE assets_liabilities
        SET name=%s, category=%s, current_value=%s, raw_meta=%s,
        start_date=%s, end_date=%s
        WHERE id=%s AND user_id=%s""",
        (liab_name, liab_cat, outstanding, meta_json,
        start_date, end_date, linked_id, user_id))
        _upsert_loan(linked_id, loan_detail, asset_entry_id=asset_entry_id)
        return linked_id
    else:
        new_id = db_exec(
            """INSERT INTO assets_liabilities
            (user_id,entry_type,category,name,current_value,raw_meta,start_date,end_date)
            VALUES(%s,'liability',%s,%s,%s,%s,%s,%s)""",
            (user_id, liab_cat, liab_name, outstanding, meta_json, start_date, end_date))
        _upsert_loan(new_id, loan_detail, asset_entry_id=asset_entry_id)
        db_exec("UPDATE assets_liabilities SET linked_liab_id=%s WHERE id=%s",
            (new_id, asset_entry_id))
        return new_id


def _remove_linked_liability(asset_entry_id: int, user_id: int):
    rows = db_exec("SELECT linked_liab_id FROM assets_liabilities WHERE id=%s AND user_id=%s",
    (asset_entry_id, user_id), fetch=True)
    if rows and rows[0]["linked_liab_id"]:
        lid = rows[0]["linked_liab_id"]
        db_exec("DELETE FROM assets_liabilities WHERE id=%s AND user_id=%s", (lid, user_id))
        db_exec("UPDATE assets_liabilities SET linked_liab_id=NULL WHERE id=%s", (asset_entry_id,))


# ──────────────────────────────────────────────────────────────────────────────
#  SUMMARY BUILDER
# ──────────────────────────────────────────────────────────────────────────────
def _item_from_row(r: dict) -> dict:
    return {
        "id":             r["id"],
        "entry_type":     r["entry_type"],
        "category":       r["category"],
        "name":           r["name"],
        "current_value":  float(r["current_value"]),
        "raw_meta":       json.loads(r["raw_meta"]) if r.get("raw_meta") else {},
        "start_date":     r["start_date"].isoformat()  if r.get("start_date")  else None,
        "end_date":       r["end_date"].isoformat()    if r.get("end_date")    else None,
        "linked_liab_id": r.get("linked_liab_id"),
        "created_at":     r["created_at"].strftime("%d %b %Y") if r.get("created_at") else "",
    }


def _snapshot(user_id: int, total_assets: float, total_liabilities: float) -> None:
    """One row per user per day, so the net worth trend chart has history."""
    try:
        db_exec(
            "INSERT INTO networth_snapshots (user_id, snapshot_date, total_assets, total_liabilities, net_worth) "
            "VALUES (%s, CURDATE(), %s, %s, %s) ON DUPLICATE KEY UPDATE total_assets=VALUES(total_assets), "
            "total_liabilities=VALUES(total_liabilities), net_worth=VALUES(net_worth)",
            (user_id, total_assets, total_liabilities, round(total_assets - total_liabilities, 2)),
        )
    except Exception:
        logger.debug("Net worth snapshot skipped.", exc_info=True)


def _build_summary(user_id: int) -> dict:
    rows = db_exec(
        """SELECT id,entry_type,category,name,current_value,raw_meta,
        start_date,end_date,linked_liab_id,created_at
        FROM assets_liabilities WHERE user_id=%s
        ORDER BY entry_type, created_at DESC""",
        (user_id,), fetch=True)
    assets, liabilities = [], []
    for r in (rows or []):
        (assets if r["entry_type"] == "asset" else liabilities).append(_item_from_row(r))
    ta = round(sum(a["current_value"] for a in assets), 2)
    tl = round(sum(l["current_value"] for l in liabilities), 2)
    _snapshot(user_id, ta, tl)
    return {"assets": assets, "liabilities": liabilities,
            "total_assets": ta, "total_liabilities": tl,
            "net_worth": round(ta - tl, 2)}


# ──────────────────────────────────────────────────────────────────────────────
#  ROUTES
# ──────────────────────────────────────────────────────────────────────────────
@router.get("/all")
def get_all(user_id: int = Query(...), current_user: dict = Depends(get_current_user)):
    require_user_id(user_id, current_user)
    return _build_summary(user_id)


@router.get("/history")
def get_history(user_id: int = Query(...), days: int = Query(365, ge=7, le=1825),
                current_user: dict = Depends(get_current_user)):
    require_user_id(user_id, current_user)
    rows = db_exec(
        "SELECT snapshot_date, total_assets, total_liabilities, net_worth FROM networth_snapshots "
        "WHERE user_id=%s AND snapshot_date >= DATE_SUB(CURDATE(), INTERVAL %s DAY) ORDER BY snapshot_date",
        (user_id, days), fetch=True) or []
    return {"points": [{"date": r["snapshot_date"].isoformat(), "assets": float(r["total_assets"] or 0),
                        "liabilities": float(r["total_liabilities"] or 0), "net_worth": float(r["net_worth"] or 0)}
                       for r in rows]}


@router.get("/summary")
def get_summary(user_id: int = Query(...), current_user: dict = Depends(get_current_user)):
    require_user_id(user_id, current_user)
    s = _build_summary(user_id)
    return {k: s[k] for k in ("total_assets", "total_liabilities", "net_worth")}


# FIX 4: get_detail — all indentation fixed, item/detail code no longer inside 'if' block
@router.get("/detail/{entry_id}")
def get_detail(
    entry_id: int,
    user_id: int = Query(...),
    current_user: dict = Depends(get_current_user),
):
    require_user_id(user_id, current_user)
    rows = db_exec(
        "SELECT * FROM assets_liabilities WHERE id=%s AND user_id=%s",
        (entry_id, user_id), fetch=True)
    if not rows:
        raise HTTPException(404, "Entry not found")

    item = _item_from_row(rows[0])
    cat  = item["category"]

    detail_queries = {
        "Gold & Jewellery":   "SELECT * FROM nw_gold WHERE entry_id=%s",
        "Real Estate":        "SELECT * FROM nw_real_estate WHERE entry_id=%s",
        "Vehicle":            "SELECT * FROM nw_vehicle WHERE entry_id=%s",
        "Fixed Deposit":      "SELECT * FROM nw_deposit WHERE entry_id=%s",
        "Market Investments": "SELECT * FROM nw_investment WHERE entry_id=%s",
        "Home Loan":          "SELECT * FROM nw_loan WHERE entry_id=%s",
        "Personal Loan":      "SELECT * FROM nw_loan WHERE entry_id=%s",
        "Vehicle Loan":       "SELECT * FROM nw_loan WHERE entry_id=%s",
        "Education Loan":     "SELECT * FROM nw_loan WHERE entry_id=%s",
        "Loan":               "SELECT * FROM nw_loan WHERE entry_id=%s",
        "Credit Card Due":    "SELECT * FROM nw_credit_card WHERE entry_id=%s",
        "EMI / BNPL":         "SELECT * FROM nw_emi WHERE entry_id=%s",
        "Mortgage Loan":      "SELECT * FROM nw_mortgage WHERE entry_id=%s",
    }
    if cat in detail_queries:
        d_rows = db_exec(detail_queries[cat], (entry_id,), fetch=True)
        if d_rows:
            detail = {k: (v.isoformat() if isinstance(v, date) else
                          float(v) if hasattr(v, '__float__') and not isinstance(v, (int, bool)) else v)
                      for k, v in d_rows[0].items()}
            item["detail"] = detail

    return item


_DETAIL_TABLES = {
    "Gold & Jewellery": "nw_gold", "Real Estate": "nw_real_estate", "Vehicle": "nw_vehicle",
    "Fixed Deposit": "nw_deposit", "Market Investments": "nw_investment",
    "Home Loan": "nw_loan", "Personal Loan": "nw_loan", "Vehicle Loan": "nw_loan",
    "Education Loan": "nw_loan", "Loan": "nw_loan", "Credit Card Due": "nw_credit_card",
    "EMI / BNPL": "nw_emi", "Mortgage Loan": "nw_mortgage",
}


MAX_VALUE = 99_999_999_999.99  # ₹10,000 crore; the detail columns hold a little more
# What each saved detail may hold. Everything else in raw_meta is kept as typed.
_MONEY_FIELDS = {
    "rate_per_g", "purchase_price", "current_price", "computed_value", "principal", "maturity_value", "invested_amount",
    "current_value", "principal_original", "principal_paid", "principal_outstanding", "emi_amount", "outstanding",
    "min_due", "total_amount", "paid_amount", "collateral_value", "loan_amount", "loan_pending_amount",
    "loan_total_amount", "loan_paid_amount", "loan_emi", "current_balance",
}
_OTHER_NUMBERS = {"rate_per_g": 99_999_999, "weight_g": 9_999_999, "area_sqft": 999_999_999, "interest_rate": 200,
                  "loan_interest_rate": 200, "depreciation_rate": 100, "expected_return": 200, "months_total": 1200,
                  "months_paid": 1200}
_DATE_FIELDS = {"purchase_date", "start_date", "maturity_date", "end_date", "due_date", "loan_start_date", "loan_end_date"}
_TEXT_FIELDS = {"metal_type": 20, "karat": 10, "property_type": 60, "vehicle_type": 60, "make_model": 120,
                "deposit_type": 20, "compounding": 20, "inv_type": 40, "fund_name": 180, "payment_mode": 20,
                "loan_type": 60, "loan_category": 60, "rate_period": 10, "loan_rate_period": 10, "interest_type": 10,
                "loan_interest_type": 10, "loan_status": 10, "bank_name": 80, "provider": 80, "item_name": 120,
                "collateral_type": 80, "lender_name": 120}


def _label(field: str) -> str:
    return field.replace("_", " ").capitalize()


def _clean_meta(meta: dict) -> dict:
    clean = dict(meta)
    for field, value in meta.items():
        if field in _DATE_FIELDS:
            clean[field] = checks.day(value, _label(field)) or ""
        elif field in _TEXT_FIELDS:
            clean[field] = str(value if value is not None else "").strip()[:_TEXT_FIELDS[field]]
        elif field in _MONEY_FIELDS or field in _OTHER_NUMBERS:
            number = checks.number(value, _label(field), most=_OTHER_NUMBERS.get(field, MAX_VALUE))
            clean[field] = int(number) if field.startswith("months_") else number
    for first, last in (("start_date", "maturity_date"), ("start_date", "end_date"), ("loan_start_date", "loan_end_date")):
        if clean.get(first) and clean.get(last) and clean[last] < clean[first]:
            raise HTTPException(400, detail=f"{_label(last)} can't be before {_label(first).lower()}.")
    if clean.get("outstanding") and clean.get("min_due", 0) > clean["outstanding"]:
        raise HTTPException(400, detail="The minimum due can't be more than the total due.")
    return clean


def _no_constant(_name):
    raise ValueError("not a number")


def _validated_entry(entry_type: str, category: str, name: str, current_value: float,
                     raw_meta: str) -> tuple[str, str, str, float, dict]:
    entry_type = entry_type.strip().lower()
    if entry_type not in ENTRY_TYPES:
        raise HTTPException(400, detail="'entry_type' must be 'asset' or 'liability'.")
    current_value = checks.number(current_value, "The value", most=MAX_VALUE)
    name, category = name.strip()[:180], category.strip()[:80]
    if not name:
        raise HTTPException(400, detail="'name' is required.")
    if not category:
        raise HTTPException(400, detail="'category' is required.")
    if len(raw_meta) > MAX_META_CHARS:
        raise HTTPException(413, detail="Entry details are too large.")
    try:
        meta = json.loads(raw_meta or "{}", parse_constant=_no_constant)
    except ValueError:
        raise HTTPException(400, detail="Entry details are not valid JSON.") from None
    if not isinstance(meta, dict):
        raise HTTPException(400, detail="Entry details must be a JSON object.")
    return entry_type, category, name, round(current_value, 2), _clean_meta(meta)


def _save_details(user_id: int, entry_id: int, entry_type: str, category: str,
                  name: str, meta: dict, *, is_update: bool) -> None:
    saver = _DETAIL_SAVERS.get(category)
    if saver:
        saver(entry_id, meta)
    if entry_type != "asset":
        return
    # Loans attached to an asset (gold loan, home loan, mortgage asset, …) are
    # tracked as their own liability. This used to run only for categories with
    # a detail table, so a "Mortgage Asset" never got its liability.
    pending = float(meta.get("loan_pending_amount") or meta.get("principal_outstanding") or 0) \
        if meta.get("has_loan") else 0
    if pending > 0:
        _sync_attached_loan(user_id, entry_id, name, meta)
    elif is_update:
        _remove_linked_liability(entry_id, user_id)


def _entry_dates(start_date: str, end_date: str) -> tuple[Optional[str], Optional[str]]:
    starts, ends = checks.day(start_date, "Start date"), checks.day(end_date, "End date")
    if starts and ends and ends < starts:
        raise HTTPException(400, detail="End date can't be before the start date.")
    return starts, ends


@router.post("/add")
def add_entry(
    user_id:       int   = Form(...),
    entry_type:    str   = Form(...),
    category:      str   = Form(...),
    name:          str   = Form(...),
    current_value: float = Form(...),
    raw_meta:      str   = Form("{}"),
    start_date:    str   = Form(""),
    end_date:      str   = Form(""),
    current_user: dict = Depends(get_current_user),
):
    require_user_id(user_id, current_user)
    entry_type, category, name, value, meta = _validated_entry(
        entry_type, category, name, current_value, raw_meta)

    starts, ends = _entry_dates(start_date, end_date)
    with db.all_or_nothing():  # a half-saved entry would count in the totals
        entry_id = db_exec(
            """INSERT INTO assets_liabilities
            (user_id,entry_type,category,name,current_value,raw_meta,start_date,end_date)
            VALUES(%s,%s,%s,%s,%s,%s,%s,%s)""",
            (user_id, entry_type, category, name, value, json.dumps(meta), starts, ends))
        _save_details(user_id, entry_id, entry_type, category, name, meta, is_update=False)
    return {"message": "Entry added", **_build_summary(user_id)}


@router.put("/update/{entry_id}")
def update_entry(
    entry_id:      int,
    user_id:       int   = Form(...),
    entry_type:    str   = Form(...),
    category:      str   = Form(...),
    name:          str   = Form(...),
    current_value: float = Form(...),
    raw_meta:      str   = Form("{}"),
    start_date:    str   = Form(""),
    end_date:      str   = Form(""),
    current_user: dict = Depends(get_current_user),
):
    require_user_id(user_id, current_user)
    entry_type, category, name, value, meta = _validated_entry(
        entry_type, category, name, current_value, raw_meta)
    existing = db_exec("SELECT id, category FROM assets_liabilities WHERE id=%s AND user_id=%s",
                       (entry_id, user_id), fetch=True)
    if not existing:
        raise HTTPException(404, "Entry not found.")

    starts, ends = _entry_dates(start_date, end_date)
    old_table = _DETAIL_TABLES.get(existing[0]["category"])
    with db.all_or_nothing():
        if old_table and old_table != _DETAIL_TABLES.get(category):
            db_exec(f"DELETE FROM {old_table} WHERE entry_id=%s", (entry_id,))  # table name from a fixed map
        db_exec("""UPDATE assets_liabilities
        SET entry_type=%s,category=%s,name=%s,current_value=%s,
        raw_meta=%s,start_date=%s,end_date=%s
        WHERE id=%s AND user_id=%s""",
        (entry_type, category, name, value, json.dumps(meta), starts, ends, entry_id, user_id))
        _save_details(user_id, entry_id, entry_type, category, name, meta, is_update=True)
    return {"message": "Entry updated", **_build_summary(user_id)}


@router.delete("/delete/{entry_id}")
def delete_entry(
    entry_id: int,
    user_id: int = Query(...),
    current_user: dict = Depends(get_current_user),
):
    require_user_id(user_id, current_user)
    existing = db_exec("SELECT id FROM assets_liabilities WHERE id=%s AND user_id=%s",
    (entry_id, user_id), fetch=True)
    if not existing:
        raise HTTPException(404, "Entry not found.")
    _remove_linked_liability(entry_id, user_id)
    db_exec("DELETE FROM assets_liabilities WHERE id=%s AND user_id=%s", (entry_id, user_id))
    # If this was an asset's auto-created loan, detach it from that asset.
    db_exec("UPDATE assets_liabilities SET linked_liab_id=NULL WHERE linked_liab_id=%s AND user_id=%s",
            (entry_id, user_id))
    return {"message": "Entry deleted", **_build_summary(user_id)}


@router.post("/ai-classify")
async def ai_classify_endpoint(
    description: str = Form(...),
    current_user: dict = Depends(get_current_user),
):
    if not description.strip():
        raise HTTPException(400, detail="'description' is required.")
    limits.CHAT_USER_LIMIT.hit(f"user:{current_user['id']}")
    return await ai_classify_other(description.strip()[:500])


# ── COMPUTE HELPERS ───────────────────────────────────────────────────────────
@router.post("/compute/vehicle")
def compute_vehicle(
    purchase_price: float = Form(...),
    purchase_date:  str   = Form(...),
    vehicle_type:   str   = Form("Car"),
):
    rates = {"Car": 15, "Bike": 20, "Scooter": 20, "Truck": 15, "Van": 15, "Other": 15}
    dep   = rates.get(vehicle_type, 15)
    purchase_price = checks.number(purchase_price, "Purchase price", most=MAX_VALUE)
    bought = date.fromisoformat(checks.day(purchase_date, "Purchase date") or date.today().isoformat())
    if bought > date.today():
        raise HTTPException(400, detail="The purchase date is in the future.")
    cv = calc_vehicle_depreciation(purchase_price, bought, dep)
    return {"current_value": cv, "depreciation_rate": dep}


@router.post("/compute/fd")
def compute_fd(
    principal:     float = Form(...),
    interest_rate: float = Form(...),
    compounding:   str   = Form("quarterly"),
    start_date:    str   = Form(...),
    maturity_date: str   = Form(...),
):
    principal = checks.number(principal, "The deposit", most=MAX_VALUE)
    interest_rate = checks.number(interest_rate, "The interest rate", most=50)
    starts, matures = checks.day(start_date, "Start date"), checks.day(maturity_date, "Maturity date")
    if not starts or not matures:
        raise HTTPException(400, "Enter the start and maturity dates.")
    sd, md = date.fromisoformat(starts), date.fromisoformat(matures)
    if md <= sd:
        raise HTTPException(400, "Maturity date must be after the start date.")
    mv = calc_fd_maturity(principal, interest_rate, sd, md, compounding)
    today = date.today()
    if today >= md:
        cv = mv
    elif today <= sd:
        cv = round(principal, 2)  # deposit hasn't started earning yet
    else:
        cv = calc_fd_maturity(principal, interest_rate, sd, today, compounding)
    return {"maturity_value": mv, "current_value": cv}


@router.post("/compute/loan")
def compute_loan(
    principal:      float = Form(...),
    principal_paid: float = Form(0),
    interest_rate:  float = Form(...),
    rate_period:    str   = Form("annual"),
    interest_type:  str   = Form("reducing"),
    tenure_months:  int   = Form(0),
):
    principal = checks.number(principal, "The loan amount", most=MAX_VALUE)
    principal_paid = checks.number(principal_paid, "The amount repaid", most=MAX_VALUE)
    interest_rate = checks.number(interest_rate, "The interest rate", most=200)
    tenure_months = int(checks.number(tenure_months, "The number of months", most=600))
    result = calc_loan_outstanding(principal, interest_rate, rate_period, interest_type, principal_paid)
    annual = interest_rate if rate_period == "annual" else interest_rate * 12
    result["emi_amount"] = calc_emi(principal, annual, tenure_months) if tenure_months > 0 else 0
    return result
def _totals(cursor, user_id: int) -> tuple[float, float]:
    cursor.execute(
        """SELECT
            SUM(CASE WHEN entry_type='asset' THEN current_value ELSE 0 END) AS total_assets,
            SUM(CASE WHEN entry_type='liability' THEN current_value ELSE 0 END) AS total_liabilities
           FROM assets_liabilities WHERE user_id=%s""",
        (user_id,),
    )
    row = cursor.fetchone() or {}
    return float(row.get("total_assets") or 0), float(row.get("total_liabilities") or 0)


def _interest_due(meta: dict, outstanding: float, today: date) -> float:
    """Interest in this month's instalment, so only the rest reduces the loan.

    A second payment in the same month (a part-prepayment) owes interest only
    for the days since the last one."""
    try:
        rate = float(meta.get("interest_rate") or meta.get("loan_interest_rate") or 0)
        original = float(meta.get("principal_original") or meta.get("loan_amount") or outstanding)
    except (TypeError, ValueError):
        return 0.0
    period = meta.get("rate_period") or meta.get("loan_rate_period") or "annual"
    flat = (meta.get("interest_type") or meta.get("loan_interest_type")) == "flat"
    month = (original if flat else outstanding) * rate / 100 / (12 if period == "annual" else 1)
    share = 1.0
    try:
        share = min(1.0, max(0, (today - date.fromisoformat(str(meta.get("last_payment_on")))).days) / 30)
    except ValueError:
        pass  # first payment recorded here: a full month's interest
    return round(max(0.0, month * share), 2)


def _adjust(meta: dict, key: str, delta: float) -> None:
    if key in meta:
        try:
            meta[key] = round(max(0.0, float(meta[key] or 0) + delta), 2)
        except (TypeError, ValueError):
            pass


@router.post("/record-payment/{item_id}")
def record_payment(
    item_id: int,
    user_id: int = Form(...),
    amount_paid: float = Form(...),
    current_user: dict = Depends(get_current_user),
):
    """Record this month's payment against an entry.

    * Liability (EMI, card bill, loan): the outstanding balance goes **down**.
      For a loan with an interest rate, this month's interest comes out of the
      payment first and only the rest reduces the loan, as a bank does it.
    * Asset (SIP instalment, EPF/PPF contribution): the holding goes **up**.
      This used to subtract contributions from assets, shrinking net worth.

    Everything runs in one transaction with the row locked, so two clicks or
    two tabs can't lose an update.
    """
    require_user_id(user_id, current_user)
    if item_id <= 0:
        raise HTTPException(400, detail="Invalid item_id")
    if not math.isfinite(amount_paid) or amount_paid <= 0 or amount_paid > 1e12:
        raise HTTPException(400, detail="amount_paid must be a positive amount")
    amount = round(amount_paid, 2)

    with db.transaction() as cur:
        cur.execute(
            "SELECT id, entry_type, category, current_value, raw_meta "
            "FROM assets_liabilities WHERE id=%s AND user_id=%s FOR UPDATE",
            (item_id, user_id),
        )
        item = cur.fetchone()
        if not item:
            raise HTTPException(404, detail="Entry not found.")
        prev_assets, prev_liabilities = _totals(cur, user_id)

        is_liability = item["entry_type"] == "liability"
        old_value = float(item["current_value"] or 0)
        try:
            meta = json.loads(item.get("raw_meta") or "{}")
            if not isinstance(meta, dict):
                meta = {}
        except ValueError:
            meta = {}
        table = _DETAIL_TABLES.get(item["category"])
        interest = 0.0
        if is_liability and table in ("nw_loan", "nw_mortgage"):
            interest = min(amount, _interest_due(meta, old_value, date.today()))
            meta["last_payment_on"] = date.today().isoformat()
        new_value = round(max(0.0, old_value - (amount - interest)), 2) if is_liability else round(old_value + amount, 2)
        if new_value > MAX_VALUE:
            raise HTTPException(400, detail="That amount is too large.")
        applied = round(old_value - new_value, 2) if is_liability else amount  # never "pay" below zero
        if is_liability:
            for key in ("principal_outstanding", "outstanding", "current_balance"):
                _adjust(meta, key, -applied)
            _adjust(meta, "principal_paid", applied)
            _adjust(meta, "paid_amount", applied)
        else:
            for key in ("current_balance", "current_value", "invested_amount"):
                _adjust(meta, key, applied)

        cur.execute(
            "UPDATE assets_liabilities SET current_value=%s, raw_meta=%s WHERE id=%s AND user_id=%s",
            (new_value, json.dumps(meta), item_id, user_id),
        )

        # Keep the per-category detail rows in step so the detail view matches.
        if is_liability and table in ("nw_loan", "nw_mortgage"):
            cur.execute(
                f"UPDATE {table} SET principal_outstanding=%s, "
                "principal_paid=COALESCE(principal_paid,0)+%s WHERE entry_id=%s",
                (new_value, applied, item_id),
            )
        elif is_liability and table == "nw_credit_card":
            cur.execute("UPDATE nw_credit_card SET outstanding=%s WHERE entry_id=%s", (new_value, item_id))
        elif is_liability and table == "nw_emi":
            cur.execute(
                "UPDATE nw_emi SET paid_amount=COALESCE(paid_amount,0)+%s, "
                "months_paid=LEAST(COALESCE(months_paid,0)+1, GREATEST(COALESCE(months_total,0),1)) "
                "WHERE entry_id=%s",
                (applied, item_id),
            )
        elif not is_liability and table == "nw_investment":
            cur.execute(
                "UPDATE nw_investment SET current_value=COALESCE(current_value,0)+%s, "
                "invested_amount=COALESCE(invested_amount,0)+%s WHERE entry_id=%s",
                (applied, applied, item_id),
            )

        # A loan auto-created from an asset is re-synced from the asset's
        # fields whenever that asset is edited; update them too so a later
        # edit doesn't bring the old balance back.
        if is_liability and meta.get("asset_entry_id"):
            cur.execute(
                "SELECT id, raw_meta FROM assets_liabilities WHERE id=%s AND user_id=%s FOR UPDATE",
                (meta["asset_entry_id"], user_id),
            )
            parent = cur.fetchone()
            if parent:
                try:
                    parent_meta = json.loads(parent.get("raw_meta") or "{}")
                except ValueError:
                    parent_meta = {}
                if isinstance(parent_meta, dict):
                    parent_meta["loan_pending_amount"] = new_value
                    _adjust(parent_meta, "loan_paid_amount", applied)
                    cur.execute(
                        "UPDATE assets_liabilities SET raw_meta=%s WHERE id=%s AND user_id=%s",
                        (json.dumps(parent_meta), parent["id"], user_id),
                    )

        total_assets, total_liabilities = _totals(cur, user_id)

    _snapshot(user_id, total_assets, total_liabilities)
    logger.info("Recorded %s on entry %s.", "payment" if is_liability else "contribution", item_id)
    return {
        "message": "Payment recorded" if is_liability else "Contribution recorded",
        "item_id": item_id,
        "entry_type": item["entry_type"],
        "interest_part": interest,
        "previous_value": old_value,
        "new_value": new_value,
        "amount_paid": applied,
        "total_assets": total_assets,
        "total_liabilities": total_liabilities,
        "previous_net_worth": round(prev_assets - prev_liabilities, 2),
        "net_worth": round(total_assets - total_liabilities, 2),
    }
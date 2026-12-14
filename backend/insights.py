"""Read-side helpers over a user's saved data.

* Monthly income/expense totals across every saved statement (charts).
* Budget status for the month, from every source (alerts).
* A compact plain-text summary of the user's finances that the AI Advisor
  gets in its system prompt, so it can answer "how am I doing?" with real
  numbers.
"""

from __future__ import annotations

import json
import logging
import re
import threading
from collections import Counter, OrderedDict
from functools import lru_cache
from datetime import date, datetime, timedelta

from . import crypto, db
from .rupees import inr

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


MAX_QUIET_DAYS = 10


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


def data_gaps(user_id: int, txns: list[dict]) -> list[tuple[date, date]]:
    """Stretches nobody told us about: more than MAX_QUIET_DAYS between two
    transactions, and no statement that spans them. "Nothing spent" and "no
    statement for November" look the same in the rows; they are not the same."""
    days = sorted({t["date"] for t in txns})
    holes = [(a, b) for a, b in zip(days, days[1:]) if (b - a).days > MAX_QUIET_DAYS]
    if not holes:
        return []
    periods = [(r["period_start"], r["period_end"]) for r in db.execute(
        "SELECT period_start, period_end FROM user_statements WHERE user_id=%s AND period_end IS NOT NULL",
        (user_id,), fetch=True) or []]
    return [(a + timedelta(days=1), b - timedelta(days=1)) for a, b in holes
            if not any(start <= a and b <= end for start, end in periods)]


def monthly_totals(user_id: int, months: int = 6, txns: list[dict] | None = None) -> list[dict]:
    """Income/expense per calendar month across statements and manual entries."""
    buckets: dict[str, dict] = {}
    for txn in all_transactions(user_id) if txns is None else txns:
        bucket = buckets.setdefault(txn["date"].strftime("%Y-%m"), {"income": 0.0, "expense": 0.0, "count": 0})
        if txn["amount"] >= 0:
            bucket["income"] += txn["amount"]
        else:
            bucket["expense"] += -txn["amount"]
        bucket["count"] += 1
    ordered = sorted(buckets.items())[-months:]
    return [{"month": k, "income": round(v["income"], 2), "expense": round(v["expense"], 2), "count": v["count"]}
            for k, v in ordered]


def month_key(day: date) -> str:
    return f"{day.year}-{day.month:02d}"


def current_month(txns: list[dict], today: date | None = None) -> str | None:
    """The month that "this month" means: the calendar month once something is
    recorded in it, otherwise the latest month with data (people often upload
    last month's statement)."""
    if not txns:
        return None
    now = month_key(today or date.today())
    months = {month_key(t["date"]) for t in txns}
    return now if now in months else max((m for m in months if m < now), default=min(months))


def category_totals(txns: list[dict], month: str) -> dict[str, float]:
    """Money spent per category in one month ("2026-12")."""
    totals: dict[str, float] = {}
    for t in txns:
        if t["amount"] < 0 and month_key(t["date"]) == month:
            totals[t["cat"]] = totals.get(t["cat"], 0.0) - t["amount"]
    return {cat: round(value, 2) for cat, value in totals.items()}


def month_category_totals(user_id: int, txns: list[dict] | None = None) -> dict[str, float]:
    txns = all_transactions(user_id) if txns is None else txns
    month = current_month(txns)
    return category_totals(txns, month) if month else {}


def budget_status(user_id: int, txns: list[dict] | None = None) -> list[dict]:
    """This month's spending against each budget, from every source."""
    budgets = db.execute("SELECT category, amount FROM user_budgets WHERE user_id=%s", (user_id,), fetch=True) or []
    if not budgets:
        return []
    txns = all_transactions(user_id) if txns is None else txns
    month = current_month(txns)
    spent = category_totals(txns, month) if month else {}
    status = []
    for row in budgets:
        limit = float(row["amount"] or 0)
        if limit <= 0:
            continue
        used = float(spent.get(row["category"], 0) or 0)
        status.append({"category": row["category"], "limit": limit, "spent": round(used, 2),
                       "pct": round(used / limit * 100) if limit else 0, "month": month})
    return sorted(status, key=lambda s: -s["pct"])


def _inr(value) -> str:
    try:
        return inr(float(value))
    except (TypeError, ValueError):
        return "unknown"


def financial_context(user_id: int) -> str:
    """Plain-text snapshot of the user's saved finances for the AI prompt."""
    lines: list[str] = []
    txns = all_transactions(user_id)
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
    month = current_month(txns)
    top = sorted(category_totals(txns, month).items(), key=lambda kv: -kv[1])[:6] if month else []
    if top:
        lines.append(f"Top spending categories in {month}: " + ", ".join(f"{k} {_inr(v)}" for k, v in top) + ".")
    trend = monthly_totals(user_id, months=3, txns=txns)
    if len(trend) > 1:
        lines.append("Recent months (income/expense): " + "; ".join(
            f"{m['month']} {_inr(m['income'])}/{_inr(m['expense'])}" for m in trend) + ".")
    budgets = budget_status(user_id, txns)
    if budgets:
        lines.append(f"Budgets for {budgets[0].get('month') or 'this month'} (spent of limit): " + ", ".join(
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
# Merged transactions are kept in memory for a short while, because one page
# asks for them many times. They stay in this process only (statements are
# encrypted everywhere else) and are reused only while a cheap check of the
# stored rows shows that nothing changed, so no write has to clear them.
_merged: "OrderedDict[int, tuple[tuple, list[dict]]]" = OrderedDict()
_merged_lock = threading.Lock()
MAX_CACHED_ROWS = 150_000


def _stamp(user_id: int) -> tuple | None:
    """Changes whenever any saved transaction of this person changes."""
    try:
        statements = db.execute(
            f"SELECT id, CRC32(transactions_json) AS crc FROM user_statements WHERE user_id=%s {LATEST_FIRST} LIMIT %s",
            (user_id, KEEP_STATEMENTS), fetch=True) or []
        manual = db.execute(
            "SELECT COUNT(*) AS n, COALESCE(MAX(id), 0) AS newest, COALESCE(BIT_XOR(CRC32(CONCAT_WS('|', id, txn_date,"
            " description, amount, category, source, ref))), 0) AS crc FROM manual_transactions WHERE user_id=%s",
            (user_id,), fetch=True) or []
        return (tuple((r["id"], r["crc"]) for r in statements),
                tuple((r["n"], r["newest"], r["crc"]) for r in manual))
    except Exception:  # older schema or a test double: just don't cache
        return None


def all_transactions(user_id: int) -> list[dict]:
    """Every saved transaction once, oldest first.

    Each item: {date, desc, amount (signed), cat, source}.
    """
    stamp = _stamp(user_id)
    if stamp is not None:
        with _merged_lock:
            hit = _merged.get(user_id)
            if hit and hit[0] == stamp:
                _merged.move_to_end(user_id)
                return [dict(t) for t in hit[1]]
    txns = _merge_transactions(user_id)
    if stamp is not None and len(txns) <= MAX_CACHED_ROWS:
        with _merged_lock:
            _merged[user_id] = (stamp, txns)
            _merged.move_to_end(user_id)
            while sum(len(rows) for _, rows in _merged.values()) > MAX_CACHED_ROWS:
                _merged.popitem(last=False)
        return [dict(t) for t in txns]
    return txns


def _merge_transactions(user_id: int) -> list[dict]:
    out: list[dict] = []
    counted: Counter = Counter()
    for row in _statements(user_id):
        # Statements can overlap, so a row already taken from another statement
        # is skipped. Two equal rows inside one statement are two payments (two
        # ₹20 teas on the same day) and both count.
        in_this: Counter = Counter()
        for txn in _transactions(row):
            when = statement_txn_date(txn.get("date"), row.get("uploaded_at"))
            if when is None:
                continue
            amount = _signed_amount(txn)
            if not amount:
                continue
            desc = str(txn.get("desc") or txn.get("description") or "").strip()
            key = (when.isoformat(), desc[:60], round(amount, 2))
            in_this[key] += 1
            if in_this[key] <= counted[key]:
                continue
            out.append({"date": when, "desc": desc, "amount": amount, "cat": str(txn.get("cat") or "Others"),
                        "source": "statement"})
        counted |= in_this
    out.extend(_not_on_statement(_manual_rows(user_id), out))
    return sorted(out, key=lambda t: t["date"])


AUTOMATIC = {"sms", "phone_sms", "phone_alert", "email", "alert", "receipt"}


def _payee_words(text: str) -> set[str]:
    return {w for w in re.split(r"[^a-z]+", (text or "").lower())
            if len(w) >= 3 and w not in _NOISE and w not in _PLAIN_WORDS}


def _not_on_statement(manual: list[dict], statement: list[dict]) -> list[dict]:
    """SMS, receipt, e-mail and hand-typed rows that no statement row already covers.

    A statement row covers at most one of them: the same amount within a day,
    and the same bank reference or payee. A hand-typed entry is dropped only
    when its name matches too; a plain "₹500" on the statement never hides it."""
    by_amount: dict[float, list[dict]] = {}
    for t in statement:
        by_amount.setdefault(round(t["amount"], 2), []).append(t)
    used: set[int] = set()
    pending = []
    for row in manual:
        ref = re.sub(r"\D", "", str(row.get("ref") or ""))
        pending.append((row, round(float(row["amount"]), 2), ref if len(ref) >= 6 else "", _payee_words(row["description"])))

    def score(row, ref, words, t) -> int:
        gap = abs((t["date"] - row["txn_date"]).days)
        if ref and ref in re.sub(r"[^\d ]", " ", t["desc"]):
            return 3 if gap <= 3 else 0
        if gap > 1:
            return 0
        theirs = _payee_words(t["desc"])
        glued = re.sub(r"[^a-z]", "", t["desc"].lower())
        if words and (words & theirs or any(len(w) >= 5 and w in glued for w in words)):
            return 2
        if row["source"] not in AUTOMATIC:
            return 0
        if not words or not theirs:
            return 1  # one side has no name to compare
        return 1 if row["source"] == "receipt" and gap == 0 else 0  # shops often trade under another name

    out = []
    covered: set[int] = set()
    for wanted in (3, 2, 1):  # surest matches first
        for i, (row, amount, ref, words) in enumerate(pending):
            if i in covered:
                continue
            for t in by_amount.get(amount, ()):
                if id(t) not in used and score(row, ref, words, t) == wanted:
                    used.add(id(t))
                    covered.add(i)
                    break
    for i, (row, amount, _ref, _words) in enumerate(pending):
        if i not in covered:
            out.append({"date": row["txn_date"], "desc": row["description"], "amount": amount,
                        "cat": row["category"] or "Others", "source": row["source"], "manual_id": row["id"]})
    return out


def _manual_rows(user_id: int) -> list[dict]:
    try:
        return db.execute(
            "SELECT id, txn_date, description, amount, category, source, ref FROM manual_transactions "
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


# Words bank messages use when they don't name who was paid.
_PLAIN_WORDS = {"bank", "cash", "paid", "spend", "spent", "sms", "wdl", "withdrawal", "purchase", "yesb", "hdfc", "icici", "sbin",
                "utib", "okaxis", "okicici", "oksbi", "okhdfcbank", "ybl", "ibl", "axl", "com"}


# The same descriptions are looked at again on every visit, for every card on Home.
_WORD = re.compile(r"[a-z]{3,}")
_HINT = re.compile(r"\b(?:" + "|".join(map(re.escape, sorted(SUBSCRIPTION_HINTS, key=len, reverse=True))) + r")\b")
_HINT_ORDER = {hint: i for i, hint in enumerate(SUBSCRIPTION_HINTS)}


@lru_cache(maxsize=50_000)
def merchant_of(desc: str) -> str:
    words = [w for w in _WORD.findall((desc or "").lower()) if w not in _NOISE]
    return " ".join(words[:2])


@lru_cache(maxsize=50_000)
def _subscription_name(desc: str) -> str | None:
    found = _HINT.findall((desc or "").lower())
    return SUBSCRIPTION_HINTS[min(found, key=_HINT_ORDER.__getitem__)] if found else None


def recurring_bills(user_id: int, today: date | None = None, txns: list[dict] | None = None) -> list[dict]:
    """Debits that repeat every month (or are known subscriptions), with the next due date."""
    today = today or date.today()
    groups: dict[str, list[dict]] = {}
    for txn in all_transactions(user_id) if txns is None else txns:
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


# Paid once a month: never multiplied up by "spent so far ÷ days so far".
FIXED_CATEGORIES = {"Rent & Utilities", "Loan / EMI", "Insurance", "Investment", "Mobile & Internet", "Education"}


def spending_forecast(user_id: int, txns: list[dict] | None = None, bills: list[dict] | None = None) -> dict | None:
    """'You'll spend about ₹X this month', for the current month in the data.

    Everyday spending continues at the same daily pace; rent, EMIs and other
    monthly bills count once, plus any that are still due before month end."""
    txns = all_transactions(user_id) if txns is None else txns
    month = current_month(txns)
    if not month:
        return None
    in_month = [t for t in txns if month_key(t["date"]) == month]
    last_day = max(t["date"] for t in in_month)
    spent = sum(-t["amount"] for t in in_month if t["amount"] < 0)
    income = sum(t["amount"] for t in in_month if t["amount"] > 0)
    days = _days_in_month(last_day)
    elapsed = max(1, last_day.day)
    bills = recurring_bills(user_id, txns=txns) if bills is None else bills
    keys = {b["key"] for b in bills}
    everyday = sum(-t["amount"] for t in in_month
                   if t["amount"] < 0 and t["cat"] not in FIXED_CATEGORIES and not _is_recurring(t, keys))
    year, number = last_day.year, last_day.month
    previous = month_key(date(year, number, 1) - timedelta(days=1))
    still_due = 0.0
    for bill in bills:
        paid = date.fromisoformat(bill["last_date"])
        if month_key(paid) == previous and min(paid.day, days) > elapsed:
            still_due += bill["amount"]
    projected = spent if elapsed >= days else spent + everyday / elapsed * (days - elapsed) + still_due
    prev_spent = sum(-t["amount"] for t in txns if month_key(t["date"]) == previous and t["amount"] < 0)
    return {
        "month": month,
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
    ("2027-09-04", "Ganesh Chaturthi"), ("2027-09-12", "Onam"), ("2027-10-09", "Dussehra"), ("2027-10-29", "Diwali"),
    ("2027-12-25", "Christmas"),
    # 2028: only dates found in a published calendar so far. Add the rest from the
    # Government of India holiday list for 2028 when it is out.
    ("2028-01-15", "Pongal & Makar Sankranti"), ("2028-02-26", "Eid al-Fitr"), ("2028-03-11", "Holi"), ("2028-12-25", "Christmas"),
]
FESTIVAL_TIPS = {
    "Diwali": "Gifts, sweets, travel and sales add up fast. Start a small Diwali fund now so it doesn't land on a credit card.",
    "Akshaya Tritiya": "Thinking of gold? Compare a gold ETF or gold mutual fund with jewellery first: making charges and GST don't come back when you sell.",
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
    if txns:  # older rows cannot change the answer
        since = max(t["date"] for t in txns).toordinal() - 60
        txns = [t for t in txns if t["date"].toordinal() > since]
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
    all_bills = recurring_bills(user_id, txns=txns)
    forecast = spending_forecast(user_id, txns, all_bills)
    budgets = budget_status(user_id, txns)
    limit_total = sum(b["limit"] for b in budgets)
    spent_total = sum(b["spent"] for b in budgets)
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
        "festival": festival,
        "cards": cards[:3],
        "has_data": bool(txns),
    }

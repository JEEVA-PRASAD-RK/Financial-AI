"""One-time repairs of data that an earlier version saved wrongly.

Each repair finds its own rows, proves the mistake before touching anything and
leaves nothing behind for a second run, so running it at every start is safe.
"""
from __future__ import annotations

import json
import logging
import re

from . import crypto, db
from .bank_parser import categorise

logger = logging.getLogger(__name__)

# "UPI-Debit-1234…-Navi Bill Payments-I 20260102000000001 -₹379"
_TAIL = re.compile(r"^(?P<name>.*?)\s+\d{13,20}\s*(?P<sign>[-−]?)\s*(?:₹\s*(?P<amount>[\d,]+(?:\.\d{1,2})?)?)?(?:\s*₹)?\s*$")


def corrected_slice_rows(rows: list[dict]) -> list[dict] | None:
    """Slice statements print "₹379 ₹621.00": the payment, then the balance after
    it. Whole rupees were skipped, so the balance was saved as the payment. The
    real amount is still at the end of the description.

    Returns corrected copies, or None when these rows are something else. The
    running balance has to agree with the corrected amounts."""
    fixed, linked, agreed, changed = [], 0, 0, 0
    balance = None
    for row in rows:
        row = dict(row)
        hit = _TAIL.match(str(row.get("desc") or ""))
        try:
            stored = abs(float(row.get("amount") or 0))
        except (TypeError, ValueError):
            return None
        if not hit:
            fixed.append(row)
            balance = None
            continue
        debit = str(row.get("type") or "").lower() == "debit"
        value = stored
        if hit["amount"]:
            value = float(hit["amount"].replace(",", ""))
            if balance is not None:
                linked += 1
                agreed += abs(balance + (-value if debit else value) - stored) < 0.011
            balance = stored
            changed += abs(value - stored) > 0.005
        elif balance is not None:
            balance = round(balance + (-value if debit else value), 2)
        row.update(desc=hit["name"].strip(), raw_amount=value, amount=-value if debit else value)
        fixed.append(row)
    if not changed or linked < 1 or agreed < linked * 0.9:
        return None
    return fixed


def fix_slice_statements() -> set[int]:
    """Correct saved Slice statements; returns the people whose numbers changed."""
    from . import features, insights  # local import: features imports insights, which imports db
    from .engage import reopen_challenges
    people: set[int] = set()
    last_id = 0
    while True:
        batch = db.execute("SELECT id, user_id, transactions_json FROM user_statements WHERE id > %s ORDER BY id LIMIT 100",
                           (last_id,), fetch=True) or []
        if not batch:
            break
        for saved in batch:
            last_id = saved["id"]
            rows = corrected_slice_rows(insights._transactions(saved))
            if rows is None:
                continue
            for row in rows:
                found = categorise(row["desc"])
                # The name alone may say less than what was known when it was saved.
                if found not in ("UPI Payment", "Others") or not row.get("cat"):
                    row["cat"] = found
            rows = features.apply_rules(saved["user_id"], rows)
            totals: dict[str, float] = {}
            for row in rows:
                if row["amount"] < 0:
                    totals[row["cat"]] = round(totals.get(row["cat"], 0) - row["amount"], 2)
            db.execute(
                "UPDATE user_statements SET transactions_json=%s, cat_totals_json=%s, total_income=%s, total_expense=%s WHERE id=%s",
                (crypto.seal(json.dumps(rows)), json.dumps(totals),
                 round(sum(r["amount"] for r in rows if r["amount"] > 0), 2),
                 round(sum(-r["amount"] for r in rows if r["amount"] < 0), 2), saved["id"]))
            people.add(saved["user_id"])
            logger.info("Corrected the amounts of saved statement %s.", saved["id"])
    for user_id in people:
        reopen_challenges(user_id)  # they were judged on the wrong amounts
    return people

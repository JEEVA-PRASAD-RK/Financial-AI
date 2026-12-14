"""Streaks, challenges, Wrapped and invite rewards."""
from backend import no_real_db  # noqa: F401  (must come first)
import json
import unittest
from datetime import date, timedelta
from unittest import mock

from backend import engage


def day(n):
    return date(2026, 11, 1) + timedelta(days=n)


def debit(d, desc, amount, cat="Others"):
    return {"date": d, "desc": desc, "amount": -amount, "cat": cat}


class StreakTests(unittest.TestCase):
    def test_under_days_grow_over_day_cools_not_resets(self):
        daily = {day(i): 100 for i in range(10)}
        daily[day(10)] = 5000  # one big day
        r = engage.replay_streak(daily, day(0), day(12), allowance=500, freezes=0)
        states = [d["state"] for d in r["days"]]
        self.assertEqual(states[10], "over")
        self.assertEqual(r["best"], 10)
        self.assertEqual(r["current"], 5 + 2)  # halved to 5, then two more good days

    def test_freeze_protects_the_streak(self):
        daily = {day(3): 9000}
        r = engage.replay_streak(daily, day(0), day(5), allowance=500, freezes=1)
        self.assertEqual(r["days"][3]["state"], "frozen")
        self.assertEqual(r["current"], 5)
        self.assertEqual(r["freezes_used"], 1)

    def test_days_without_a_statement_are_left_out(self):
        r = engage.replay_streak({}, day(0), day(19), allowance=500, freezes=0, gaps=[(day(5), day(14))])
        self.assertEqual(r["current"], 10)  # twenty days, ten of them nobody knows about
        self.assertEqual([d["state"] for d in r["days"]].count("unknown"), 10)

    def test_a_freeze_does_not_rescue_days_before_it_was_earned(self):
        daily = {day(3): 9000, day(8): 9000}
        r = engage.replay_streak(daily, day(0), day(9), allowance=500, freezes=[day(6)])
        self.assertEqual([r["days"][i]["state"] for i in (3, 8)], ["over", "frozen"])

    def test_monthly_costs_do_not_raise_the_daily_budget(self):
        budgets = [{"category": "Others", "amount": 3000}, {"category": "Loan / EMI", "amount": 60000}, {"category": "Housing", "amount": 30000}]
        with mock.patch.object(engage, "_budget_rows", return_value=budgets):
            self.assertAlmostEqual(engage.daily_allowance(1, {"debits": [], "data_start": None, "data_end": None})[0], 3000 * 12 / 365, delta=0.5)

    def test_no_data_means_no_streak(self):
        with mock.patch.object(engage, "_context", return_value={"txns": [], "debits": [], "data_end": None, "data_start": None}), \
             mock.patch.object(engage, "_budget_rows", return_value=[]), mock.patch.object(engage, "_freezes", return_value=0):
            s = engage.streak(1, today=day(5))
        self.assertFalse(s["has_data"])
        self.assertEqual(s["next_badge"], 7)

    def test_badges(self):
        ctx = {"txns": [debit(day(0), "x", 10)], "debits": [debit(day(0), "x", 10)], "data_start": day(0), "data_end": day(29)}
        with mock.patch.object(engage, "_budget_rows", return_value=[{"category": "Others", "amount": 30000}]), \
             mock.patch.object(engage, "_freezes", return_value=0):
            s = engage.streak(1, today=day(31), ctx=ctx)
        self.assertEqual(s["current"], 30)
        self.assertEqual([b["earned"] for b in s["badges"]], [True, True, False])
        self.assertEqual(s["next_badge"], 100)
        self.assertEqual(s["lag_days"], 2)


class ChallengeTests(unittest.TestCase):
    CTX = {
        "txns": [], "data_start": day(0), "data_end": day(20),
        "debits": [debit(day(0), "SWIGGY ORDER", 450, "Food & Dining"),   # Sun 1 Nov
                   debit(day(6), "ZOMATO", 600, "Food & Dining"),          # Sat 7 Nov
                   debit(day(7), "SWIGGY", 500, "Food & Dining"),          # Sun 8 Nov
                   debit(day(13), "SWIGGY", 520, "Food & Dining"),         # Sat 14 Nov
                   debit(day(10), "AMAZON", 2500, "Shopping"),
                   debit(day(17), "MYNTRA", 1800, "Shopping")],
    }

    def row(self, rule, start, end, status="active"):
        return {"id": 1, "rule_json": json.dumps(rule), "start_date": start, "end_date": end, "status": status,
                "title": "t", "template": "x", "saving": 100}

    def test_no_delivery_weekend_failed_and_passed(self):
        rule = {"type": "merchant_zero", "pattern": engage.DELIVERY.pattern}
        failed = engage.evaluate(self.row(rule, day(6), day(7)), self.CTX, today=day(21))
        self.assertEqual(failed["status"], "failed")
        passed = engage.evaluate(self.row(rule, day(20), day(20)), self.CTX, today=day(21))
        self.assertEqual(passed["status"], "completed")

    def test_category_cap_progress_and_awaiting(self):
        rule = {"type": "category_cap", "category": "Shopping", "cap": 2000}
        ev = engage.evaluate(self.row(rule, day(15), day(21)), self.CTX, today=day(23))
        self.assertEqual(ev["status"], "awaiting")  # data stops at day 20, window ends day 21
        self.assertAlmostEqual(ev["progress"], 0.9)
        self.assertEqual(ev["note"], "₹1,800 of ₹2,000")

    def test_no_spend_days(self):
        rule = {"type": "no_spend_days", "target": 2}
        ev = engage.evaluate(self.row(rule, day(10), day(16)), self.CTX, today=day(22))
        self.assertEqual(ev["status"], "completed")  # 5 of 7 days had no spending
        self.assertEqual(ev["note"], "5 of 2 no-spend days")

    def test_uncovered_days_do_not_win_a_challenge(self):
        row = {"rule_json": json.dumps({"type": "no_spend_days", "count": 2}), "start_date": day(1), "end_date": day(5), "status": "active"}
        ctx = {**self.CTX, "gaps": [(day(2), day(4))], "debits": [debit(day(5), "SHOP", 50)]}
        r = engage.evaluate(row, ctx, today=day(21))
        self.assertEqual((r["status"], r["note"]), ("awaiting", "1 of 2 no-spend days"))
        self.assertEqual(engage.evaluate(row, {**ctx, "gaps": []}, today=day(21))["status"], "completed")

    def test_suggestions_come_from_habits(self):
        ctx = dict(self.CTX)
        with mock.patch.object(engage.db, "execute", return_value=[]):
            ideas = engage.suggestions(1, today=day(18), ctx=ctx)  # Thursday 19 Nov
        templates = [i["template"] for i in ideas]
        self.assertIn("no_delivery_weekend", templates)
        self.assertIn("no_spend_days_2", templates)
        weekend = next(i for i in ideas if i["template"] == "no_delivery_weekend")
        self.assertEqual(weekend["start_date"], "2026-11-21")  # the coming Saturday
        self.assertEqual(weekend["end_date"], "2026-11-22")
        self.assertTrue(all(i["saving"] >= 0 for i in ideas))

    def test_weekend_window(self):
        self.assertEqual(engage._window("weekend", date(2026, 11, 28)), (date(2026, 11, 28), date(2026, 11, 29)))
        self.assertEqual(engage._window("weekend", date(2026, 11, 29)), (date(2026, 11, 29), date(2026, 11, 29)))
        self.assertEqual(engage._window("week", date(2026, 11, 25)), (date(2026, 11, 25), date(2026, 12, 1)))


class WrappedTests(unittest.TestCase):
    def test_percentages_only(self):
        txns = [
            {"date": date(2026, 10, 1), "desc": "SALARY", "amount": 80000, "cat": "Salary / Income"},
            {"date": date(2026, 10, 5), "desc": "SWIGGY", "amount": -4000, "cat": "Food & Dining"},
            {"date": date(2026, 10, 9), "desc": "AMAZON", "amount": -6000, "cat": "Shopping"},
            {"date": date(2026, 11, 1), "desc": "SALARY", "amount": 80000, "cat": "Salary / Income"},
            {"date": date(2026, 11, 5), "desc": "SWIGGY", "amount": -1000, "cat": "Food & Dining"},
            {"date": date(2026, 11, 9), "desc": "AMAZON", "amount": -5000, "cat": "Shopping"},
            {"date": date(2026, 11, 30), "desc": "TEA", "amount": -50, "cat": "Food & Dining"},
        ]
        ctx = {"txns": txns, "debits": [t for t in txns if t["amount"] < 0],
               "data_start": date(2026, 10, 1), "data_end": date(2026, 11, 30)}
        with mock.patch.object(engage, "_context", return_value=ctx), \
             mock.patch.object(engage, "streak", return_value={"has_data": True, "best_by_month": {"2026-11": 13}}), \
             mock.patch.object(engage.db, "execute", return_value=[{"n": 0}]), \
             mock.patch.object(engage, "ensure_referral_code", return_value="ABCD2345"):
            w = engage.wrapped(1, today=date(2026, 12, 2), first_name="Asha")
        self.assertEqual(w["month"], "2026-11")
        texts = {s["text"]: s["big"] for s in w["stats"]}
        self.assertEqual(texts["of my income saved"], "92%")
        self.assertEqual(texts["less on food delivery"], "75%")
        self.assertEqual(texts["day budget streak"], "13")
        for s in w["stats"]:
            self.assertNotIn("₹", s["big"] + s["text"])  # never amounts
        self.assertEqual(w["invite_code"], "ABCD2345")


class InviteTests(unittest.TestCase):
    def test_referrer_code_validation(self):
        self.assertIsNone(engage.referrer_for("bad code!"))
        self.assertIsNone(engage.referrer_for(None))
        self.assertIsNone(engage.referrer_for(object()))
        with mock.patch.object(engage.db, "execute", return_value=[{"id": 9}]) as ex:
            self.assertEqual(engage.referrer_for(" abcd2345 "), 9)
        self.assertEqual(ex.call_args[0][1], ("ABCD2345",))


if __name__ == "__main__":
    unittest.main()

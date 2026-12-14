"""Safe to spend, budget and subscription alerts, phone messages, the daily check-in."""
from backend import no_real_db  # noqa: F401  (must come first)
import unittest
from datetime import date, timedelta
from unittest import mock

from backend import checkin, features, insights, phone, push, spend, tax, tools

TODAY = date(2026, 12, 14)


def txn(day, desc, amount, cat="Others"):
    return {"date": date.fromisoformat(day), "desc": desc, "amount": float(amount), "cat": cat, "source": "statement"}


def month_rows(income=60000, extra=()):
    rows = []
    for m in ("09", "10", "11"):
        rows += [txn(f"2026-{m}-01", "ACME TECH SALARY", income, "Salary / Income"), txn(f"2026-{m}-05", "HOUSE RENT LANDLORD", -15000, "Rent & Utilities"),
                 txn(f"2026-{m}-20", "NETFLIX.COM", -499, "Entertainment"), txn(f"2026-{m}-12", "SWIGGY ORDER", -900, "Food & Dining")]
    rows += [txn("2026-12-01", "ACME TECH SALARY", income, "Salary / Income"), txn("2026-12-05", "HOUSE RENT LANDLORD", -15000, "Rent & Utilities")]
    return sorted(rows + list(extra), key=lambda t: t["date"])


class Base(unittest.TestCase):
    """Runs the real code with made-up rows instead of a database."""

    def setUp(self):
        self.txns, self.budgets, self.goals, self.profile, self.cards, self.trials = month_rows(), [], [], [], [], []
        for p in (mock.patch.object(insights, "all_transactions", side_effect=lambda uid: [dict(t) for t in self.txns]),
                  mock.patch.object(tools, "cards", side_effect=lambda uid, today=None: self.cards),
                  mock.patch("backend.db.execute", side_effect=self.execute)):
            p.start()
            self.addCleanup(p.stop)

    def execute(self, sql, params=(), fetch=False):
        sql = " ".join(sql.split())
        for needle, rows in (("FROM user_budgets", self.budgets), ("FROM user_goals", self.goals), ("FROM user_profiles", self.profile),
                             ("FROM user_trials", self.trials), ("FROM user_settings", []), ("FROM user_statements", [])):
            if needle in sql:
                return rows
        raise AssertionError("unexpected SQL: " + sql)


class SafeToSpendTests(Base):
    def test_bills_and_days_left_are_counted(self):
        s = spend.safe_to_spend(1, TODAY)
        # 60,000 − 15,000 rent already paid − 499 Netflix still to come, over 18 days (14–31 December).
        self.assertTrue(s["ready"])
        self.assertEqual((s["parts"]["spent"], s["days_left"]), (15000, 18))
        self.assertGreaterEqual(s["parts"]["bills"], 499)
        self.assertEqual(s["left"], 45000 - s["parts"]["bills"])
        self.assertEqual(s["today"], round(s["left"] / 18))
        self.assertEqual(s["limited_by"], "income")

    def test_counts_down_during_the_day(self):
        before = spend.safe_to_spend(1, TODAY)["today"]
        self.txns = month_rows(extra=[txn("2026-12-14", "CHAI POINT", -500, "Food & Dining")])
        after = spend.safe_to_spend(1, TODAY)
        self.assertEqual(after["today"], before - 500)
        self.assertEqual(after["per_day"], before)

    def test_goals_and_cards_are_put_aside(self):
        self.goals = [{"name": "Trip", "target": 12000, "saved": 0, "target_date": TODAY + timedelta(days=122)}]
        self.cards = [{"paid": False, "current_due": 5000, "due_date": "2026-12-20"}, {"paid": False, "current_due": 900, "due_date": "2027-01-04"},
                      {"paid": True, "current_due": 7000, "due_date": "2026-12-18"}]
        s = spend.safe_to_spend(1, TODAY)
        self.assertEqual(s["parts"]["cards"], 5000)
        self.assertAlmostEqual(s["parts"]["goals"], 2994, delta=10)

    def test_a_goal_that_is_too_big_leaves_half(self):
        self.goals = [{"name": "House", "target": 5_000_000, "saved": 0, "target_date": TODAY + timedelta(days=122)}]
        s = spend.safe_to_spend(1, TODAY)
        self.assertGreater(s["today"], 0)
        self.assertGreater(s["parts"]["goals_wanted"], s["parts"]["goals"])

    def test_budgets_decide_when_they_cover_everyday_spending(self):
        self.txns = month_rows(extra=[txn("2026-12-02", "SARAVANA HOTEL", -200, "Food & Dining")])
        self.budgets = [{"category": "Food & Dining", "amount": 2000}]
        s = spend.safe_to_spend(1, TODAY)
        self.assertEqual((s["limited_by"], s["left"], s["today"]), ("budgets", 1800, 100))

    def test_one_small_budget_does_not_cap_everything(self):
        self.txns = month_rows(extra=[txn("2026-12-02", "MYNTRA", -4000, "Shopping"), txn("2026-12-03", "UBER", -1500, "Transport")])
        self.budgets = [{"category": "Food & Dining", "amount": 1800}]
        self.assertEqual(spend.safe_to_spend(1, TODAY)["limited_by"], "income")

    def test_overspent_month_says_so_and_never_goes_negative(self):
        self.txns = month_rows(extra=[txn("2026-12-10", "LAPTOP", -50000, "Shopping")])
        s = spend.safe_to_spend(1, TODAY)
        self.assertEqual((s["state"], s["today"]), ("over", 0))
        self.assertLess(s["left"], 0)

    def test_salary_still_to_come_uses_the_usual_month(self):
        self.txns = [t for t in month_rows() if not (t["amount"] > 0 and t["date"].month == 12)]
        s = spend.safe_to_spend(1, TODAY)
        self.assertEqual((s["parts"]["income"], s["parts"]["income_usual"]), (60000, True))

    def test_no_data_this_month_and_no_income(self):
        self.txns = [t for t in month_rows() if t["date"].month < 12]
        self.assertEqual(spend.safe_to_spend(1, TODAY)["reason"], "month")
        self.txns = [txn("2026-12-02", "SWIGGY", -300, "Food & Dining")]
        self.assertEqual(spend.safe_to_spend(1, TODAY)["reason"], "income")

    def test_last_day_of_the_month(self):
        self.assertEqual(spend.safe_to_spend(1, date(2026, 12, 31))["days_left"], 1)


class AlertTests(Base):
    def test_budget_steps(self):
        self.budgets = [{"category": "Food & Dining", "amount": 1000}]
        for spent, step in ((790, None), (800, 80), (999, 80), (1000, 100), (1400, 100)):
            self.txns = month_rows(extra=[txn("2026-12-09", "SWIGGY", -spent, "Food & Dining")])
            alerts = spend.budget_alerts(1, TODAY)
            self.assertEqual([a["step"] for a in alerts], [step] if step else [], spent)
        self.assertIn("₹400 over", alerts[0]["body"])
        self.assertEqual(alerts[0]["key"], "budget:Food & Dining:2026-12:100")

    def test_old_statement_gives_no_budget_alert(self):
        self.budgets = [{"category": "Food & Dining", "amount": 100}]
        self.txns = [t for t in month_rows() if t["date"].month < 12]
        self.assertEqual(spend.budget_alerts(1, TODAY), [])

    def test_price_rise_is_seen_once_it_really_rose(self):
        self.txns = month_rows(extra=[txn("2026-12-10", "NETFLIX.COM", -649, "Entertainment")])
        s = spend.subscription_watch(1, TODAY)["subscriptions"][0]
        self.assertEqual((s["name"], s["price_up"], s["old_amount"], s["extra_per_year"], s["per_year"]), ("Netflix", True, 499.0, 1800, 7788))
        self.assertIn("costs more", spend.subscription_alerts(1, TODAY)[0]["title"])

    def test_phone_recharge_is_not_a_price_rise(self):
        self.txns = [txn("2026-10-10", "AIRTEL RECHARGE", -299), txn("2026-11-09", "AIRTEL RECHARGE", -299), txn("2026-12-09", "AIRTEL RECHARGE", -479)]
        self.assertFalse(spend.subscription_watch(1, TODAY)["subscriptions"][0]["price_up"])

    def test_trial_hint_and_trial_alerts(self):
        self.txns = month_rows(extra=[txn("2026-12-08", "UPI MANDATE SPOTIFY", -2)])
        self.assertEqual(spend.subscription_watch(1, TODAY)["trial_hints"][0]["name"], "Spotify")
        self.trials = [{"id": 4, "name": "Spotify", "ends_on": TODAY + timedelta(days=1), "price": 119, "cycle": "month"}]
        watch = spend.subscription_watch(1, TODAY)
        self.assertEqual((watch["trial_hints"], watch["trials"][0]["days_left"]), ([], 1))
        alert = spend.subscription_alerts(1, TODAY)[0]
        self.assertEqual((alert["title"], alert["key"]), ("Spotify trial ends tomorrow", "trial:4:last"))

    def test_new_payment_sends_the_budget_alert_at_once_and_only_once(self):
        self.budgets = [{"category": "Food & Dining", "amount": 1000}]
        self.txns = [txn(date.today().isoformat(), "SWIGGY", -850, "Food & Dining")]
        sent = []

        def execute(sql, params=(), fetch=False):
            if "FROM push_subscriptions" in sql:
                return [{"id": 1}]
            if "FROM push_log" in sql:
                return [{"n": len(sent)}]
            return self.execute(sql, params, fetch)

        def send(uid, title, body, url, tag="", key=None):
            if key in sent:
                return 0
            sent.append(key)
            return 1
        with mock.patch("backend.db.execute", side_effect=execute), mock.patch.object(push, "configured", return_value=True), \
                mock.patch.object(push, "send_to_user", side_effect=send):
            self.assertEqual(push.after_new_payment(1), 1)
            self.assertEqual(push.after_new_payment(1), 0)
        self.assertTrue(sent[0].endswith(":80"))


class PhoneMessageTests(Base):
    def row(self, amount=-240, desc="Swiggy (ref 345678)", cat="Food & Dining"):
        return {"date": TODAY, "description": desc, "amount": amount, "category": cat, "client": 0}

    def test_what_is_left_for_food(self):
        self.budgets = [{"category": "Food & Dining", "amount": 1400}]
        self.txns = month_rows(extra=[txn("2026-12-14", "Swiggy", -240, "Food & Dining")])
        m = phone.payment_messages(1, [self.row()], TODAY)[0]
        self.assertEqual((m["title"], m["body"], m["level"]), ("₹240 at Swiggy", "₹1,160 left for food this month", "ok"))

    def test_over_budget_received_and_no_budget(self):
        self.budgets = [{"category": "Food & Dining", "amount": 200}]
        self.txns = month_rows(extra=[txn("2026-12-14", "Swiggy", -240, "Food & Dining"), txn("2026-12-03", "UBER", -900, "Transport")])
        over, came, other = phone.payment_messages(1, [self.row(), self.row(5000, "Ravi", "Others"), self.row(-60, "Auto", "Transport")], TODAY)
        self.assertEqual((over["body"], over["level"]), ("₹40 over your food budget", "over"))
        self.assertEqual((came["title"], came["body"]), ("₹5,000 received", "From Ravi"))
        self.assertIn("safe to spend today", other["body"])

    def test_totals_for_the_widget_name_no_payment(self):
        totals = phone.phone_totals(1, TODAY)
        self.assertEqual(totals["spent_month"], 15000)
        self.assertEqual(set(totals), {"ready", "safe_today", "state", "spent_month", "budget_pct", "updated"})


class CheckinTests(Base):
    def test_unsorted_payments_first_and_grouped_by_shop(self):
        self.txns = [txn("2026-12-13", "UPI/RAMESH STORES", -120, "UPI Payment"), txn("2026-12-12", "UPI/RAMESH STORES", -80, "UPI Payment"),
                     txn("2026-12-13", "SWIGGY", -300, "Food & Dining"), txn("2026-12-13", "SALARY", 500), txn("2026-11-30", "OLD", -50)]
        cards = checkin.todays_cards(1, TODAY)
        self.assertEqual([(c["desc"], c["amount"], c["count"], c["sure"]) for c in cards],
                         [("UPI/RAMESH STORES", 200.0, 2, False), ("SWIGGY", 300.0, 1, True)])

    def test_only_since_the_last_checkin(self):
        self.txns = [txn("2026-12-12", "ALPHA SHOP", -10), txn("2026-12-13", "BETA SHOP", -10, "Shopping"), txn("2026-12-14", "GAMMA SHOP", -10)]
        self.assertEqual([c["desc"] for c in checkin.todays_cards(1, TODAY, date(2026, 12, 13))], ["GAMMA SHOP"])


class FreshDataTests(unittest.TestCase):
    def test_tax_year_2026_27(self):
        self.assertEqual(tax.rules_for("2026-27")[0], "2026-27")
        self.assertEqual(tax.SOURCES[tax.rules_for(tax.fy_for(TODAY))[0]], "Budget 2026")

    def test_onam_2027_is_there_and_festivals_are_in_order(self):
        self.assertEqual(insights.festival_tip(0, date(2027, 9, 10))["festival"], "Onam")
        days = [d for d, _ in insights.FESTIVALS]
        self.assertEqual(days, sorted(days))

    def test_category_fix_works_without_a_statement(self):
        updated = []

        class Cur:
            def execute(self, *a): pass
            def fetchall(self): return []

        class Tx:
            def __enter__(self): return Cur()
            def __exit__(self, *a): return False

        def execute(sql, params=(), fetch=False):
            if sql.startswith("SELECT id, description FROM manual_transactions"):
                return [{"id": 9, "description": "Ramesh Stores"}]
            if sql.startswith("UPDATE manual_transactions"):
                updated.append(params)
        with mock.patch("backend.db.execute", side_effect=execute), mock.patch("backend.db.transaction", return_value=Tx()):
            out = features.fix_category(features.CategoryFix(description="Ramesh Stores", category="Shopping"), {"id": 1})
        self.assertEqual((out["updated"], updated), (1, [("Shopping", 9)]))


if __name__ == "__main__":
    unittest.main()

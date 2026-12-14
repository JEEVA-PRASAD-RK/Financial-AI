"""Bills, forecast, goal plans, pulse cards, two-factor codes and the PDF report."""
from backend import no_real_db  # noqa: F401  (must come first)
import json
import unittest
from datetime import date, datetime
from unittest import mock

from backend import extras, insights, twofactor


def statement(txns, uploaded=datetime(2026, 11, 25)):
    return {"id": 1, "uploaded_at": uploaded, "period_label": "test", "transactions_json": json.dumps(txns),
            "cat_totals_json": "{}", "total_income": 0, "total_expense": 0}


def debit(day, desc, amount, cat="Others"):
    return {"date": day, "desc": desc, "amount": -amount, "type": "Debit", "cat": cat}


def credit(day, desc, amount, cat="Salary / Income"):
    return {"date": day, "desc": desc, "amount": amount, "type": "Credit", "cat": cat}


TXNS = [
    credit("01/09/2026", "SALARY ACME", 85000),
    debit("05/09/2026", "UPI/412345678901/NETFLIX COM", 649, "Entertainment"),
    debit("10/09/2026", "RENT SEPT HOUSE OWNER RAMESH", 22000, "Rent & Utilities"),
    credit("01/10/2026", "SALARY ACME", 85000),
    debit("05/10/2026", "UPI/512345678901/NETFLIX COM", 649, "Entertainment"),
    debit("10/10/2026", "RENT OCT HOUSE OWNER RAMESH", 22000, "Rent & Utilities"),
    debit("12/10/2026", "AMAZON ONE OFF", 9999, "Shopping"),
    credit("01/11/2026", "SALARY ACME", 85000),
    debit("05/11/2026", "UPI/612345678901/NETFLIX COM", 649, "Entertainment"),
    debit("06/11/2026", "SWIGGY", 2400, "Food & Dining"),
    debit("13/11/2026", "SWIGGY", 600, "Food & Dining"),
    debit("10/11/2026", "RENT NOV HOUSE OWNER RAMESH", 22000, "Rent & Utilities"),
    debit("15/11/2026", "ZOMATO", 900, "Food & Dining"),
]


class InsightTests(unittest.TestCase):
    def setUp(self):
        self.patches = [mock.patch.object(insights, "_statements", return_value=[statement(TXNS)]),
                        mock.patch.object(insights, "_manual_rows", return_value=[])]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()

    def test_recurring_bills_and_subscriptions(self):
        bills = {b["name"]: b for b in insights.recurring_bills(1, today=date(2026, 11, 27))}
        self.assertIn("Netflix", bills)
        self.assertEqual(bills["Netflix"]["kind"], "subscription")
        self.assertEqual(bills["Netflix"]["amount"], 649)
        self.assertEqual(bills["Netflix"]["next_date"], "2026-12-05")
        rent = [b for b in bills.values() if b["kind"] == "bill"]
        self.assertEqual(len(rent), 1)
        self.assertEqual(rent[0]["amount"], 22000)
        self.assertNotIn("Amazon One", bills)  # a one-off purchase is not a bill

    def test_forecast_projects_the_month(self):
        f = insights.spending_forecast(1)
        self.assertEqual(f["month"], "2026-11")
        self.assertEqual(f["day"], 15)
        spent = 649 + 2400 + 600 + 22000 + 900
        self.assertEqual(f["spent"], spent)
        # Food goes on at the same pace; rent and Netflix are paid once a month.
        self.assertEqual(f["projected"], round(spent + (2400 + 600 + 900) / 15 * 15, 2))
        self.assertEqual(f["last_month"], 649 + 22000 + 9999)

    def test_pulse_has_cards(self):
        with mock.patch.object(insights, "budget_status", return_value=[]), \
             mock.patch.object(insights.db, "execute", return_value=[]):
            p = insights.money_pulse(1, "Asha")
        self.assertTrue(p["has_data"])
        self.assertEqual(p["net"], 85000 - (649 + 2400 + 600 + 22000 + 900))
        self.assertTrue(1 <= len(p["cards"]) <= 3)
        titles = " ".join(c["title"] for c in p["cards"])
        self.assertIn("Food & Dining", titles)  # 600+900 this week vs 2400 the week before
        self.assertIn("festival", p)  # Home shows it as its own card (None when nothing is near)

    def test_goal_plan(self):
        plan = insights.goal_plan(100000, 25000, date(2027, 5, 27), today=date(2026, 11, 27))
        self.assertEqual(plan["remaining"], 75000)
        self.assertEqual(plan["days_left"], 181)
        self.assertEqual(plan["monthly"], round(75000 / (181 / 30.44)))
        self.assertEqual(plan["weekly"], round(75000 / (181 / 7)))
        self.assertTrue(insights.goal_plan(1000, 1000, None)["done"])

    def test_festival_tip_window(self):
        tip = insights.festival_tip(40000, today=date(2026, 10, 20))
        self.assertEqual(tip["festival"], "Dussehra")
        self.assertIsNone(insights.festival_tip(40000, today=date(2026, 6, 1)))


class TwoFactorTests(unittest.TestCase):
    SECRET = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"  # RFC 6238 test key "12345678901234567890"

    def test_rfc_vectors(self):
        self.assertEqual(twofactor.totp(self.SECRET, at=59), "287082")
        self.assertEqual(twofactor.totp(self.SECRET, at=1111111109), "081804")

    def test_drift_window(self):
        code = twofactor.totp(self.SECRET, at=1000)
        self.assertTrue(twofactor.verify_code(self.SECRET, code, at=1000 + 30))
        self.assertFalse(twofactor.verify_code(self.SECRET, code, at=1000 + 95))
        self.assertFalse(twofactor.verify_code(self.SECRET, "12345", at=1000))

    def test_secret_encryption_round_trip(self):
        token = twofactor.encrypt(self.SECRET)
        self.assertNotIn(self.SECRET, token)
        self.assertEqual(twofactor.decrypt(token), self.SECRET)
        self.assertIsNone(twofactor.decrypt("not-a-token"))

    def test_challenge_cannot_be_an_access_token(self):
        from backend import auth
        token = twofactor.make_challenge(7)
        self.assertEqual(twofactor.read_challenge(token), 7)
        with self.assertRaises(Exception):
            auth.get_current_user(credentials=mock.Mock(scheme="Bearer", credentials=token), request=None)

    def test_qr_and_uri(self):
        uri = twofactor.otpauth_uri(self.SECRET, "a@b.c")
        self.assertTrue(uri.startswith("otpauth://totp/Finace%3Aa%40b.c?secret="))
        self.assertIn("<svg", twofactor.qr_svg(uri))


class ReportTests(unittest.TestCase):
    def test_monthly_pdf(self):
        with mock.patch.object(insights, "_statements", return_value=[statement(TXNS)]), \
             mock.patch.object(insights, "_manual_rows", return_value=[]), \
             mock.patch.object(insights, "budget_status", return_value=[{"category": "Food & Dining", "limit": 3000, "spent": 3900, "pct": 130}]), \
             mock.patch.object(extras.db, "execute", return_value=[{"name": "Trip", "target": 50000, "saved": 10000, "target_date": date(2027, 6, 1)}]):
            pdf, name = extras.build_monthly_pdf({"id": 1, "full_name": "Asha Test"}, "2026-11")
        self.assertTrue(pdf.startswith(b"%PDF"))
        self.assertEqual(name, "finace-report-2026-11.pdf")
        self.assertGreater(len(pdf), 2000)

    def test_weekly_email_html_escapes(self):
        facts = {"pulse": {"net": 1, "income": 2, "spent": 1, "cards": [{"icon": "🔔", "title": "<b>x</b>", "body": "y"}]},
                 "bills": [], "goals": [], "top": [("Food", 10)]}
        body = extras.weekly_email_html("<Asha>", facts, "Save <more>")
        self.assertIn("&lt;Asha&gt;", body)
        self.assertNotIn("<b>x</b>", body)


if __name__ == "__main__":
    unittest.main()

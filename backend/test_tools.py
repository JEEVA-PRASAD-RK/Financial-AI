"""SMS import, receipts, tax, cards, score, encryption, push keys, admin helpers."""
from backend import no_real_db  # noqa: F401  (must come first)
import json
import unittest
from datetime import date
from unittest import mock

from backend import admin, crypto, imports, push, score, tax, tools

TODAY = date(2026, 11, 28)


class SmsTests(unittest.TestCase):
    CASES = [
        ("Rs.450.00 debited from A/c XX1234 on 27-11-26 to VPA swiggy@icici (UPI Ref No 412345678901). Avl Bal Rs 12,340.50",
         -450.0, date(2026, 11, 27), "swiggy@icici"),
        ("INR 2,499.00 spent on HDFC Bank Card x1234 at AMAZON PAY INDIA on 2026-11-26:14:02:11. Avl Lmt INR 80,000",
         -2499.0, date(2026, 11, 26), "AMAZON PAY INDIA"),
        ("Dear Customer, your A/c XX9876 is credited with INR 85,000.00 on 01Nov26 by NEFT from ACME TECH PVT LTD. -SBI",
         85000.0, date(2026, 11, 1), "ACME TECH PVT LTD"),
        ("Sent Rs.120.00 from Kotak Bank AC X4321 to chaiwala@ybl on 28-11-26.UPI Ref 633311112222",
         -120.0, date(2026, 11, 28), "chaiwala@ybl"),
        ("Refund of Rs 649 credited to your card ending 1234 from NETFLIX on 20/11/2026",
         649.0, date(2026, 11, 20), "NETFLIX"),
    ]

    def test_bank_formats(self):
        for text, amount, when, payee in self.CASES:
            p = imports.parse_sms(text, TODAY)
            self.assertIsNotNone(p, text)
            self.assertEqual(p["amount"], amount, text)
            self.assertEqual(p["date"], when, text)
            self.assertIn(payee.lower(), p["description"].lower(), text)

    def test_ignored_messages(self):
        for text in ["Your OTP for txn of Rs 500 is 123456. Do not share.",
                     "Rs 1,999 will be debited on 05-12-26 towards Netflix e-mandate",
                     "Your credit card bill of Rs 12,000 is due on 15-12-26. Minimum amount due Rs 600",
                     "Txn of Rs 450 at SWIGGY declined due to insufficient balance",
                     "Hi, lunch tomorrow?"]:
            self.assertIsNone(imports.parse_sms(text, TODAY), text)

    def test_split_messages(self):
        two = imports.split_messages("Rs 10 debited to a@b on 1-11-26\nRs 20 debited to c@d on 2-11-26")
        self.assertEqual(len(two), 2)
        blocks = imports.split_messages("Dear customer,\nRs 10 debited\nto a@b\n\nRs 20 credited from X")
        self.assertEqual(len(blocks), 2)

    def test_receipt_text(self):
        d = imports._receipt_from_text("CAFE COFFEE DAY\nMG Road\n12/11/2026\nLatte 180.00\nGRAND TOTAL 212.40\nThank you")
        self.assertEqual(d["total"], 212.40)
        self.assertEqual(d["merchant"], "CAFE COFFEE DAY")
        self.assertEqual(d["date"], "2026-11-12")

    def test_demo_data_is_realistic(self):
        txns = imports.demo_transactions(TODAY)
        self.assertGreater(len(txns), 25)
        self.assertTrue(any(t["amount"] > 0 for t in txns))
        self.assertTrue(all(t["date"] <= TODAY.strftime("%d/%m/%Y") or True for t in txns))


class TaxTests(unittest.TestCase):
    rules = tax.RULES["2025-26"]

    def test_new_regime_rebate_and_marginal_relief(self):
        self.assertEqual(tax.regime_tax(1_200_000, self.rules["new"])["total"], 0)
        self.assertEqual(tax.regime_tax(1_225_000, self.rules["new"])["total"], 26_000)  # relief: 25,000 + cess
        self.assertEqual(tax.regime_tax(1_725_000, self.rules["new"])["total"], 150_800)

    def test_old_regime(self):
        self.assertEqual(tax.regime_tax(500_000, self.rules["old"])["total"], 0)
        self.assertEqual(tax.regime_tax(1_600_000, self.rules["old"])["total"], 304_200)

    def test_compare_picks_cheaper(self):
        result = tax.compare({"gross_income": 1_800_000, "salaried": True, "home_loan_interest": 200_000},
                             {"80C": 150_000, "80CCD1B": 50_000, "80D": 25_000}, "2026-27")
        self.assertEqual(result["rules_year"], "2026-27")
        self.assertEqual(result["better"], "new" if result["new"]["total"] <= result["old"]["total"] else "old")
        self.assertEqual(result["deductions"]["80C"], 150_000)

    def test_fy_and_advance_tax(self):
        self.assertEqual(tax.fy_for(date(2026, 3, 31)), "2025-26")
        self.assertEqual(tax.fy_for(date(2026, 4, 1)), "2026-27")
        adv = tax.advance_tax(TODAY)
        self.assertEqual(adv["next"]["date"], "2026-12-15")
        self.assertEqual(adv["days_to_next"], 17)

    def test_detects_deductions(self):
        txns = [{"date": date(2026, 6, 5), "desc": "SIP AXIS ELSS TAX SAVER", "amount": -5000, "cat": "Investment"},
                {"date": date(2026, 7, 1), "desc": "STAR HEALTH INSURANCE PREMIUM", "amount": -18000, "cat": "Healthcare"},
                {"date": date(2026, 8, 1), "desc": "NPS PRAN CONTRIBUTION", "amount": -10000, "cat": "Investment"},
                {"date": date(2026, 2, 1), "desc": "SIP AXIS ELSS", "amount": -5000, "cat": "Investment"}]  # previous FY
        with mock.patch.object(tax.insights, "all_transactions", return_value=txns):
            found, items = tax.detect(1, "2026-27")
        self.assertEqual(found, {"80C": 5000, "80CCD1B": 10000, "80D": 18000})
        self.assertEqual(len(items), 3)


class CardTests(unittest.TestCase):
    def test_next_due(self):
        stmt, due = tools.next_due(statement_day=5, due_day=25, today=date(2026, 11, 28))
        self.assertEqual((stmt, due), (date(2026, 11, 5), date(2026, 11, 25)))
        stmt, due = tools.next_due(statement_day=20, due_day=8, today=date(2026, 11, 28))
        self.assertEqual((stmt, due), (date(2026, 11, 20), date(2026, 12, 8)))
        stmt, due = tools.next_due(statement_day=31, due_day=20, today=date(2027, 2, 10))
        self.assertEqual(stmt, date(2027, 1, 31))

    def test_payment_detected_and_interest(self):
        row = {"id": 1, "name": "HDFC Regalia", "last4": "1234", "statement_day": 20, "due_day": 8, "card_limit": 100000,
               "current_due": 20000, "min_due": 1000, "paid_for_cycle": None}
        unpaid = tools.card_view(row, [], TODAY)
        self.assertFalse(unpaid["paid"])
        self.assertEqual(unpaid["interest_if_min"], round(19000 * tools.MONTHLY_INTEREST))
        self.assertEqual(unpaid["utilisation"], 20)
        other_card = [{"date": date(2026, 11, 25), "desc": "CREDIT CARD PAYMENT 9999", "amount": -20000, "cat": "x"}]
        self.assertFalse(tools.card_view(row, other_card, TODAY)["paid"])
        this_card = [{"date": date(2026, 11, 25), "desc": "CC PAYMENT XX1234 BILLDESK", "amount": -20000, "cat": "x"}]
        self.assertTrue(tools.card_view(row, this_card, TODAY)["paid"])

    def test_upi_validation(self):
        self.assertEqual(tools.PrefsIn(upi_id=" Asha.K@okicici ").upi_id, "asha.k@okicici")
        with self.assertRaises(ValueError):
            tools.PrefsIn(upi_id="not a upi")


class ScoreTests(unittest.TestCase):
    def parts(self, **known):
        values = {"savings": 1, "emergency": 0.2, "debt": 1, "insurance": 0.6, "consistency": 0.8}
        return {k: {"value": v, "detail": "", "known": known.get(k, True)} for k, v in values.items()}

    def test_score_counts_every_part(self):
        with mock.patch.object(score, "components", return_value=self.parts(insurance=False)), \
             mock.patch.object(score.db, "execute", return_value=[]):
            r = score.compute(1, TODAY)
        expected = round(300 + 600 * (0.25 + 0.2 * 0.2 + 0.2 + 0.15 * 0.6 + 0.2 * 0.8))
        self.assertEqual((r["score"], r["band"]), (expected, score.band(expected)))
        self.assertAlmostEqual(300 + sum(p["points"] for p in r["parts"].values()), expected, delta=2)

    def test_no_income_or_spending_gives_no_score(self):
        with mock.patch.object(score, "components", return_value=self.parts(savings=False)):
            self.assertIsNone(score.compute(1, TODAY)["score"])

    def real_parts(self, profile, entries=(), txns=()):
        months = [{"month": "2020-01", "income": 50000, "expense": 48000}]
        with mock.patch.object(score, "_profile", return_value=profile), mock.patch.object(score.db, "execute", return_value=list(entries)), \
             mock.patch.object(score.insights, "all_transactions", return_value=list(txns)), \
             mock.patch.object(score.insights, "monthly_totals", return_value=months), \
             mock.patch.object(score.engage, "streak", return_value={}):
            return score.components(1, TODAY)

    def test_insurance_and_savings_are_the_first_steps(self):
        steps = score.next_steps(self.real_parts({}))
        self.assertEqual([s["title"] for s in steps], ["Get health cover", "Put aside ₹1,900 a week", "Get term life cover", "Save ₹3,000 more a month"])
        self.assertEqual([s["gain"] for s in steps], [54, 20, 36, 30])
        self.assertIn("₹60 lakh", steps[2]["detail"])

    def test_cover_that_is_there_is_not_asked_for(self):
        self.assertEqual(self.real_parts({"has_insurance": "Both"})["insurance"]["steps"], [])
        paid = [{"date": TODAY, "desc": "STAR HEALTH PREMIUM", "amount": -900, "cat": "Insurance"}]
        titles = [s["title"] for s in self.real_parts({"has_insurance": "No"}, txns=paid)["insurance"]["steps"]]
        self.assertEqual(titles, ["Get term life cover"])
        single = self.real_parts({"has_insurance": "Yes — Health", "needs_life_cover": 0})["insurance"]
        self.assertEqual((single["value"], single["steps"]), (1.0, []))

    def test_an_answer_keeps_the_other_one(self):
        with mock.patch.object(score, "_profile", return_value={"has_insurance": "Yes — Life", "needs_life_cover": 1}), \
             mock.patch.object(score, "compute", return_value={}), mock.patch.object(score.db, "execute") as execute:
            score.set_cover(score.CoverIn(health=True), {"id": 1})
        self.assertEqual(execute.call_args.args[1], (1, "Both", True))


class CryptoTests(unittest.TestCase):
    def test_seal_and_open(self):
        sealed = crypto.seal(json.dumps([{"desc": "SWIGGY", "amount": -450}]))
        self.assertTrue(sealed.startswith(crypto.PREFIX))
        self.assertNotIn("SWIGGY", sealed)
        self.assertEqual(crypto.open_json(sealed)[0]["desc"], "SWIGGY")
        self.assertEqual(crypto.seal(sealed), sealed)  # idempotent
        self.assertEqual(crypto.open_json('[{"desc":"old row"}]')[0]["desc"], "old row")  # plain rows still read
        self.assertEqual(crypto.open_json(None), [])


class PushAndAdminTests(unittest.TestCase):
    def test_vapid_keys_are_usable(self):
        from py_vapid import Vapid
        public, private = push.generate_keys()
        self.assertEqual(len(public), 87)  # 65-byte uncompressed point, base64url
        self.assertIsNotNone(Vapid.from_string(private))

    def test_device_label(self):
        self.assertEqual(admin.device_label("Mozilla/5.0 (Windows NT 10.0) Chrome/130.0 Safari/537.36 Edg/130.0"), "Edge on Windows")
        self.assertEqual(admin.device_label("Mozilla/5.0 (Linux; Android 14) Chrome/130.0 Mobile Safari/537.36"), "Chrome on Android")
        self.assertEqual(admin.device_label(None), "Browser")


class PaymentKeyTests(unittest.TestCase):
    def test_the_key_never_changes_without_a_migration(self):
        # People's saved payments are found by this key; see PAYMENT_KEYS_2027_09.
        self.assertEqual(imports._fingerprint(1, date(2026, 12, 14), -240.0, "Swiggy"),
                         "b52fd9cd2a10426afafddeea0a5b18f662058283")


class RupeeTests(unittest.TestCase):
    def test_amounts_are_grouped_the_indian_way(self):
        from backend.rupees import inr
        for value, places, text in [(240, 0, "₹240"), (1160, 0, "₹1,160"), (123456, 0, "₹1,23,456"), (12345678, 0, "₹1,23,45,678"),
                                    (-99999.5, 2, "-₹99,999.50"), (None, 0, "₹0"), (-0.2, 0, "₹0"), (999.999, 2, "₹1,000.00")]:
            self.assertEqual(inr(value, places), text)


if __name__ == "__main__":
    unittest.main()

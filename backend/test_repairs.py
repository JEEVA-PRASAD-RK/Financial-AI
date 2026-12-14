"""Slice statements: reading them, correcting old ones, and alerts that stay true."""
from backend import no_real_db  # noqa: F401  (must come first)
import json
import unittest
from datetime import date
from unittest import mock

from backend import bank_parser, features, insights, repairs

STATEMENT = """Account statement 01 Dec '26 - 03 Dec '26
A Sample Customer IFSC NESF0000333 slice small finance bank
01 Dec '26 Interest Cr. for 30-Nov-2026 20261201111111111 ₹0.10 ₹500.10
02 Dec '26 UPI-Credit-111111111111-Asha K-ID 20261202222222222 ₹100 ₹600.10
IB000X001-asha@okbank
02 Dec '26 UPI-Debit-222222222222-Sample Payments-I 20261202333333333 -₹379 ₹221.10
DFB0010001-samplecbp.recharge@okbank
Need help? Write to help@slice.bank.in Generated on 03 Dec '26
03 Dec '26 UPI-Debit-333333333333-Ravi T-IDFB00401 20261203444444444 -₹1,021.10 -₹800.00
"""


class SliceTests(unittest.TestCase):
    def test_payment_is_read_not_the_balance(self):
        self.assertEqual(bank_parser.detect_bank(STATEMENT, ""), "Slice (Small Finance Bank)")
        rows = bank_parser.parse_slice(STATEMENT)
        self.assertEqual([r.credit - r.debit for r in rows], [0.1, 100, -379, -1021.1])
        self.assertEqual([r.balance for r in rows][:3], [500.1, 600.1, 221.1])
        self.assertEqual(rows[1].description, "UPI-Credit-111111111111-Asha K-ID")
        self.assertEqual(rows[2].category, "Mobile & Internet")  # said only on the line below

    def test_generic_reader_takes_whole_rupees_after_the_sign(self):
        self.assertEqual(bank_parser.AMOUNT_TOKEN.findall("5 items paid -₹379 ₹621.00"), ["-₹379", "₹621.00"])

    def saved(self):
        return [
            {"date": "2026-12-02", "desc": "UPI-Credit-1-Asha K-ID 20261202222222222 ₹100", "amount": 600.1, "type": "credit", "cat": "UPI Payment"},
            {"date": "2026-12-02", "desc": "UPI-Debit-2-Navi Finserv-I 20261202333333333 -₹379", "amount": -221.1, "type": "debit", "cat": "Investment"},
            {"date": "2026-12-03", "desc": "UPI-Debit-3-Zomato-I 20261203444444444 -₹", "amount": -21.1, "type": "debit", "cat": "Food & Dining"},
            {"date": "2026-12-03", "desc": "UPI-Debit-4-Ravi T 20261203555555555 -₹50", "amount": -150.0, "type": "debit", "cat": "UPI Payment"},
        ]

    def test_saved_balances_become_payments_again(self):
        rows = repairs.corrected_slice_rows(self.saved())
        self.assertEqual([r["amount"] for r in rows], [100, -379, -21.1, -50])
        self.assertEqual(rows[1]["desc"], "UPI-Debit-2-Navi Finserv-I")
        self.assertIsNone(repairs.corrected_slice_rows(rows))  # nothing left to correct

    def test_rows_that_do_not_prove_the_mistake_are_left_alone(self):
        rows = self.saved()
        rows[1]["amount"], rows[3]["amount"] = -5, -7
        self.assertIsNone(repairs.corrected_slice_rows(rows))
        self.assertIsNone(repairs.corrected_slice_rows([{"desc": "ATM WITHDRAWAL", "amount": -500, "type": "debit"}]))


class GapTests(unittest.TestCase):
    def test_a_quiet_month_inside_a_statement_is_not_a_gap(self):
        txns = [{"date": date(2026, 10, 1)}, {"date": date(2026, 10, 30)}]
        with mock.patch.object(insights.db, "execute", return_value=[]):
            self.assertEqual(insights.data_gaps(1, txns), [(date(2026, 10, 2), date(2026, 10, 29))])
        period = [{"period_start": date(2026, 10, 1), "period_end": date(2026, 10, 31)}]
        with mock.patch.object(insights.db, "execute", return_value=period):
            self.assertEqual(insights.data_gaps(1, txns), [])


class ReminderTests(unittest.TestCase):
    MONTH = f"{date.today().year}-{date.today().month - 1}"

    def alerts(self, entries, saved):
        def execute(sql, params=None, fetch=False):
            if "FROM assets_liabilities" in sql:
                return entries
            if "FROM user_notifications" in sql and sql.startswith("SELECT"):
                return [{"notif_id": s["id"], "payload": json.dumps(s)} for s in saved]
            if sql.startswith("DELETE"):
                self.deleted = params[1:]
            return []
        self.deleted = ()
        with mock.patch.object(features.db, "execute", side_effect=execute), mock.patch.object(features, "_upsert_notifications"), \
             mock.patch.object(features, "_budget_alerts", return_value=[]), mock.patch.object(features, "_bill_alerts", return_value=[]):
            return features.get_notifications({"id": 1})["records"]

    def loan(self, entry_id=7, emi=5000, value=90000):
        return {"id": entry_id, "entry_type": "liability", "category": "Personal Loan", "name": "Sample loan",
                "current_value": value, "raw_meta": json.dumps({"emi_amount": emi})}

    def reminder(self, **changes):
        return {"id": f"7_{self.MONTH}", "itemId": 7, "monthKey": self.MONTH, "amount": 4000, "status": "pending", "isRead": True, **changes}

    def test_deleted_loan_takes_its_reminder_along(self):
        self.assertEqual(self.alerts([], [self.reminder()]), [])
        self.assertEqual(self.deleted, (f"7_{self.MONTH}",))

    def test_changed_loan_shows_the_new_amount_and_stays_read(self):
        record, = self.alerts([self.loan(emi=6000)], [self.reminder()])
        self.assertEqual((record["amount"], record["isRead"]), (6000, True))

    def test_paid_off_loan_is_not_asked_for_but_a_paid_month_stays(self):
        self.assertEqual(self.alerts([self.loan(value=0)], [self.reminder()]), [])
        self.assertEqual(len(self.alerts([self.loan(value=0)], [self.reminder(status="paid")])), 1)

    def test_last_months_reminder_goes_and_this_months_is_made(self):
        old = self.reminder(id="7_2020-1", monthKey="2020-1")
        record, = self.alerts([self.loan()], [old])
        self.assertEqual((record["id"], record["amount"], record["label"]), (f"7_{self.MONTH}", 5000, "EMI"))

    def test_net_worth_history_is_kept(self):
        self.assertEqual(len(self.alerts([], [{"id": "nw_1", "type": "nw_update"}])), 1)


if __name__ == "__main__":
    unittest.main()

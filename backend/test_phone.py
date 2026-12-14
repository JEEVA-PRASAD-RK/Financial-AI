"""Bank SMS details, the phone app sync, the AI statement check and quick add."""
from backend import no_real_db  # noqa: F401  (must come first)
import asyncio
import hashlib
import re
import unittest
from datetime import date, datetime, timedelta
from unittest import mock

from fastapi import BackgroundTasks, HTTPException

from backend import cache, imports, phone, statements

TODAY = date(2026, 12, 7)


class SmsDetailTests(unittest.TestCase):
    def test_bank_account_and_balance(self):
        cases = [
            ("Rs.500.00 debited from A/c XX1234 on 05-11-26 to VPA swiggy@icici (UPI Ref No 412345678901). "
             "If not you, call 18004251400 -Indian Bank", "AD-INDBNK-S", "Indian Bank", "XX1234", None, -500.0),
            ("Dear Customer, Rs.85,000.00 credited to your A/c XX5678 on 01-Dec-26 by NEFT from ACME TECH PVT LTD. "
             "Avl Bal Rs.97,350.00 -SBI", "VM-SBIINB", "SBI", "XX5678", 97350.0, 85000.0),
            ("INR 2,499.00 spent on HDFC Bank Card x4321 at AMAZON PAY on 2026-12-06:14:22:10. Avl Limit: INR 45,000.00",
             "VK-HDFCBK", "HDFC Bank", "XX4321", None, -2499.0),
            ("Your a/c no. XXXXXXXX1234 is credited by Rs.1,000.00 on 03-12-2026 by a/c linked to VPA friend@okaxis "
             "(UPI Ref no 634500001111).", "BZ-UNIONB", "Union Bank", "XX1234", None, 1000.0),
        ]
        for text, sender, bank, account, balance, amount in cases:
            p = imports.parse_sms(text, TODAY, sender=sender)
            self.assertEqual((p["bank"], p["account"], p["balance"], p["amount"]), (bank, account, balance, amount), text)
        self.assertEqual(imports.parse_sms(cases[2][0], TODAY)["date"], date(2026, 12, 6))

    def test_balance_is_never_the_payment(self):
        p = imports.parse_sms("Avl Bal Rs 12,000.00 after Rs 450.00 debited from A/c XX9876 to VPA chai@ybl on 06-12-26", TODAY)
        self.assertEqual(p["amount"], -450.0)
        self.assertEqual(p["balance"], 12000.0)

    def test_bank_from_sign_off_beats_a_vpa_and_names(self):
        self.assertEqual(imports.bank_of("Rs 50 sent to swiggy@icici. -Indian Bank"), "Indian Bank")
        self.assertIsNone(imports.bank_of("Rs 300 paid to Bob for lunch"))
        self.assertEqual(imports.bank_of("Rs 300 debited", "JD-ICICIB"), "ICICI Bank")

    def test_chat_export_and_glued_messages_split(self):
        text = ("[5:56 pm, 05/11/2026] Ravi: Rs.500.00 debited from A/c XX1234 on 05-11-26 to VPA a@b -Indian Bank, "
                "Rs.200.00 credited to A/c XX1234 on 05-11-26 -Indian Bank")
        parts = imports.split_messages(text)
        self.assertEqual(len(parts), 2)
        self.assertEqual([imports.parse_sms(p, TODAY)["amount"] for p in parts], [-500.0, 200.0])


class FakeDB:
    """Just enough of MySQL for the phone sync queries."""

    def __init__(self):
        self.rows = []
        self.devices = {hashlib.sha256(b"fpk_test").hexdigest(): {"id": 3, "user_id": 7, "last_seen_at": None}}

    def execute(self, sql, params=(), fetch=False):
        sql = " ".join(sql.split())
        if sql.startswith("SELECT id, user_id, last_seen_at FROM phone_devices"):
            row = self.devices.get(params[0])
            return [dict(row)] if row else []
        if sql.startswith("UPDATE phone_devices") or sql.startswith("INSERT INTO import_log"):
            return None
        if sql.startswith("SELECT id, source FROM manual_transactions WHERE user_id=%s AND fingerprint=%s") or \
                sql.startswith("SELECT id FROM manual_transactions WHERE user_id=%s AND fingerprint=%s"):
            return [r for r in self.rows if r["user_id"] == params[0] and r["fingerprint"] == params[1]]
        if sql.startswith("SELECT id, source, ref FROM manual_transactions WHERE user_id=%s AND amount=%s AND txn_at"):
            uid, amount, lo, hi, account, _ = params
            return [r for r in self.rows if r["user_id"] == uid and r["amount"] == amount and r["txn_at"]
                    and lo <= r["txn_at"] <= hi and r["source"] in ("phone_sms", "phone_alert")
                    and (r["account_mask"] is None or account is None or r["account_mask"] == account)][:1]
        if sql.startswith("INSERT INTO manual_transactions"):
            keys = ["user_id", "txn_date", "description", "amount", "category", "source", "fingerprint",
                    "bank", "account_mask", "balance", "ref", "txn_at"]
            self.rows.append({"id": len(self.rows) + 1, **dict(zip(keys, params))})
            return len(self.rows)
        if sql.startswith("UPDATE manual_transactions SET description"):
            desc, cat, bank, account, balance, rid, uid = params
            for r in self.rows:
                if r["id"] == rid and r["user_id"] == uid:
                    r.update(description=desc, category=cat, bank=bank, account_mask=account, balance=balance, source="phone_sms")
            return None
        raise AssertionError("unexpected SQL: " + sql)


def txn(**kw):
    base = {"amount": 650, "txn_type": "DEBIT", "merchant": "ZOMATO", "txn_date": "2026-12-06T13:05:00+05:30",
            "source": "ANDROID_SMS", "sender": "VK-HDFCBK", "reference": "634512345678", "account_mask": "XX1234"}
    base.update(kw)
    return base


class PhoneSyncTests(unittest.TestCase):
    def setUp(self):
        cache.reset_memory()
        self.db = FakeDB()
        self.patches = [mock.patch.object(phone.db, "execute", side_effect=self.db.execute),
                        mock.patch.object(imports.db, "execute", side_effect=self.db.execute)]
        for p in self.patches:
            p.start()
        self.device = phone.current_phone("Bearer fpk_test")

    def tearDown(self):
        for p in reversed(self.patches):  # both patch the same function: undo the last one first
            p.stop()

    def sync(self, *items):
        with mock.patch.object(phone, "datetime", wraps=datetime) as fake_dt:
            fake_dt.now.return_value = datetime(2026, 12, 7, 12, 0)
            return phone.phone_sync(phone.SyncIn(transactions=list(items)), BackgroundTasks(), device=self.device)

    def test_unknown_or_wrong_keys_are_refused(self):
        for header in (None, "Bearer nope", "Bearer fpk_other", "fpk_" + "x" * 200):
            with self.assertRaises(HTTPException) as caught:
                phone.current_phone(header)
            self.assertEqual(caught.exception.status_code, 401)

    def test_sms_row_has_bank_account_and_category(self):
        result = self.sync(txn())
        self.assertEqual(result["added"], 1)
        row = self.db.rows[0]
        self.assertEqual((row["bank"], row["account_mask"], row["amount"], row["source"]), ("HDFC Bank", "XX1234", -650.0, "phone_sms"))
        self.assertEqual(row["txn_date"], date(2026, 12, 6))
        self.assertEqual(row["category"], "Food & Dining")

    def test_same_payment_from_sms_and_payment_app_is_kept_once(self):
        self.sync(txn(source="ANDROID_NOTIFICATION", sender="com.google.android.apps.nbu.paisa.user", account_mask=None,
                      txn_date="2026-12-06T13:06:00+05:30"))
        result = self.sync(txn())
        self.assertEqual((result["added"], result["duplicates"]), (0, 1))
        self.assertEqual(len(self.db.rows), 1)
        self.assertEqual((self.db.rows[0]["source"], self.db.rows[0]["bank"]), ("phone_sms", "HDFC Bank"))

    def test_without_reference_matches_within_minutes_only(self):
        self.sync(txn(reference=None))
        self.assertEqual(self.sync(txn(reference=None, source="ANDROID_NOTIFICATION", txn_date="2026-12-06T13:07:00+05:30"))["added"], 0)
        self.assertEqual(self.sync(txn(reference=None, txn_date="2026-12-06T19:00:00+05:30"))["added"], 1)
        self.assertEqual(self.sync(txn(reference=None, account_mask="XX9999"))["added"], 1)  # another account

    def test_retry_failed_and_far_off_dates(self):
        self.assertEqual(self.sync(txn(), txn())["added"], 1)
        result = self.sync(txn(reference="1111111111", status="FAILED"), txn(reference="2222222222", txn_date="2020-01-01T10:00:00Z"))
        self.assertEqual((result["added"], result["skipped"]), (0, 2))

    def test_batches_are_capped(self):
        with self.assertRaises(Exception):
            phone.SyncIn(transactions=[txn()] * (phone.MAX_BATCH + 1))


class AiCheckTests(unittest.TestCase):
    STATEMENT = ("01/11/2026 SALARY ACME TECH 85,000.00 97,350.00\n"
                 "03/11/2026 UPI-SWIGGY-412345678901 650.00 96,700.00\n"
                 "04/11/2026 ATM CASH WDL MG ROAD 2,000.00 94,700.00\n")

    def test_only_rows_quoted_from_the_statement_survive(self):
        raw = [
            {"date": "2026-11-04", "description": "ATM CASH WDL MG ROAD", "debit": 2000, "credit": 0,
             "evidence": "04/11/2026 ATM CASH WDL MG ROAD 2,000.00 94,700.00"},
            {"date": "2026-11-05", "description": "Invented", "debit": 999, "credit": 0, "evidence": "05/11/2026 Invented 999.00"},
            {"date": "2026-11-04", "description": "ATM", "debit": 2500, "credit": 0,
             "evidence": "04/11/2026 ATM CASH WDL MG ROAD 2,000.00 94,700.00"},  # amount not in the quote
            {"date": "2026-11-09", "description": "ATM", "debit": 2000, "credit": 0,
             "evidence": "04/11/2026 ATM CASH WDL MG ROAD 2,000.00 94,700.00"},  # date not in the quote
            {"date": "2026-11-04", "description": "Closing balance", "debit": 0, "credit": 94700,
             "evidence": "04/11/2026 ATM CASH WDL MG ROAD 2,000.00 94,700.00"},
        ]
        rows = statements.verified_rows(raw, self.STATEMENT, 1)
        self.assertEqual([(r["date"], r["amount"]) for r in rows], [("2026-11-04", -2000.0)])

    def test_ai_adds_only_what_the_parser_missed(self):
        parser_rows = [{"date": "2026-11-01", "desc": "SALARY ACME TECH", "amount": 85000.0, "raw_amount": 85000.0, "type": "Credit"},
                       {"date": "2026-11-03", "desc": "UPI-SWIGGY-412345678901", "amount": -650.0, "raw_amount": 650.0, "type": "Debit"}]
        reply = ('{"missing": [{"date": "2026-11-04", "description": "ATM CASH WDL MG ROAD", "debit": 2000, "credit": 0, '
                 '"evidence": "04/11/2026 ATM CASH WDL MG ROAD 2,000.00 94,700.00"}, '
                 '{"date": "2026-11-03", "description": "UPI-SWIGGY-412345678901", "debit": 650, "credit": 0, '
                 '"evidence": "03/11/2026 UPI-SWIGGY-412345678901 650.00 96,700.00"}]}')
        sent = {}

        async def fake_chat(messages, **kw):
            sent["text"] = messages[1]["content"]
            kw["usage"].update(model="m", prompt_tokens=10, completion_tokens=5)
            return reply

        with mock.patch.object(statements.llm, "chat", side_effect=fake_chat):
            usage = {}
            added = asyncio.run(statements.ai_missing_rows([self.STATEMENT], parser_rows, usage))
        self.assertEqual([(r["desc"], r["amount"]) for r in added], [("ATM CASH WDL MG ROAD", -2000.0)])
        self.assertEqual(usage["prompt_tokens"], 10)
        self.assertIn("SALARY ACME TECH", sent["text"])  # the AI sees what the parser already found

    def test_long_statements_are_split(self):
        pages = ["\n".join(f"0{d % 9 + 1}/11/2026 SHOP {d} 100.00" for d in range(3000))]
        chunks = statements.chunks_of(pages)
        self.assertGreater(len(chunks), 1)
        self.assertTrue(all(len(text) <= statements.CHUNK_CHARS + 100 for _, text in chunks))


class QuickAddTests(unittest.TestCase):
    def test_sentences(self):
        cases = {
            "spent 600 on movies today": ("2026-12-07", "Movies", 600.0, "debit", "Entertainment"),
            "paid ₹200 for chai yesterday": ("2026-12-06", "Chai", 200.0, "debit", None),
            "got 85k salary": ("2026-12-07", "Salary", 85000.0, "credit", "Salary / Income"),
            "uber 340 last friday": ("2026-12-04", "Uber", 340.0, "debit", "Transport"),
            "received 1,500 from Ravi on 3 dec": ("2026-12-03", "Ravi", 1500.0, "credit", "Income / Receipts"),
            "Bought groceries for 1250 2 days ago": ("2026-12-05", "Groceries", 1250.0, "debit", None),
        }
        for text, (day, what, amount, kind, category) in cases.items():
            e = statements.quick_entry(text, TODAY)
            self.assertEqual((e["date"], e["description"], e["amount"], e["kind"]), (day, what, amount, kind), text)
            if category:
                self.assertEqual(e["category"], category, text)

    def test_no_amount(self):
        self.assertIsNone(statements.quick_entry("bought groceries", TODAY))


if __name__ == "__main__":
    unittest.main()

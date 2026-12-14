"""Tests for the problems found in the December 2026 audit, so they stay fixed."""
from backend import no_real_db  # noqa: F401  (must come first)
import asyncio
import io
import json
import os
import unittest
from contextlib import contextmanager
from datetime import date, datetime
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("FIN_AI_PWNED_CHECK", "false")

from cryptography.fernet import Fernet
from fastapi import HTTPException
from httpx import ASGITransport, AsyncClient

from backend import bank_parser, checks, crypto, extras, features, imports, insights, main, networth, push, statements

ME = {"id": 7, "email": "a@b.co"}
TODAY = date(2026, 12, 14)


class Cursor:
    """Answers SELECTs from a list and remembers every statement."""

    def __init__(self, *rows, rowcount=1):
        self.rows, self.rowcount, self.seen, self.lastrowid = list(rows), rowcount, [], 99

    def execute(self, sql, params=()):
        self.seen.append((" ".join(sql.split()), tuple(params)))

    def fetchone(self):
        return self.rows.pop(0) if self.rows else None

    def fetchall(self):
        rows, self.rows = self.rows, []
        return rows

    def sql(self, start):
        return [(s, p) for s, p in self.seen if s.startswith(start)]


def using(cursor):
    @contextmanager
    def transaction():
        yield cursor
    return mock.patch("backend.db.transaction", transaction)


def txn(day, amount, desc="SWIGGY", cat="Food & Dining", **more):
    return {"date": day, "amount": amount, "desc": desc, "cat": cat, "source": "statement", **more}


class TotalsTests(unittest.TestCase):
    def test_a_month_holds_only_its_own_spending(self):
        rows = [txn(date(2026, 11, 3), -900), txn(date(2026, 12, 3), -100), txn(date(2026, 12, 4), 50)]
        self.assertEqual(insights.current_month(rows, TODAY), "2026-12")
        self.assertEqual(insights.category_totals(rows, "2026-12"), {"Food & Dining": 100})
        with mock.patch("backend.db.execute", return_value=[{"category": "Food & Dining", "amount": 1000}]), \
                mock.patch.object(insights, "current_month", return_value="2026-12"):
            self.assertEqual(insights.budget_status(7, rows)[0]["spent"], 100)

    def test_last_month_is_shown_until_this_month_has_data(self):
        self.assertEqual(insights.current_month([txn(date(2026, 11, 3), -1)], TODAY), "2026-11")

    def statements(self, *lists):
        rows = [{"id": i, "uploaded_at": datetime(2026, 12, 10), "transactions_json": json.dumps(items)}
                for i, items in enumerate(lists)]
        with mock.patch.object(insights, "_statements", return_value=rows), \
                mock.patch.object(insights, "_manual_rows", return_value=[]):
            return [t["amount"] for t in insights._merge_transactions(7)]

    def test_two_equal_payments_in_one_statement_both_count(self):
        tea = {"date": "2026-12-01", "desc": "TEA", "amount": -20, "cat": "Food & Dining"}
        self.assertEqual(self.statements([tea, tea]), [-20, -20])

    def test_overlapping_statements_count_once(self):
        tea = {"date": "2026-12-01", "desc": "TEA", "amount": -20, "cat": "Food & Dining"}
        self.assertEqual(self.statements([tea, tea], [tea]), [-20, -20])

    def left_over(self, source, name, ref=""):
        manual = [{"id": 1, "txn_date": date(2026, 12, 1), "description": name, "amount": -500, "category": "Others",
                   "source": source, "ref": ref}]
        return insights._not_on_statement(manual, [txn(date(2026, 12, 1), -500, "UPI/634512345678/SWIGGY")])

    def test_a_payment_already_on_the_statement_is_not_counted_twice(self):
        self.assertEqual(self.left_over("sms", "Swiggy"), [])
        self.assertEqual(self.left_over("sms", "Bank debit", "634512345678"), [])

    def test_a_different_payment_of_the_same_amount_is_kept(self):
        self.assertEqual(len(self.left_over("manual", "Gift for mum")), 1)


class MessageTests(unittest.TestCase):
    def read(self, text):
        found = imports.parse_sms(text, TODAY)
        return found and (found["amount"], found["description"].split(" (ref")[0])

    def test_bank_messages(self):
        for text, want in {
            "ICICI Bank Acct XX123 debited for Rs 120.00 on 12-Dec-26; UBER INDIA credited. UPI:634512345679.": (-120, "UBER INDIA"),
            "Dear UPI user A/C X1234 debited by 45.0 on date 12Dec26 trf to RAJU TEA STALL Refno 634512345680": (-45, "RAJU TEA STALL"),
            "Alert: Avl Bal in A/c XX1234 is Rs 10,000.00 after Rs 300 debited towards ZOMATO": (-300, "ZOMATO"),
            "Ravi Kumar paid you ₹200.00": (200, "Ravi Kumar"),
            "Rs 2,000.00 withdrawn from ATM at MG ROAD from A/c XX1234": (-2000, "ATM withdrawal"),
        }.items():
            self.assertEqual(self.read(text), want, text)

    def test_messages_that_are_not_payments(self):
        for text in ("Personal loan of Rs 3,00,000 can be credited to your account in 10 sec. Click now",
                     "Rs 250 refund for order 123 will be credited in 5-7 days",
                     "INR 15000 paid towards your Credit Card XX9876. Thank you",
                     "Get Rs 500 cashback on your next recharge! Use code SAVE500"):
            self.assertIsNone(self.read(text), text)

    def test_quick_entry(self):
        found = statements.quick_entry("250 auto yesterday", TODAY)
        self.assertEqual((found["amount"], found["kind"], found["date"]), (250, "debit", "2026-12-13"))


class LockedPdfTests(unittest.TestCase):
    def setUp(self):
        from pypdf import PdfReader, PdfWriter
        writer = PdfWriter()
        writer.add_blank_page(100, 100)
        writer.encrypt("test1234", algorithm="AES-256")
        out = io.BytesIO()
        writer.write(out)
        self.data, self.reader = out.getvalue(), PdfReader

    def test_it_says_what_is_wrong(self):
        for password, state in (("", "required"), ("nope", "wrong")):
            with self.assertRaises(bank_parser.PdfLocked) as caught:
                bank_parser.unlock_pdf(self.data, password)
            error = bank_parser.pdf_locked_error(caught.exception)
            self.assertEqual((error.status_code, error.headers[bank_parser.PASSWORD_HEADER]), (422, state))

    def test_a_statement_whose_columns_run_together_is_read(self):
        found = bank_parser.parse_text_lines("Date Description Debit Credit Balance\n02/02/2026UPI/SWIGGY/1 450.00 49,550.00\n"
                                             "05/02/2026NETFLIX.COM 649.00 48,901.00")
        self.assertEqual([(t.date, t.debit) for t in found], [("2026-02-02", 450.0), ("2026-02-05", 649.0)])

    def test_the_right_password_opens_it(self):
        opened = bank_parser.unlock_pdf(self.data, "test1234")
        self.assertFalse(self.reader(io.BytesIO(opened)).is_encrypted)


class GoogleTests(unittest.TestCase):
    def sign_in(self, row):
        cursor = Cursor(*([row] if row else []))
        claims = {"sub": "g-1", "email": "a@b.co", "name": "Real Owner"}

        async def verified(_credential):
            return claims

        async def call():
            async with AsyncClient(transport=ASGITransport(app=main.app), base_url="http://test") as client:
                return await client.post("/auth/google", json={"credential": "x" * 40}, headers={"X-Requested-With": "finace"})

        with using(cursor), mock.patch.object(main.sessions, "verify_google_credential", verified), \
                mock.patch.object(main.engage, "on_account_verified"), mock.patch.object(main.twofactor, "is_enabled", return_value=False), \
                mock.patch.object(main, "_session_user", return_value={"user_id": 5}), mock.patch.object(main.admin, "record_event"), \
                mock.patch.object(main.security, "after_sign_in"), mock.patch.object(main, "_start_session", return_value="t"), \
                mock.patch.object(main, "hash_password", return_value="unusable"), \
                mock.patch.object(main, "_enforce_auth_rate_limit", create=True):
            return asyncio.run(call()), cursor

    def test_a_stranger_who_typed_the_email_first_keeps_nothing(self):
        answer, cursor = self.sign_in({"id": 5, "google_sub": None, "is_verified": 0})
        self.assertEqual(answer.status_code, 200, answer.text)
        sql, params = cursor.sql("UPDATE users")[0]
        self.assertIn("password_hash=%s", sql)
        self.assertIn("unusable", params)
        self.assertIn("Real Owner", params)
        self.assertTrue(cursor.sql("UPDATE otp_tokens"))

    def test_a_proven_account_keeps_its_password(self):
        answer, cursor = self.sign_in({"id": 5, "google_sub": None, "is_verified": 1})
        self.assertEqual(answer.status_code, 200, answer.text)
        self.assertNotIn("password_hash", cursor.sql("UPDATE users")[0][0])


class SecretsTests(unittest.TestCase):
    def test_notifications_go_only_to_real_push_services(self):
        for url in ("https://fcm.googleapis.com/fcm/send/x", "https://web.push.apple.com/x"):
            self.assertTrue(push.allowed_endpoint(url), url)
        for url in ("http://fcm.googleapis.com/x", "https://127.0.0.1/x", "https://fcm.googleapis.com.evil.io/x",
                    "https://fcm.googleapis.com@evil.io/x", "https://fcm.googleapis.com:8443/x", "https://evilpush.apple.com/x"):
            self.assertFalse(push.allowed_endpoint(url), url)

    def test_the_mail_secret_is_never_read_from_the_address(self):
        with mock.patch.dict(os.environ, {"FIN_AI_INBOUND_SECRET": "s3cret"}):
            ask = lambda **headers: imports._inbound_secret_ok(SimpleNamespace(headers=headers, query_params={"secret": "s3cret"}))
            self.assertFalse(ask())
            self.assertTrue(ask(**{"x-finace-inbound-secret": "s3cret"}))
            self.assertTrue(ask(authorization="Basic ZmluYWNlOnMzY3JldA=="))
            self.assertFalse(ask(authorization="Basic ZmluYWNlOndyb25n"))

    def test_a_new_data_key_reseals_old_rows(self):
        self.addCleanup(crypto._fernet.cache_clear)
        crypto._fernet.cache_clear()
        old, new = Fernet.generate_key().decode(), Fernet.generate_key().decode()
        with mock.patch.dict(os.environ, {"FIN_AI_DATA_KEY": old, "FIN_AI_DATA_KEY_OLD": ""}):
            stored = {1: crypto.seal(json.dumps([{"amount": -5}]))}

        def execute(sql, params=(), fetch=False):
            if sql.startswith("UPDATE"):
                stored[params[1]] = params[0]
            elif "FROM user_statements" in sql and params[0] < 1:
                return [{"id": 1, "value": stored[1]}]
            return []

        with mock.patch.object(crypto.db, "execute", execute):
            with mock.patch.dict(os.environ, {"FIN_AI_DATA_KEY": new, "FIN_AI_DATA_KEY_OLD": old}):
                self.assertEqual(crypto.rekey(), 1)
                self.assertEqual(crypto.rekey(), 0)
            with mock.patch.dict(os.environ, {"FIN_AI_DATA_KEY": new, "FIN_AI_DATA_KEY_OLD": ""}):
                crypto._fernet.cache_clear()
                self.assertEqual(crypto.open_json(stored[1], []), [{"amount": -5}])


class NetWorthTests(unittest.TestCase):
    def test_interest_comes_out_of_a_payment_first(self):
        loan = {"interest_rate": 12, "rate_period": "annual"}
        self.assertEqual(networth._interest_due(loan, 100000, TODAY), 1000)
        self.assertEqual(networth._interest_due({**loan, "last_payment_on": "2026-12-14"}, 100000, TODAY), 0)
        self.assertEqual(networth._interest_due({}, 100000, TODAY), 0)


class AccountTests(unittest.TestCase):
    def test_deleting_an_account_clears_every_loose_table(self):
        cursor = Cursor()
        with using(cursor):
            features.erase_user(7, "a@b.co")
        cleared = " ".join(s for s, _ in cursor.seen)
        for table in ("assets_liabilities", "user_statements", "ai_usage", "password_reset_tokens", "otp_tokens", "user_events", "users"):
            self.assertIn(f"DELETE FROM {table} ", cleared)
        events, params = cursor.sql("DELETE FROM user_events")[0]
        self.assertIn("NOT IN", events)  # the security log keeps its retention period
        self.assertIn("login", params)

    def test_the_export_leaves_out_secrets(self):
        row = {"id": 1, "password_hash": "HASH", "totp_secret": "TOTP", "token_hash": "TOKEN", "p256dh": "PKEY", "auth": "AUTHKEY",
               "transactions_json": "[]", "raw_meta": "{}", "payload": "{}", "title": "", "content": ""}
        with mock.patch("backend.db.execute", side_effect=lambda *a, **k: [dict(row)]), \
                mock.patch("backend.security.log_event"), mock.patch("backend.security.require_recent_auth"):
            answer = features.export_account(SimpleNamespace(cookies={}, headers={}), ME)
        text = answer.body.decode()
        for secret in ("HASH", "TOTP", "TOKEN", "PKEY", "AUTHKEY"):
            self.assertNotIn(secret, text)
        for part in ("goals", "credit_cards", "splits", "tax", "chat", "security_log", "household"):
            self.assertIn(f'"{part}"', text)


class HouseholdTests(unittest.TestCase):
    def remove(self, owner, who, rowcount=1):
        cursor = Cursor(rowcount=rowcount)
        with using(cursor), mock.patch.object(extras, "_membership", return_value={"id": 3, "owner_id": owner}), \
                mock.patch.object(extras, "household_view", return_value={}):
            extras.remove_member(who, ME)
        return cursor

    def test_only_the_owner_removes_people(self):
        for owner, who, rowcount, status in ((8, 9, 1, 403), (7, 7, 1, 400), (7, 9, 0, 404)):
            with self.assertRaises(HTTPException) as caught:
                self.remove(owner, who, rowcount)
            self.assertEqual(caught.exception.status_code, status)

    def test_the_invite_code_changes(self):
        self.assertTrue(self.remove(7, 9).sql("UPDATE households SET invite_code"))


class FormTests(unittest.TestCase):
    def test_wrong_values_get_a_sentence(self):
        for call in (lambda: checks.number("nan", "Amount", most=10), lambda: checks.number("11", "Amount", most=10),
                     lambda: checks.number(-1, "Amount", most=10), lambda: checks.day("2026-13-01", "Due date"),
                     lambda: checks.day("0001-01-01", "Due date")):
            with self.assertRaises(HTTPException) as caught:
                call()
            self.assertEqual(caught.exception.status_code, 400)
        self.assertEqual(checks.friendly({"type": "missing", "loc": ("body", "otp")}), "Otp is missing.")


if __name__ == "__main__":
    unittest.main()

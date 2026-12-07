import asyncio
import sys
import types
import unittest
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

import mysql.connector
from fastapi import HTTPException
from httpx import ASGITransport, AsyncClient

rag_stub = types.ModuleType("backend.rag")
rag_stub.add_document = lambda *_a, **_k: None
rag_stub.build_index = lambda: None
rag_stub.search = lambda *_a, **_k: (None, 0)
rag_stub.search_many = lambda *_a, **_k: []
sys.modules.setdefault("backend.rag", rag_stub)
from backend import auth, cache, features, ibja, insights, llm, main, migrations, sessions  # noqa: E402

USER_ROW = {"id": 7, "email": "a@b.co", "full_name": "Test User"}


class StaticCursor:
    def __init__(self, row):
        self.row = row

    def execute(self, *_a):
        pass

    def fetchone(self):
        return dict(self.row)

    def close(self):
        pass


class StaticConnection:
    def __init__(self, row=USER_ROW):
        self.row = row

    def cursor(self, dictionary=False):
        return StaticCursor(self.row)

    def close(self):
        pass


def client_call(method, path, **kwargs):
    async def go():
        async with AsyncClient(transport=ASGITransport(app=main.app), base_url="http://test") as client:
            return await client.request(method, path, **kwargs)
    return asyncio.run(go())


class FakeRefreshStore:
    """In-memory refresh_tokens table behind db.transaction()."""

    def __init__(self):
        self.rows = {}

    @contextmanager
    def transaction(self):
        yield FakeRefreshCursor(self)


class FakeRefreshCursor:
    def __init__(self, store):
        self.store, self.result = store, None

    def execute(self, sql, params=()):
        sql = " ".join(sql.split()).lower()
        self.result = None
        if sql.startswith("insert into refresh_tokens"):
            token_hash, user_id, family, expires, _ua = params
            self.store.rows[token_hash] = {"token_hash": token_hash, "user_id": user_id, "family_id": family,
                                           "expires_at": expires, "revoked_at": None}
        elif sql.startswith("select token_hash"):
            row = self.store.rows.get(params[0])
            self.result = dict(row) if row else None
        elif sql.startswith("select id, full_name"):
            self.result = {"id": params[0], "full_name": "Test User", "email": "a@b.co", "dob": None, "created_at": None}
        elif sql.startswith("update refresh_tokens set revoked_at=%s where token_hash"):
            self.store.rows[params[1]]["revoked_at"] = params[0]
        elif sql.startswith("update refresh_tokens set revoked_at=%s where family_id"):
            for row in self.store.rows.values():
                if row["family_id"] == params[1] and row["revoked_at"] is None:
                    row["revoked_at"] = params[0]

    def fetchone(self):
        return self.result


class SessionTests(unittest.TestCase):
    def test_refresh_rotates_and_reuse_revokes_the_family(self):
        store = FakeRefreshStore()
        with patch.object(sessions.db, "transaction", store.transaction):
            with store.transaction() as cur:
                first = sessions._insert_refresh(cur, 7, "fam1", "ua")
            user, second = sessions.rotate(first, "ua")
            self.assertEqual(user["id"], 7)
            self.assertNotEqual(first, second)
            # Reusing the first (already rotated) token is treated as theft.
            with self.assertRaises(HTTPException):
                sessions.rotate(first, "ua")
            with self.assertRaises(HTTPException):
                sessions.rotate(second, "ua")  # whole family revoked

    def test_login_sets_httponly_session_cookies(self):
        user = {"id": 7, "full_name": "Test User", "email": "a@b.co", "dob": None, "created_at": None,
                "password_hash": main.hash_password("password123"), "is_verified": 1}
        with (
            patch.object(main, "db_exec", side_effect=[[user], []]),
            patch.object(main, "_enforce_auth_rate_limit"),
            patch.object(sessions, "_insert_refresh", return_value="refresh-token"),
            patch.object(sessions.db, "transaction", FakeRefreshStore().transaction),
        ):
            res = client_call("POST", "/login", data={"email": "a@b.co", "password": "password123"})
        self.assertEqual(res.status_code, 200)
        cookies = "\n".join(res.headers.get_list("set-cookie"))
        self.assertIn("finace_access=", cookies)
        self.assertIn("finace_refresh=refresh-token", cookies)
        self.assertIn("HttpOnly", cookies)
        self.assertIn("Path=/auth", cookies)

    def test_cookie_auth_requires_csrf_header_on_writes(self):
        token = main.make_token(7, "a@b.co")
        with (
            patch.object(db_module(), "_open", side_effect=lambda: StaticConnection()),
            patch.object(main, "db_exec", return_value=None),
        ):
            blocked = client_call("POST", "/onboarding", data={"user_id": 7}, cookies={"finace_access": token})
            allowed = client_call("POST", "/onboarding", data={"user_id": 7}, cookies={"finace_access": token},
                                  headers={"X-Requested-With": "finace"})
        self.assertEqual(blocked.status_code, 403)
        self.assertEqual(allowed.status_code, 200)

    def test_google_credential_must_match_client_id(self):
        good = {"aud": "cid", "iss": "accounts.google.com", "email_verified": "true", "email": "a@b.co",
                "sub": "123", "exp": str(int(datetime.now().timestamp()) + 600)}

        def fake_client(claims):
            response = MagicMock(status_code=200)
            response.json.return_value = claims
            client = MagicMock()
            client.__aenter__ = AsyncMock(return_value=client)
            client.__aexit__ = AsyncMock(return_value=False)
            client.get = AsyncMock(return_value=response)
            return client

        with patch.dict("os.environ", {"FIN_AI_GOOGLE_CLIENT_ID": "cid"}):
            with patch.object(sessions.httpx, "AsyncClient", return_value=fake_client(good)):
                self.assertEqual(asyncio.run(sessions.verify_google_credential("x" * 20))["sub"], "123")
            with patch.object(sessions.httpx, "AsyncClient", return_value=fake_client({**good, "aud": "other"})):
                with self.assertRaises(HTTPException):
                    asyncio.run(sessions.verify_google_credential("x" * 20))
        with patch.dict("os.environ", {"FIN_AI_GOOGLE_CLIENT_ID": ""}):
            with self.assertRaises(HTTPException) as disabled:
                asyncio.run(sessions.verify_google_credential("x" * 20))
        self.assertEqual(disabled.exception.status_code, 404)


def db_module():
    from backend import db
    return db


class InsightTests(unittest.TestCase):
    def test_transaction_dates_in_common_formats(self):
        self.assertEqual(insights.parse_txn_date("2026-04-05", 2020), date(2026, 4, 5))
        self.assertEqual(insights.parse_txn_date("05/04/26", 2020), date(2026, 4, 5))
        self.assertEqual(insights.parse_txn_date("05 Apr", 2025), date(2025, 4, 5))
        self.assertEqual(insights.parse_txn_date("5-Apr-2024", 2020), date(2024, 4, 5))
        self.assertIsNone(insights.parse_txn_date("not a date", 2020))

    def test_monthly_totals_dedupe_overlapping_statements(self):
        txns = '[{"date":"2026-04-01","desc":"Salary","amount":50000,"type":"Credit"},' \
               '{"date":"2026-04-03","desc":"Rent","amount":-15000,"type":"Debit"},' \
               '{"date":"2026-05-03","desc":"Rent","amount":-15000,"type":"Debit"}]'
        rows = [{"uploaded_at": datetime(2026, 5, 10), "transactions_json": txns},
                {"uploaded_at": datetime(2026, 4, 30), "transactions_json": txns}]
        with patch.object(insights, "_statements", return_value=rows):
            result = insights.monthly_totals(7)
        self.assertEqual(result, [
            {"month": "2026-04", "income": 50000.0, "expense": 15000.0, "count": 2},
            {"month": "2026-05", "income": 0.0, "expense": 15000.0, "count": 1},
        ])

    def test_category_rules_match_similar_merchants(self):
        self.assertEqual(features.merchant_key("UPI/DR/123456/SWIGGY BANGALORE/YESB"), "swiggy bangalore")
        with patch.object(features.db, "execute", return_value=[{"pattern": "swiggy bangalore", "category": "Food & Dining"}]):
            txns = features.apply_rules(7, [{"desc": "UPI/DR/999/SWIGGY BANGALORE/HDFC", "cat": "UPI Payment"},
                                            {"desc": "Rent", "cat": "Others"}])
        self.assertEqual([t["cat"] for t in txns], ["Food & Dining", "Others"])

    def test_goal_colours_are_sanitised(self):
        self.assertEqual(features.Goal(name="Trip", color="red;background:url(x)").color, "var(--teal)")
        self.assertEqual(features.Goal(name="Trip", color="#22aa88").color, "#22aa88")


class AiTests(unittest.TestCase):
    def test_model_routing(self):
        with patch.object(llm, "MODEL_FAST", "fast"), patch.object(llm, "MODEL_DEEP", "deep"):
            self.assertEqual(llm.choose_model("What is a SIP?"), "fast")
            self.assertEqual(llm.choose_model("Plan my retirement corpus"), "deep")
            self.assertEqual(llm.choose_model("hi", has_file=True), "deep")

    def test_monthly_allowance_blocks_heavy_users(self):
        with patch.object(main, "MONTHLY_AI_TOKENS", 1000), patch.object(main, "_month_tokens", return_value=1000):
            with self.assertRaises(HTTPException) as raised:
                main._check_allowance({"id": 7})
        self.assertEqual(raised.exception.status_code, 429)
        with patch.object(main, "_month_tokens", side_effect=AssertionError("guests are not metered")):
            main._check_allowance(None)

    def test_chat_stream_announces_conversation_and_saves_the_turn(self):
        saved = []

        async def fake_stream(_messages, **kwargs):
            kwargs["usage"].update(model="m", prompt_tokens=10, completion_tokens=5)
            yield "Hi"

        with (
            patch.object(db_module(), "_open", side_effect=lambda: StaticConnection()),
            patch.object(main.llm, "stream_chat", fake_stream),
            patch.object(main, "_check_allowance"),
            patch.object(main, "_profile_rows", return_value=[]),
            patch.object(main.insights, "financial_context", return_value=""),
            patch.object(main.features, "create_conversation", return_value=42),
            patch.object(main.features, "add_message", side_effect=lambda *a: saved.append(a)),
            patch.object(main, "_record_usage", side_effect=lambda uid, usage: saved.append(("usage", uid, usage))),
        ):
            res = client_call("POST", "/chat/stream", data={"message": "Hello", "user_id": 7},
                              headers={"Authorization": f"Bearer {main.make_token(7, 'a@b.co')}"})
        self.assertIn('data: {"conversation_id": 42}', res.text)
        self.assertIn((42, "user", "Hello", ""), saved)
        self.assertIn((42, "assistant", "Hi"), saved)
        self.assertIn(("usage", 7, {"model": "m", "prompt_tokens": 10, "completion_tokens": 5}), saved)


class PlatformTests(unittest.TestCase):
    def test_ibja_page_parsing(self):
        html = ('<span id="lblGold999_AM">122982</span><span id="lblGold999_PM">122641</span>'
                '<span id="lblGold916_PM">112339</span><span id="lblSilver999_PM">147347</span>')
        self.assertEqual(ibja.parse(html), {"24KT": 12264, "22KT": 11234, "Silver": 147})

    def test_migrations_tolerate_already_applied_changes(self):
        cursor = MagicMock()
        cursor.execute.side_effect = mysql.connector.Error(errno=1060, msg="Duplicate column")
        migrations._execute(cursor, "ALTER TABLE users ADD COLUMN x INT")
        cursor.execute.side_effect = mysql.connector.Error(errno=1146, msg="Missing table")
        with self.assertRaises(mysql.connector.Error):
            migrations._execute(cursor, "ALTER TABLE nope ADD COLUMN x INT")

    def test_counters_fall_back_to_memory_without_redis(self):
        cache.reset_memory()
        with patch.dict("os.environ", {"FIN_AI_REDIS_URL": ""}):
            self.assertEqual([cache.incr_window("k", 60) for _ in range(3)], [1, 2, 3])
            cache.set_json("j", {"a": 1}, 60)
            self.assertEqual(cache.get_json("j"), {"a": 1})

    def test_account_delete_requires_typed_confirmation(self):
        with self.assertRaises(HTTPException) as raised:
            features.delete_account(features.DeleteAccount(password="x", confirm="nope"),
                                    MagicMock(), MagicMock(), current_user={"id": 7})
        self.assertEqual(raised.exception.status_code, 400)


if __name__ == "__main__":
    unittest.main()

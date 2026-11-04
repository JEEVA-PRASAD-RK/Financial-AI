import asyncio
import subprocess
import sys
import types
import unittest
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from pathlib import Path
from threading import Lock
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import AsyncMock, patch

from fastapi import HTTPException
from fastapi.security import HTTPAuthorizationCredentials
from jose import jwt
from httpx import ASGITransport, AsyncClient
from starlette.requests import Request

rag_stub = types.ModuleType("backend.rag")
rag_stub.add_document = lambda *_args, **_kwargs: None
rag_stub.build_index = lambda: None
rag_stub.search = lambda *_args, **_kwargs: (None, 0)
sys.modules.setdefault("backend.rag", rag_stub)
from backend import auth, main, networth


def utcnow():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def test_request():
    return Request({
        "type": "http",
        "method": "POST",
        "path": "/test",
        "headers": [],
        "client": ("127.0.0.1", 1234),
        "server": ("testserver", 80),
        "scheme": "http",
        "http_version": "1.1",
        "query_string": b"",
    })


class FakeCursor:
    def __init__(self, *, user=None, otp=None):
        self.user = user
        self.otp = otp
        self.rowcount = 0
        self.result = None

    def execute(self, sql, params=()):
        sql = " ".join(sql.split()).lower()
        self.result = None
        self.rowcount = 0
        if "from otp_tokens" in sql and sql.startswith("select"):
            (email,) = params
            if self.otp and self.otp["email"] == email and not self.otp["used"]:
                self.result = self.otp
        elif "from users" in sql and sql.startswith("select"):
            email = params[0]
            if self.user and self.user["email"] == email:
                self.result = self.user
        elif sql.startswith("update otp_tokens"):
            otp_id = params[0]
            if self.otp and self.otp["id"] == otp_id and not self.otp["used"]:
                self.otp["used"] = True
                self.rowcount = 1
        elif sql.startswith("update users set is_verified"):
            self.user["is_verified"] = 1

    def fetchone(self):
        return self.result


class FakeTransactionConnection:
    def __init__(self):
        self.users = []
        self.otps = []
        self.reset_tokens = {}
        self.committed = False
        self.rolled_back = False

    def cursor(self, dictionary=False):
        return FakeTransactionCursor(self)

    def start_transaction(self):
        self.original = (
            deepcopy(self.users),
            deepcopy(self.otps),
            deepcopy(self.reset_tokens),
        )

    def commit(self):
        self.committed = True

    def rollback(self):
        self.rolled_back = True
        self.users, self.otps, self.reset_tokens = self.original

    def close(self):
        pass


class FakeTransactionCursor:
    def __init__(self, connection):
        self.connection = connection
        self.result = None
        self.rowcount = 0
        self.lastrowid = None

    def execute(self, sql, params=()):
        sql = " ".join(sql.split()).lower()
        self.result = None
        if sql.startswith("select") and "from users" in sql:
            user = next((u for u in self.connection.users if u["email"] == params[0]), None)
            if user and "is_verified=0" in sql and user["is_verified"]:
                user = None
            if user and "is_verified=1" in sql and not user["is_verified"]:
                user = None
            self.result = user
        elif sql.startswith("insert into users"):
            full_name, email, dob, _password_hash = params
            user = {
                "id": len(self.connection.users) + 1,
                "full_name": full_name,
                "email": email,
                "dob": dob,
                "created_at": utcnow(),
                "is_verified": 0,
            }
            self.connection.users.append(user)
            self.lastrowid = user["id"]
        elif sql.startswith("update otp_tokens"):
            for otp in self.connection.otps:
                if otp["email"] == params[0] and not otp["used"]:
                    otp["used"] = True
        elif sql.startswith("insert into otp_tokens"):
            email, code, expires_at = params
            self.connection.otps.append({
                "id": len(self.connection.otps) + 1,
                "email": email,
                "otp": code,
                "expires_at": expires_at,
                "used": False,
            })
        elif sql.startswith("insert into password_reset_tokens"):
            token_hash, user_id, expires_at = params
            self.connection.reset_tokens[token_hash] = {
                "user_id": user_id,
                "expires_at": expires_at,
                "used_at": None,
            }
        elif sql.startswith("update password_reset_tokens"):
            used_at, token_hash, user_id, now = params
            token = self.connection.reset_tokens.get(token_hash)
            if (
                token
                and token["user_id"] == user_id
                and token["used_at"] is None
                and token["expires_at"] > now
            ):
                token["used_at"] = used_at
                self.rowcount = 1
            else:
                self.rowcount = 0
        elif sql.startswith("update users set password_hash"):
            password_hash, user_id, email = params
            user = next(
                (
                    item for item in self.connection.users
                    if item["id"] == user_id
                    and item["email"] == email
                    and item.get("is_verified")
                ),
                None,
            )
            if user:
                user["password_hash"] = password_hash
                self.rowcount = 1
            else:
                self.rowcount = 0

    def fetchone(self):
        return self.result

    def close(self):
        pass


class AuthFlowTests(unittest.TestCase):
    def test_otp_is_six_digit_string(self):
        for _ in range(20):
            self.assertRegex(main.gen_otp(), r"^\d{6}$")

    def test_registration_commits_only_after_mail_delivery(self):
        conn = FakeTransactionConnection()
        mailer = type("Mailer", (), {"send_message": AsyncMock()})()
        with (
            patch.object(main, "mailer", mailer),
            patch.object(main.mysql.connector, "connect", return_value=conn),
            patch.object(main, "get_database_config", return_value={}),
            patch.object(main, "_enforce_auth_rate_limit"),
        ):
            result = asyncio.run(main.register(
                test_request(), "A User", "test.user@gmail.com", "1990-01-01", "password123"
            ))
        self.assertEqual(result["email"], "test.user@gmail.com")
        self.assertTrue(conn.committed)
        self.assertEqual(len(conn.users), 1)
        self.assertRegex(conn.otps[0]["otp"], r"^\d{6}$")
        self.assertEqual(mailer.send_message.await_count, 1)

    def test_registration_delivery_failure_rolls_back_account_and_otp(self):
        conn = FakeTransactionConnection()
        mailer = type("Mailer", (), {})()
        mailer.send_message = AsyncMock(side_effect=OSError("SMTP unavailable"))
        with (
            patch.object(main, "mailer", mailer),
            patch.object(main.mysql.connector, "connect", return_value=conn),
            patch.object(main, "get_database_config", return_value={}),
            patch.object(main, "_enforce_auth_rate_limit"),
        ):
            with self.assertRaises(HTTPException) as raised:
                asyncio.run(main.register(
                    test_request(), "A User", "test.user@gmail.com", "1990-01-01", "password123"
                ))
        self.assertEqual(raised.exception.status_code, 503)
        self.assertTrue(conn.rolled_back)
        self.assertEqual(conn.users, [])
        self.assertEqual(conn.otps, [])

    def test_resend_commits_new_otp_and_invalidates_previous_code(self):
        conn = FakeTransactionConnection()
        conn.users.append({
            "id": 1, "full_name": "Test User", "email": "test.user@gmail.com",
            "is_verified": 0,
        })
        conn.otps.append({
            "id": 1, "email": "test.user@gmail.com", "otp": "111111",
            "expires_at": utcnow() + timedelta(minutes=5), "used": False,
        })
        mailer = type("Mailer", (), {})()
        mailer.send_message = AsyncMock()
        with (
            patch.object(main, "mailer", mailer),
            patch.object(main.mysql.connector, "connect", return_value=conn),
            patch.object(main, "get_database_config", return_value={}),
            patch.object(main, "_enforce_auth_rate_limit"),
        ):
            result = asyncio.run(main.resend_otp(test_request(), "test.user@gmail.com"))
        self.assertIn("eligible account", result["message"])
        self.assertTrue(conn.committed)
        self.assertTrue(conn.otps[0]["used"])
        self.assertFalse(conn.otps[1]["used"])

    def test_resend_delivery_failure_preserves_previous_otp(self):
        conn = FakeTransactionConnection()
        conn.users.append({
            "id": 1, "full_name": "Test User", "email": "test.user@gmail.com",
            "is_verified": 0,
        })
        conn.otps.append({
            "id": 1, "email": "test.user@gmail.com", "otp": "111111",
            "expires_at": utcnow() + timedelta(minutes=5), "used": False,
        })
        mailer = type("Mailer", (), {})()
        mailer.send_message = AsyncMock(side_effect=OSError("SMTP unavailable"))
        with (
            patch.object(main, "mailer", mailer),
            patch.object(main.mysql.connector, "connect", return_value=conn),
            patch.object(main, "get_database_config", return_value={}),
            patch.object(main, "_enforce_auth_rate_limit"),
        ):
            with self.assertRaises(HTTPException) as raised:
                asyncio.run(main.resend_otp(test_request(), "test.user@gmail.com"))
        self.assertEqual(raised.exception.status_code, 503)
        self.assertTrue(conn.rolled_back)
        self.assertFalse(conn.otps[0]["used"])
        self.assertEqual(len(conn.otps), 1)

    def setUp(self):
        self.user = {
            "id": 7,
            "email": "test.user@gmail.com",
            "full_name": "Test User",
            "dob": datetime(1990, 1, 1).date(),
            "created_at": utcnow(),
            "is_verified": 0,
        }

    def test_correct_registration_otp_verifies_user_and_is_consumed(self):
        otp = {"id": 3, "email": self.user["email"], "otp": "012345",
               "expires_at": utcnow() + timedelta(minutes=10), "used": False}
        user = dict(self.user)
        cursor = FakeCursor(user=user, otp=otp)
        result = main._consume_otp(cursor, user["email"], "012345", purpose="registration")
        self.assertEqual(result["id"], 7)
        self.assertTrue(otp["used"])
        self.assertEqual(user["is_verified"], 1)

    def test_incorrect_registration_otp_is_rejected(self):
        cursor = FakeCursor(
            user=dict(self.user),
            otp={"id": 3, "email": self.user["email"], "otp": "012345",
                 "expires_at": utcnow() + timedelta(minutes=10), "used": False},
        )
        with self.assertRaises(HTTPException) as raised:
            main._consume_otp(cursor, self.user["email"], "987654", purpose="registration")
        self.assertEqual(raised.exception.status_code, 400)

    def test_expired_registration_otp_is_rejected(self):
        cursor = FakeCursor(
            user=dict(self.user),
            otp={"id": 3, "email": self.user["email"], "otp": "012345",
                 "expires_at": utcnow() - timedelta(seconds=1), "used": False},
        )
        with self.assertRaises(HTTPException) as raised:
            main._consume_otp(cursor, self.user["email"], "012345", purpose="registration")
        self.assertIn("expired", raised.exception.detail.lower())

    def test_registration_otp_cannot_be_reused(self):
        otp = {"id": 3, "email": self.user["email"], "otp": "012345",
               "expires_at": utcnow() + timedelta(minutes=10), "used": False}
        cursor = FakeCursor(user=dict(self.user), otp=otp)
        main._consume_otp(cursor, self.user["email"], "012345", purpose="registration")
        with self.assertRaises(HTTPException):
            main._consume_otp(cursor, self.user["email"], "012345", purpose="registration")

    def test_login_accepts_compatible_password_hash(self):
        user = dict(self.user, is_verified=1, password_hash=main.hash_password("password123"))
        with patch.object(main, "db_exec", side_effect=[[user], []]), patch.object(
            main, "get_jwt_secret_key", return_value="test-secret"
        ):
            result = main.login(user["email"], "password123")
        self.assertEqual(result["user"]["id"], 7)
        self.assertTrue(result["token"])

    def test_login_rejects_wrong_password_and_unverified_account(self):
        user = dict(self.user, password_hash=main.hash_password("password123"))
        with patch.object(main, "db_exec", return_value=[user]):
            with self.assertRaises(HTTPException) as bad_password:
                main.login(user["email"], "wrong-password")
            with self.assertRaises(HTTPException) as unverified:
                main.login(user["email"], "password123")
        self.assertEqual(bad_password.exception.status_code, 401)
        self.assertEqual(unverified.exception.status_code, 403)

    def test_password_reset_token_is_not_an_application_session(self):
        with (
            patch.object(main, "get_jwt_secret_key", return_value="test-secret"),
            patch.object(auth, "get_jwt_secret_key", return_value="test-secret"),
            patch.object(auth.mysql.connector, "connect", side_effect=AssertionError("DB must not be queried")),
        ):
            token = main.make_token(7, self.user["email"], purpose="password_reset")
            credentials = HTTPAuthorizationCredentials(scheme="Bearer", credentials=token)
            with self.assertRaises(HTTPException) as raised:
                auth.get_current_user(credentials)
        self.assertEqual(raised.exception.status_code, 401)

    def test_password_reset_requires_matching_reset_token(self):
        with patch.object(main, "get_jwt_secret_key", return_value="test-secret"):
            session_token = main.make_token(7, self.user["email"])
            with self.assertRaises(HTTPException) as raised:
                main.reset_password(self.user["email"], "newpassword123", session_token)
        self.assertEqual(raised.exception.status_code, 401)

        with (
            patch.object(main, "get_jwt_secret_key", return_value="test-secret"),
            patch.object(main, "db_exec", side_effect=[[{"id": 7}], None]) as db_exec,
            patch.object(main, "hash_password", return_value="new-hash"),
        ):
            reset_token = main.make_token(7, self.user["email"], purpose="password_reset")
            result = main.reset_password(self.user["email"], "newpassword123", reset_token)
        self.assertEqual(result["message"], "Password updated successfully.")
        self.assertEqual(db_exec.call_args_list[1].args[1], ("new-hash", 7, self.user["email"]))

    def test_protected_data_route_rejects_another_users_id(self):
        with self.assertRaises(HTTPException) as raised:
            networth.get_all(user_id=8, current_user={"id": 7})
        self.assertEqual(raised.exception.status_code, 403)

    def test_authenticated_budget_route_allows_owner_and_rejects_other_user(self):
        class Cursor:
            def execute(self, _sql, _params):
                pass

            def fetchone(self):
                return {"id": 7, "email": self_email, "full_name": "Test User"}

            def close(self):
                pass

        class Connection:
            def cursor(self, dictionary=False):
                return Cursor()

            def close(self):
                pass

        self_email = self.user["email"]
        token = jwt.encode(
            {"sub": "7", "exp": utcnow() + timedelta(minutes=5)},
            "test-secret",
            algorithm="HS256",
        )

        async def request(path):
            async with AsyncClient(
                transport=ASGITransport(app=main.app),
                base_url="http://test",
            ) as client:
                return await client.get(path, headers={"Authorization": f"Bearer {token}"})

        with (
            patch.object(auth, "get_jwt_secret_key", return_value="test-secret"),
            patch.object(auth, "get_database_config", return_value={}),
            patch.object(auth.mysql.connector, "connect", return_value=Connection()),
            patch.object(main, "db_exec", return_value=[]),
        ):
            own_response = asyncio.run(request("/budget/7"))
            other_response = asyncio.run(request("/budget/8"))
        self.assertEqual(own_response.status_code, 200)
        self.assertEqual(other_response.status_code, 403)

    def test_bearer_token_resolves_verified_database_user(self):
        class Cursor:
            def execute(self, _sql, _params):
                pass

            def fetchone(self):
                return {"id": 7, "email": self_email, "full_name": "Test User"}

            def close(self):
                pass

        class Connection:
            def cursor(self, dictionary=False):
                return Cursor()

            def close(self):
                pass

        self_email = self.user["email"]
        token = jwt.encode({"sub": "7", "exp": utcnow() + timedelta(minutes=5)},
                           "test-secret", algorithm="HS256")
        with (
            patch.object(auth, "get_jwt_secret_key", return_value="test-secret"),
            patch.object(auth, "get_database_config", return_value={}),
            patch.object(auth.mysql.connector, "connect", return_value=Connection()),
        ):
            resolved = auth.get_current_user(HTTPAuthorizationCredentials(scheme="Bearer", credentials=token))
        self.assertEqual(resolved["id"], 7)

    def test_http_endpoints_require_authentication(self):
        async def request():
            async with AsyncClient(
                transport=ASGITransport(app=main.app),
                base_url="http://test",
            ) as client:
                return await client.get("/budget/7")

        with (
            patch.object(auth, "get_jwt_secret_key", return_value="test-secret"),
            patch.object(auth, "get_database_config", return_value={}),
            patch.object(auth.mysql.connector, "connect", side_effect=AssertionError("DB must not be queried")),
        ):
            response = asyncio.run(request())
        self.assertEqual(response.status_code, 401)


if __name__ == "__main__":
    unittest.main()

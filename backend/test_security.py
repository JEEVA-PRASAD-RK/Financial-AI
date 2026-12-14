"""Security features: codes, passwords, re-authentication, headers, caps, alerts."""
from backend import no_real_db  # noqa: F401  (must come first)
import asyncio
import os
import time
import unittest
from unittest import mock

os.environ.setdefault("FIN_AI_PWNED_CHECK", "false")

import httpx
from fastapi import HTTPException, Response
from httpx import ASGITransport, AsyncClient
from starlette.requests import Request

from backend import admin, db, features, main, security, sessions, tools, twofactor

SECRET = "unit-test-secret-that-is-long-enough-1234"


def request(cookies: dict | None = None, ua: str = "Mozilla/5.0 (Windows NT 10.0) Chrome/120", ip: str = "203.0.113.9"):
    cookie = "; ".join(f"{k}={v}" for k, v in (cookies or {}).items())
    headers = [(b"user-agent", ua.encode())]
    if cookie:
        headers.append((b"cookie", cookie.encode()))
    return Request({"type": "http", "method": "POST", "path": "/", "headers": headers,
                    "client": (ip, 5000), "query_string": b""})


def cookie_from(response: Response, name: str) -> str:
    for key, value in response.raw_headers:
        if key == b"set-cookie" and value.decode().startswith(name + "="):
            return value.decode().split(";", 1)[0].split("=", 1)[1]
    raise AssertionError(f"{name} cookie not set")


class SecretPatch(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.object(security, "get_jwt_secret_key", return_value=SECRET)
        patcher.start()
        self.addCleanup(patcher.stop)


class CodeAndPasswordTests(SecretPatch):
    def test_codes_are_stored_as_keyed_hashes(self):
        digest = security.otp_digest("A@B.co", "123456")
        self.assertEqual(digest, security.otp_digest("a@b.co ", "123456"))
        self.assertNotEqual(digest, security.otp_digest("c@d.co", "123456"))
        self.assertNotIn("123456", digest)
        self.assertEqual(len(digest), 64)

    def test_wrong_codes_are_counted_and_the_code_dies_after_five(self):
        email = "u@x.co"
        otp = {"id": 1, "otp": security.otp_digest(email, "111111"), "expires_at": main.utcnow() + main.timedelta(minutes=5),
               "attempts": 0, "used": False}
        user = {"id": 3, "email": email, "full_name": "U", "dob": None, "created_at": None, "is_verified": 1}

        class Cursor:
            def execute(self, sql, params=()):
                sql = " ".join(sql.split()).lower()
                if sql.startswith("select") and "from users" in sql:
                    self.row = user
                elif sql.startswith("select") and "from otp_tokens" in sql:
                    self.row = None if otp["used"] else otp
                elif sql.startswith("update otp_tokens set attempts"):
                    otp["attempts"], used, _ = params
                    otp["used"] = bool(used)

            def fetchone(self):
                return self.row

        for attempt in range(1, 6):
            with self.assertRaises(security.CodeRejected) as caught:
                main._consume_otp(Cursor(), email, "999999", purpose="password_reset")
            self.assertTrue(caught.exception.commit_transaction)  # the counter is saved, not rolled back
        self.assertIn("Too many", caught.exception.detail)
        self.assertTrue(otp["used"])
        with self.assertRaises(HTTPException):  # even the right code no longer works
            main._consume_otp(Cursor(), email, "111111", purpose="password_reset")

    def test_transaction_commits_when_an_error_asks_for_it(self):
        conn = mock.MagicMock()
        with mock.patch.object(db, "acquire", return_value=conn), mock.patch.object(db, "release"):
            with self.assertRaises(security.CodeRejected):
                with db.transaction():
                    raise security.CodeRejected(400, detail="Invalid OTP.")
            conn.commit.assert_called_once()
            conn.rollback.assert_not_called()
            with self.assertRaises(ValueError):
                with db.transaction():
                    raise ValueError("boom")
            conn.rollback.assert_called_once()

    def test_weak_passwords_are_refused(self):
        for weak in ("password123", "P@ssw0rd", "12345678", "aaaaaaaa", "abcdefgh"):
            self.assertIsNotNone(security.password_problem(weak), weak)
        self.assertIsNotNone(security.password_problem("ravikumar99!", email="ravikumar@gmail.com"))
        self.assertIsNone(security.password_problem("Teal-Harbor-2931", email="ravi@gmail.com", name="Ravi Kumar"))

    def test_breached_password_check_sends_only_a_hash_prefix(self):
        import hashlib
        pw = "Monsoon-Lake-77"
        digest = hashlib.sha1(pw.encode()).hexdigest().upper()
        seen = {}

        def fake_get(url, **kwargs):
            seen["url"] = url
            return httpx.Response(200, text=f"0000000000000000000000000000000000A:1\n{digest[5:]}:4021\n",
                                  request=httpx.Request("GET", url))

        with mock.patch.dict(os.environ, {"FIN_AI_PWNED_CHECK": "true"}), mock.patch.object(security.httpx, "get", fake_get):
            problem = security.password_problem(pw)
        self.assertTrue(seen["url"].endswith("/" + digest[:5]))
        self.assertNotIn(pw, seen["url"])
        self.assertIn("4,021", problem)

    def test_breach_check_failing_does_not_block_sign_up(self):
        def broken(url, **kwargs):
            raise httpx.ConnectError("offline")
        with mock.patch.dict(os.environ, {"FIN_AI_PWNED_CHECK": "true"}), mock.patch.object(security.httpx, "get", broken):
            self.assertIsNone(security.password_problem("Teal-Harbor-2931"))


class ReauthTests(SecretPatch):
    def test_recent_confirmation_cookie_round_trip(self):
        response = Response()
        security.grant_reauth(response, 7)
        token = cookie_from(response, security.REAUTH_COOKIE)
        self.assertTrue(security.has_recent_auth(request({security.REAUTH_COOKIE: token}), 7))
        self.assertFalse(security.has_recent_auth(request({security.REAUTH_COOKIE: token}), 8))  # someone else's
        self.assertFalse(security.has_recent_auth(request(), 7))

    def test_sensitive_action_without_confirmation_asks_for_it(self):
        with self.assertRaises(HTTPException) as caught:
            security.require_recent_auth(request(), 7)
        self.assertEqual(caught.exception.status_code, 403)
        self.assertEqual(caught.exception.headers[security.REAUTH_HEADER], "1")
        with mock.patch.object(security, "_password_matches", return_value=False), self.assertRaises(HTTPException) as wrong:
            security.require_recent_auth(request(), 7, "nope")
        self.assertIn("not correct", wrong.exception.detail)
        with mock.patch.object(security, "_password_matches", return_value=True):
            security.require_recent_auth(request(), 7, "right")  # no exception

    def test_data_export_needs_confirmation(self):
        with self.assertRaises(HTTPException) as caught:
            features.export_account(request(), current_user={"id": 7})
        self.assertEqual(caught.exception.headers.get("X-Reauth-Required"), "1")

    def test_changing_the_upi_id_needs_confirmation(self):
        with mock.patch.object(tools, "get_prefs", return_value={"upi_id": "me@okhdfc"}), \
             mock.patch.object(tools.db, "execute") as execute, self.assertRaises(HTTPException) as caught:
            tools.save_prefs(tools.PrefsIn(upi_id="thief@okaxis"), request(), current_user={"id": 7})
        self.assertEqual(caught.exception.status_code, 403)
        execute.assert_not_called()


class TwoFactorReplayTests(unittest.TestCase):
    def test_a_code_works_only_once(self):
        secret = twofactor.new_secret()
        now = time.time()
        code = twofactor.totp(secret, now)
        step = twofactor.matching_step(secret, code, now)
        self.assertEqual(step, int(now // 30))
        state = {"last": None}

        class Cursor:
            def execute(self, sql, params=()):
                if sql.startswith("UPDATE"):
                    state["last"] = params[0]

            def fetchone(self):
                return {"totp_last_step": state["last"]}

        class Tx:
            def __enter__(self):
                return Cursor()

            def __exit__(self, *exc):
                return False

        with mock.patch.object(twofactor.db, "transaction", return_value=Tx()):
            self.assertTrue(twofactor._use_step(7, step))
            self.assertFalse(twofactor._use_step(7, step))      # replay
            self.assertFalse(twofactor._use_step(7, step - 1))  # older code


class HeaderAndConfigTests(unittest.TestCase):
    def test_api_responses_carry_security_headers(self):
        async def call():
            async with AsyncClient(transport=ASGITransport(app=main.app), base_url="http://test") as client:
                return await client.get("/")
        response = asyncio.run(call())
        self.assertEqual(response.headers["x-frame-options"], "DENY")
        self.assertEqual(response.headers["x-content-type-options"], "nosniff")
        self.assertEqual(response.headers["cache-control"], "no-store")
        self.assertIn("frame-ancestors 'none'", response.headers["content-security-policy"])

    def test_production_refuses_unsafe_settings(self):
        env = {"FIN_AI_ENV": "production", "FIN_AI_COOKIE_SECURE": "false", "FIN_AI_DATA_KEY": "",
               "FIN_AI_CORS_ORIGINS": "http://finace.example", "FIN_AI_JWT_SECRET_KEY": "short"}
        with mock.patch.dict(os.environ, env):
            with self.assertRaises(RuntimeError) as caught:
                security.check_config()
            self.assertFalse(security.api_docs_enabled())
        message = str(caught.exception)
        for needed in ("FIN_AI_COOKIE_SECURE", "FIN_AI_DATA_KEY", "FIN_AI_JWT_SECRET_KEY", "https://"):
            self.assertIn(needed, message)

    def test_production_with_safe_settings_starts(self):
        env = {"FIN_AI_ENV": "production", "FIN_AI_COOKIE_SECURE": "true", "FIN_AI_DATA_KEY": "x" * 44,
               "FIN_AI_CORS_ORIGINS": "https://finace.example", "FIN_AI_JWT_SECRET_KEY": SECRET}
        with mock.patch.dict(os.environ, env):
            security.check_config()


class AbuseLimitTests(SecretPatch):
    def test_guests_need_the_bot_check_only_when_it_is_configured(self):
        self.assertTrue(security.guest_is_human(request()))
        env = {"FIN_AI_TURNSTILE_SITE_KEY": "site", "FIN_AI_TURNSTILE_SECRET": "secret"}
        with mock.patch.dict(os.environ, env):
            self.assertFalse(security.guest_is_human(request()))
            response = Response()
            with mock.patch.object(security, "verify_turnstile", mock.AsyncMock(return_value=True)):
                asyncio.run(security.prove_human(security.HumanIn(token="t" * 20), request(), response))
            token = cookie_from(response, security.HUMAN_COOKIE)
            self.assertTrue(security.guest_is_human(request({security.HUMAN_COOKIE: token})))
            with mock.patch.object(security, "verify_turnstile", mock.AsyncMock(return_value=False)), \
                 self.assertRaises(HTTPException):
                asyncio.run(security.require_human("bad", request()))

    def test_daily_ai_cap(self):
        security._budget.update(checked=0.0, used=0)
        with mock.patch.dict(os.environ, {"FIN_AI_DAILY_AI_TOKENS": "1000"}), \
             mock.patch.object(security.db, "execute", return_value=[{"used": 1500}]), \
             mock.patch.object(security, "alert_admins") as alert:
            with self.assertRaises(HTTPException) as caught:
                security.check_ai_budget()
        self.assertEqual(caught.exception.status_code, 503)
        alert.assert_called_once()
        security._budget.update(checked=0.0, used=0, alerted_day="")


class AlertTests(unittest.TestCase):
    def test_new_device_detection(self):
        windows_chrome = "Mozilla/5.0 (Windows NT 10.0) Chrome/120"
        android = "Mozilla/5.0 (Linux; Android 14) Chrome/120 Mobile"
        with mock.patch.object(security.db, "execute", return_value=[{"user_agent": windows_chrome}]):
            self.assertFalse(security.is_new_device(7, windows_chrome))
            self.assertTrue(security.is_new_device(7, android))
        with mock.patch.object(security.db, "execute", return_value=[]):
            self.assertFalse(security.is_new_device(7, android))  # first sign-in ever: no alert

    def test_stolen_session_reuse_is_committed_and_reported(self):
        now = sessions.utcnow()
        row = {"token_hash": "h", "user_id": 7, "family_id": "fam", "expires_at": now + sessions.timedelta(days=1),
               "revoked_at": now}

        class Cursor:
            def __init__(self):
                self.sql = []

            def execute(self, sql, params=()):
                self.sql.append(sql)

            def fetchone(self):
                return row

            def close(self):
                pass

        cursor = Cursor()
        conn = mock.MagicMock()
        conn.cursor.return_value = cursor
        with mock.patch.object(db, "acquire", return_value=conn), mock.patch.object(db, "release"), \
             mock.patch.object(security, "on_session_reuse") as reported:
            with self.assertRaises(HTTPException) as caught:
                sessions.rotate("copied-token", "UA")
        self.assertEqual(caught.exception.status_code, 401)
        conn.commit.assert_called_once()           # the family revocation is saved
        self.assertTrue(any("family_id" in s and s.startswith("UPDATE") for s in cursor.sql))
        reported.assert_called_once_with(7)

    def test_failed_sign_in_spike_alerts_admins_once(self):
        security._spike.update(checked=0.0, alerted=0.0)
        with mock.patch.object(security.db, "execute", return_value=[{"n": 80}]), \
             mock.patch.object(security, "alert_admins") as alert:
            security.check_failed_login_spike()
            security._spike["checked"] = 0.0
            security.check_failed_login_spike()
        alert.assert_called_once()
        security._spike.update(checked=0.0, alerted=0.0)

    def test_owner_is_emailed_after_three_wrong_passwords_once_an_hour(self):
        with mock.patch.object(security.db, "execute", return_value=[{"failed": 2, "alerted": 0}]),              mock.patch.object(security, "log_event") as log, mock.patch.object(security, "notify") as notify:
            self.assertFalse(security.check_failed_logins_for_user(1, None))
        notify.assert_not_called()
        log.assert_not_called()
        with mock.patch.object(security.db, "execute", return_value=[{"failed": 3, "alerted": 0}]) as execute,              mock.patch.object(security, "log_event") as log, mock.patch.object(security, "notify") as notify:
            self.assertTrue(security.check_failed_logins_for_user(1, None))
        notify.assert_called_once_with(1, "failed_logins", None, detail="3")
        self.assertEqual(log.call_args.args[:2], (1, "failed_login_alert"))
        sql = execute.call_args.args[0]
        self.assertIn("NOW()", sql)  # same clock as user_events.created_at
        self.assertNotIn("UTC_TIMESTAMP", sql)
        with mock.patch.object(security.db, "execute", return_value=[{"failed": 9, "alerted": 1}]),              mock.patch.object(security, "notify") as notify:
            self.assertFalse(security.check_failed_logins_for_user(1, None))
        notify.assert_not_called()

    def test_wrong_two_step_codes_send_their_own_warning(self):
        with mock.patch.object(security.db, "execute", return_value=[{"failed": 3, "alerted": 0}]) as execute,              mock.patch.object(security, "log_event") as log, mock.patch.object(security, "notify") as notify:
            security.record_failed_2fa(5, None)
        self.assertEqual(log.call_args_list[0].args[:2], (5, "2fa_failed"))
        self.assertEqual(log.call_args_list[1].args[:2], (5, "failed_2fa_alert"))
        notify.assert_called_once_with(5, "failed_2fa", None, detail="3")
        self.assertEqual(execute.call_args.args[1][:2], ("2fa_failed", "failed_2fa_alert"))
        subject, heading, lines, footer = security.NOTICES["failed_2fa"]
        self.assertIn("correct password", lines[0])

    def test_unknown_email_failures_do_not_email_anyone(self):
        with mock.patch.object(security, "log_event"), mock.patch.object(security, "check_failed_login_spike"),              mock.patch.object(security, "check_failed_logins_for_user") as per_user:
            security.record_failed_login(None, None)
        per_user.assert_not_called()

    def test_wrong_two_step_code_at_sign_in_is_recorded(self):
        request = mock.Mock(headers={})
        with mock.patch.object(main.twofactor, "read_challenge", return_value=4),              mock.patch.object(main.twofactor, "check_second_factor", return_value=False),              mock.patch.object(main.security, "record_failed_2fa") as recorded, self.assertRaises(HTTPException):
            main.two_factor_verify(main.TwoFactorIn(challenge="x" * 30, code="123456"), request, mock.Mock())
        recorded.assert_called_once_with(4, request)

    def test_admin_dashboard_requires_two_step_sign_in(self):
        with mock.patch.object(admin, "is_admin", return_value=True), \
             mock.patch.object(admin.db, "execute", return_value=[{"totp_enabled": 0}]), \
             self.assertRaises(HTTPException) as caught:
            admin.require_admin(request(), current_user={"id": 1, "email": "boss@x.co"})
        self.assertIn("two-step", caught.exception.detail)
        with mock.patch.object(admin, "is_admin", return_value=True), \
             mock.patch.object(admin.db, "execute", return_value=[{"totp_enabled": 1}]), \
             mock.patch.object(admin, "record_event") as audit:
            admin.require_admin(request(), current_user={"id": 1, "email": "boss@x.co"})
        self.assertEqual(audit.call_args.args[1], "admin_view")

    def test_security_emails_escape_user_text(self):
        body = security._email_html("<b>Evil</b>", "Heading", ["UPI changed to <script>x</script>"], "footer")
        self.assertNotIn("<script>", body)
        self.assertIn("&lt;script&gt;", body)


if __name__ == "__main__":
    unittest.main()

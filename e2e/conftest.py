"""Browser tests: run against a running Finace (backend :8000, frontend :5517).

    python -m playwright install chromium        # once
    start-finace.bat                             # or start both servers yourself
    python -m pytest e2e                         # from the project root

A throwaway, verified account is created directly in the database for the
signed-in tests and deleted afterwards. The AI chat is answered by a fake
stream, so the tests never spend AI credits.
"""

import os
import secrets
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

WEB = os.getenv("E2E_WEB", "http://127.0.0.1:5517").rstrip("/")
API = os.getenv("E2E_API", "http://127.0.0.1:8000").rstrip("/")


def _up(url: str) -> bool:
    import urllib.request
    try:
        with urllib.request.urlopen(url, timeout=3) as r:
            return r.status == 200
    except Exception:
        return False


def pytest_collection_modifyitems(config, items):
    if not (_up(API + "/health") and _up(WEB + "/auth.html")):
        skip = pytest.mark.skip(reason=f"Finace isn't running at {WEB} and {API}; start it first.")
        for item in items:
            item.add_marker(skip)


@pytest.fixture(scope="session")
def web():
    return WEB


@pytest.fixture(scope="session")
def browser():
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b = p.chromium.launch(headless=os.getenv("E2E_HEADED") != "1")
        yield b
        b.close()


@pytest.fixture()
def page(browser):
    context = browser.new_context(viewport={"width": 1280, "height": 860}, locale="en-IN")
    pg = context.new_page()
    pg.set_default_timeout(10000)
    yield pg
    context.close()


@pytest.fixture(scope="session")
def account():
    """A verified user that exists only for this test run."""
    import bcrypt
    from backend import db

    email = f"e2e.{secrets.token_hex(4)}@example.test"
    password = secrets.token_urlsafe(12)
    hashed = bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()
    user_id = db.execute("INSERT INTO users (full_name, email, dob, password_hash, is_verified) VALUES (%s,%s,%s,%s,1)",
                         ("Eva Tester", email, "1995-01-01", hashed))
    yield {"id": user_id, "email": email, "password": password}
    from backend.features import erase_user
    erase_user(user_id, email)  # the same clean-up as "Delete account", so nothing is left behind
    db.execute("DELETE FROM user_events WHERE user_id=%s", (user_id,))


@pytest.fixture()
def console_errors(page):
    errors: list[str] = []
    page.on("pageerror", lambda exc: errors.append(f"page error: {exc}"))
    page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" and "favicon" not in msg.text else None)
    return errors


@pytest.fixture()
def signed_in(page, web, account):
    # Every test signs in again; start each with a clean count so the sign-in limit doesn't stop the run.
    import hashlib
    from backend import db
    known = [account["email"], f"{account['email']}|127.0.0.1", "127.0.0.1"]
    db.execute("DELETE FROM auth_rate_limits WHERE scope LIKE 'login%%' AND subject_hash IN (%s,%s,%s)",
               tuple(hashlib.sha256(k.encode()).hexdigest() for k in known))
    page.goto(f"{web}/auth.html")
    page.evaluate("try { localStorage.setItem('finace_cookie_consent', JSON.stringify({version: 1})) } catch (e) {}")
    if page.locator("#reveal-toggle").is_visible():
        page.click("#reveal-toggle")
    page.fill("#li-email", account["email"])
    page.fill("#li-pass", account["password"])
    page.click("#li-btn")
    page.wait_for_url("**/Home.html", timeout=15000)
    return page

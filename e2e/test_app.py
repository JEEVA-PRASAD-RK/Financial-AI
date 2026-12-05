"""End-to-end checks of the main journeys in a real browser."""

import re

import pytest
from playwright.sync_api import expect

GUEST_PAGES = ["Home.html", "dashboard.html", "transactions.html", "investment.html", "suggestions.html",
               "networth.html", "challenges.html", "household.html", "tools.html", "tax.html", "cards.html",
               "split.html", "Notifications.html", "index.html", "profile.html", "wrapped.html"]

STATEMENT_CSV = """Date,Narration,Chq/Ref No,Withdrawal Amt,Deposit Amt,Closing Balance
01/11/2026,SALARY ACME TECH,N123456789,,85000.00,97350.00
03/11/2026,UPI-SWIGGY-412345678901,412345678901,650.00,,96700.00
05/11/2026,RENT NOVEMBER HOUSE OWNER,000123,22000.00,,74700.00
08/11/2026,UPI-AMAZON PAY-512345678901,512345678901,2499.00,,72201.00
"""


def test_sign_in_page_and_dob_year_picker(page, web, console_errors):
    page.goto(f"{web}/auth.html")
    if page.locator("#reveal-toggle").is_visible():
        page.click("#reveal-toggle")
    page.click("#tab-register")
    page.click("#reg-dob-display")
    years = page.locator("#reg-dob-year-select option")
    assert years.count() > 100
    page.select_option("#reg-dob-year-select", "1990")
    expect(page.locator("#reg-dob-month")).to_contain_text("1990")
    # Google's script logs its own setup problems (for example an origin not yet allowed in
    # Google Cloud); those are configuration, not bugs in Finace.
    assert not [e for e in console_errors if "Failed to load resource" not in e and "GSI_LOGGER" not in e], console_errors


@pytest.mark.parametrize("name", GUEST_PAGES)
def test_every_page_loads_for_guests_without_script_errors(page, web, console_errors, name):
    page.goto(f"{web}/{name}")
    page.wait_for_load_state("networkidle")
    expect(page.locator(".sb-nav .nav-item").first).to_be_visible()
    assert not [e for e in console_errors if e.startswith("page error")], console_errors


def test_signed_in_journey(signed_in, web, tmp_path, console_errors):
    page = signed_in
    expect(page.locator("#greet")).to_contain_text("Eva")

    # Upload a CSV statement on the Dashboard.
    page.goto(f"{web}/dashboard.html")
    csv = tmp_path / "statement.csv"
    csv.write_text(STATEMENT_CSV, encoding="utf-8")
    page.evaluate("openUploadModal()")
    page.set_input_files("#stmt-file", str(csv))
    expect(page.locator("#pp-count")).to_contain_text("4 transactions", timeout=15000)
    page.click("#apply-btn")
    expect(page.locator("#toast-text")).to_contain_text("Saved", timeout=15000)

    # The statement shows on Transactions; then add a bank SMS there.
    page.goto(f"{web}/transactions.html")
    expect(page.locator(".tx-table-row")).to_have_count(4, timeout=15000)
    page.click("#txp-add-sms")
    page.fill("#txp-sms-text", "Rs.120.00 debited from A/c XX1234 on 20-11-26 to VPA chaiwala@ybl. UPI Ref 633311112222")
    expect(page.locator("#txp-sms-save")).to_have_text(re.compile("Add 1 transaction"), timeout=10000)
    page.click("#txp-sms-save")
    expect(page.locator(".tx-table-row")).to_have_count(5, timeout=15000)
    expect(page.locator(".txp-src").first).to_have_text("sms")

    # Home shows the money pulse and the Finace Score.
    page.goto(f"{web}/Home.html")
    expect(page.locator("#score-num")).to_have_text(re.compile(r"^\d{3}$"), timeout=15000)
    assert not [e for e in console_errors if e.startswith("page error")], console_errors


def test_ai_chat_streams_a_reply(signed_in, web):
    page = signed_in

    def fake_stream(route):
        body = ('data: {"conversation_id": 1}\n\n'
                'data: {"delta": "Save **20%** of your salary "}\n\n'
                'data: {"delta": "on payday."}\n\n'
                'data: {"done": true}\n\n')
        route.fulfill(status=200, headers={"Content-Type": "text/event-stream", "Access-Control-Allow-Origin": web,
                                           "Access-Control-Allow-Credentials": "true"}, body=body)

    page.route("**/chat/stream", fake_stream)
    page.route("**/chat/conversations/1", lambda r: r.fulfill(status=404, body="{}"))
    page.goto(f"{web}/index.html")
    page.fill("#chat-input", "How much should I save?")
    page.keyboard.press("Enter")
    reply = page.locator(".msg .md").last
    expect(reply).to_contain_text("Save 20% of your salary on payday.", timeout=10000)
    expect(reply.locator("strong")).to_have_text("20%")


def test_ai_chat_reads_a_payment_screenshot(signed_in, web, tmp_path):
    from PIL import Image
    page = signed_in
    shot = tmp_path / "gpay-payment.png"
    Image.new("RGB", (360, 640), (240, 240, 240)).save(shot)
    sent = {}

    def fake_stream(route):
        body = route.request.post_data_buffer or b""
        sent["has_picture"] = b'filename="gpay-payment.png"' in body and b"image/png" in body
        sent["has_question"] = b"Did this payment go through?" in body
        route.fulfill(status=200, headers={"Content-Type": "text/event-stream", "Access-Control-Allow-Origin": web,
                                           "Access-Control-Allow-Credentials": "true"},
                      body='data: {"delta": "This UPI payment of ₹450 to Swiggy shows Successful."}\n\ndata: {"done": true}\n\n')

    page.route("**/chat/stream", fake_stream)
    page.goto(f"{web}/index.html")
    page.set_input_files("#file-input", str(shot))
    expect(page.locator("#attachment")).to_be_visible()
    expect(page.locator("#attachment .chat-attachment-icon img")).to_have_count(1)  # thumbnail
    page.fill("#chat-input", "Did this payment go through?")
    page.keyboard.press("Enter")
    expect(page.locator(".msg--user .msg-image")).to_have_count(1)
    expect(page.locator(".msg .md").last).to_contain_text("shows Successful", timeout=10000)
    assert sent == {"has_picture": True, "has_question": True}


def test_no_page_breaks_the_content_security_policy(signed_in, web):
    """Every page, signed in, loads without the browser blocking anything under the CSP."""
    page = signed_in
    blocked: list[str] = []
    page.on("console", lambda msg: blocked.append(f"{page.url}: {msg.text}") if "Content Security Policy" in msg.text else None)
    for name in [*GUEST_PAGES, "profile.html", "privacy.html"]:
        page.goto(f"{web}/{name}")
        page.wait_for_load_state("networkidle")
    assert not blocked, blocked
    headers = page.request.get(f"{web}/Home.html").headers
    assert "frame-ancestors 'none'" in headers["content-security-policy"]
    assert headers["x-frame-options"] == "DENY"


def test_sign_up_needs_privacy_consent(page, web):
    page.goto(f"{web}/auth.html")
    if page.locator("#reveal-toggle").is_visible():
        page.click("#reveal-toggle")
    page.click("#tab-register")
    page.fill("#reg-name", "Consent Tester")
    page.fill("#reg-email", "consent.tester@example.test")
    page.evaluate("document.getElementById('reg-dob').value = '1995-01-01'")
    page.fill("#reg-pass", "Teal-Harbor-2931")
    page.click("#reg-btn")
    expect(page.locator("#reg-err")).to_contain_text("privacy notice")
    expect(page.locator("#reg-consent")).to_be_visible()


def test_security_checkup_and_confirm_its_you(signed_in, web, account):
    page = signed_in
    page.goto(f"{web}/profile.html")
    expect(page.locator("#pf-check-score")).to_have_text(re.compile(r"^\d/5$"), timeout=15000)
    expect(page.locator("#pf-check-list li")).to_have_count(5)

    # Downloading all your data asks "confirm it's you" first.
    page.click("#export-btn")
    dialog = page.locator(".fs-overlay")
    expect(dialog).to_contain_text("Confirm it")
    dialog.locator("input[name=password]").fill("not-the-password")
    dialog.locator("button[type=submit]").click()
    expect(dialog.locator(".fs-err")).to_contain_text("not correct")
    dialog.locator("input[name=password]").fill(account["password"])
    with page.expect_download() as download:
        dialog.locator("button[type=submit]").click()
    assert download.value.suggested_filename.startswith("finace-my-data")
    expect(dialog).to_have_count(0)

    # Within the next few minutes it isn't asked again.
    with page.expect_download():
        page.click("#export-btn")
    expect(page.locator(".fs-overlay")).to_have_count(0)


def test_change_password_signs_in_with_the_new_one(signed_in, web, account):
    page = signed_in
    page.goto(f"{web}/profile.html")
    page.click("#pw-btn")
    dialog = page.locator(".fs-overlay")
    new_password = "Kite-Meadow-" + account["password"][:6]
    dialog.locator("input[name=current]").fill(account["password"])
    dialog.locator("input[name=next]").fill(new_password)
    dialog.locator("input[name=again]").fill(new_password)
    dialog.locator("button[type=submit]").click()
    expect(page.locator("#toast-text")).to_contain_text("Password changed", timeout=15000)
    # Still signed in on this device; put the old password back for the other tests.
    result = page.evaluate("""async ([oldPw, newPw]) => {
        const r = await fetch(window.FINACE_API_BASE + '/auth/change-password', {method: 'POST',
            headers: {'Content-Type': 'application/json'}, body: JSON.stringify({current_password: newPw, new_password: oldPw})});
        return r.status; }""", [account["password"], new_password])
    assert result == 200

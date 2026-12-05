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

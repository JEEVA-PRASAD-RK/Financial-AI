"""End-to-end checks of the main journeys in a real browser."""

import pathlib
import re

import pytest
from playwright.sync_api import expect

GUEST_PAGES = ["Home.html", "dashboard.html", "transactions.html", "investment.html", "suggestions.html",
               "networth.html", "challenges.html", "household.html", "tools.html", "tax.html", "cards.html", "checkin.html",
               "split.html", "Notifications.html", "index.html", "profile.html", "wrapped.html", "calculators.html"]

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
    expect(page.locator(".sb-nav .nav-row").first).to_be_hidden()  # the menu waits off-screen
    page.click(".nav-fab")
    expect(page.locator(".sb-nav .nav-row").first).to_be_visible()
    assert not [e for e in console_errors if e.startswith("page error")], console_errors


@pytest.mark.parametrize("size", [(1366, 768), (375, 812)])
def test_floating_menu_button_opens_and_closes_the_sidebar(page, web, size):
    page.set_viewport_size({"width": size[0], "height": size[1]})
    page.goto(f"{web}/dashboard.html")
    fab = page.locator(".nav-fab")
    sidebar = page.locator("aside.sidebar")
    expect(fab).to_have_attribute("aria-expanded", "false")
    assert sidebar.bounding_box()["x"] + sidebar.bounding_box()["width"] <= 0  # off-screen
    if size[0] > 760:  # the page keeps only a slim gutter for the button
        assert page.locator(".layout > .main").bounding_box()["x"] < 100

    fab.click()
    expect(fab).to_have_attribute("aria-expanded", "true")
    expect(page.locator(".sb-nav .nav-row.active")).to_be_focused()  # its group starts open
    expect(page.locator(".nav-list > li")).to_have_count(5)
    expect(page.locator(".nav-group[aria-expanded=true]")).to_have_text("My money")
    page.click(".nav-group:has-text('Plan')")  # opening one group closes the other
    expect(page.locator(".sb-nav .nav-row", has_text="Household")).to_be_visible()
    expect(page.locator(".sb-nav .nav-row", has_text="Transactions")).to_be_hidden()
    page.click(".nav-group:has-text('My money')")
    page.keyboard.press("Escape")
    expect(fab).to_have_attribute("aria-expanded", "false")
    expect(fab).to_be_focused()

    fab.click()
    page.click(".nav-scrim", position={"x": size[0] - 20, "y": size[1] // 2})  # click the dimmed page
    expect(fab).to_have_attribute("aria-expanded", "false")
    fab.click()
    page.click(".sb-close")
    expect(fab).to_have_attribute("aria-expanded", "false")
    fab.click()
    page.locator(".sb-nav .nav-row", has_text="Transactions").click()
    page.wait_for_url("**/transactions.html")


def test_logo_flips_and_the_name_comes_out_of_it(page, web):
    page.goto(f"{web}/dashboard.html")
    box = page.locator(".nav-brand").bounding_box()
    last_letter = page.locator(".nav-word-name span").last

    def letter_shows():  # right of the logo, so no longer clipped behind it
        return last_letter.bounding_box()["x"] > box["x"] + box["width"]

    assert not letter_shows()
    page.click(".nav-fab")
    page.wait_for_timeout(1000)
    assert letter_shows()
    page.keyboard.press("Escape")
    page.wait_for_timeout(1000)
    assert not letter_shows()

    turned = "new DOMMatrix(getComputedStyle(document.querySelector('.logo-flip')).transform).m11"
    assert page.evaluate(turned) > 0.9  # dark face
    page.click("#theme-toggle")
    for _ in range(60):  # on its way round
        if abs(page.evaluate(turned)) < 0.99:
            break
        page.wait_for_timeout(20)
    else:
        raise AssertionError("the logo jumped instead of turning")
    page.wait_for_timeout(1000)
    assert page.evaluate(turned) < -0.9  # light face


def test_home_score_card_opens_its_details(page, web):
    page.goto(f"{web}/Home.html")  # a visitor sees sample numbers
    expect(page.locator("#score-num")).to_have_text("742")  # counted up with the ring
    card = page.locator("#score").bounding_box()
    assert abs(card["width"] - card["height"]) < 2  # a square
    expect(page.locator("#score-parts")).to_be_hidden()
    page.click("#score")
    expect(page.locator("#score-parts li")).to_have_count(5)
    expect(page.locator("#score-parts")).to_be_visible()
    page.click("#score")
    expect(page.locator("#score-parts")).to_be_hidden()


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


NEWER_STATEMENT_CSV = """Date,Narration,Chq/Ref No,Withdrawal Amt,Deposit Amt,Closing Balance
01/12/2026,SALARY BONUSCO DECEMBER,N222222222,,91000.00,99000.00
04/12/2026,UPI-BLINKIT-712345678901,712345678901,310.00,,98690.00
09/12/2026,UPI-RAPIDO RIDE-812345678901,812345678901,140.00,,98550.00
"""

OLDER_STATEMENT_CSV = """Date,Narration,Chq/Ref No,Withdrawal Amt,Deposit Amt,Closing Balance
02/01/2026,SALARY OLDCO JANUARY,N111111111,,60000.00,70000.00
14/02/2026,UPI-ZOMATO-612345678901,612345678901,480.00,,69520.00
20/03/2026,ELECTRICITY BILL MARCH,000777,1900.00,,67620.00
"""


def test_an_older_statement_uploaded_later_goes_into_its_own_months(signed_in, web, tmp_path):
    """A Jan–Mar statement uploaded after a December one must not become the
    'recent' activity: it fills in Jan–Mar and the dashboard stays on December."""
    page = signed_in
    page.goto(f"{web}/dashboard.html")
    count = page.locator("#transactions-count")
    names = page.locator("#transactions-body .tx-name")

    def upload(name, text, rows):
        path = tmp_path / name
        path.write_text(text, encoding="utf-8")
        page.evaluate("openUploadModal()")
        page.set_input_files("#stmt-file", str(path))
        expect(page.locator("#pp-count")).to_contain_text(f"{rows} transactions", timeout=15000)
        page.click("#apply-btn")

    upload("december.csv", NEWER_STATEMENT_CSV, 3)
    expect(page.locator("#toast-text")).to_contain_text("Saved", timeout=15000)
    expect(page.locator("#spending-tag")).to_have_text("Dec 2026", timeout=15000)
    expect(names.first).to_contain_text("RAPIDO", timeout=15000)
    before = int(count.inner_text().split()[0])

    upload("jan-mar.csv", OLDER_STATEMENT_CSV, 3)
    expect(page.locator("#toast-text")).to_contain_text("Jan – Mar 2026", timeout=15000)
    expect(count).to_have_text(f"{before + 3} total", timeout=15000)
    # Still December on the cards, and the newest transactions are still first.
    expect(page.locator("#spending-tag")).to_have_text("Dec 2026")
    expect(page.locator("#sum-income")).to_contain_text("91,000")
    expect(names.nth(0)).to_contain_text("RAPIDO")
    expect(names.nth(1)).to_contain_text("BLINKIT")

    # After a reload too, and the Jan–Mar rows sit in their own months on Transactions.
    page.reload()
    expect(page.locator("#spending-tag")).to_have_text("Dec 2026", timeout=15000)
    expect(names.first).to_contain_text("RAPIDO", timeout=15000)
    page.goto(f"{web}/transactions.html")
    rows = page.locator(".tx-table-row")
    expect(rows.first).to_contain_text("RAPIDO", timeout=15000)
    expect(rows.last).to_contain_text("OLDCO")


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


def test_a_locked_statement_asks_for_its_password(signed_in, web, tmp_path):
    from pypdf import PdfReader, PdfWriter
    page = signed_in
    maker = page.context.new_page()
    maker.set_content("<table><tr><th>Date</th><th>Description</th><th>Debit</th><th>Credit</th><th>Balance</th></tr>"
                      "<tr><td>02/02/2026</td><td>UPI/SWIGGY/1</td><td>450.00</td><td></td><td>49,550.00</td></tr>"
                      "<tr><td>05/02/2026</td><td>UPI/BIGBASKET/2</td><td>1,250.00</td><td></td><td>48,300.00</td></tr></table>")
    plain, locked = tmp_path / "plain.pdf", tmp_path / "locked.pdf"
    maker.pdf(path=str(plain))
    maker.close()
    writer = PdfWriter(clone_from=PdfReader(str(plain)))
    writer.encrypt("test1990", algorithm="AES-256")
    writer.write(str(locked))

    page.goto(f"{web}/dashboard.html")
    page.evaluate("openUploadModal()")
    page.set_input_files("#stmt-file", str(locked))
    page.fill("#pdf-pass-input", "wrong")
    page.keyboard.press("Enter")
    expect(page.get_by_text("didn't open it")).to_be_visible()
    page.fill("#pdf-pass-input", "test1990")
    page.keyboard.press("Enter")
    expect(page.locator("#pp-count")).to_contain_text("2 transactions", timeout=30000)


def test_every_button_is_connected(signed_in, web):
    """Buttons name their action in data-on-*; none may point at a function that doesn't exist."""
    page = signed_in
    for name in [*GUEST_PAGES, "profile.html", "privacy.html"]:
        page.goto(f"{web}/{name}")
        page.wait_for_load_state("networkidle")
        missing, inline = page.evaluate("""() => {
            const missing = [], inline = [];
            for (const el of document.querySelectorAll('*')) for (const a of el.attributes) {
                if (a.name.startsWith('data-on-')) missing.push(...FinaceActions.missing(a.value));
                else if (/^on[a-z]+$/.test(a.name)) inline.push(a.name + '=' + a.value);
            }
            return [missing, inline];
        }""")
        assert not missing, (name, missing)
        assert not inline, (name, inline)


def test_tamil_and_hindi(page, web):
    for code in ("ta", "hi"):
        page.goto(f"{web}/auth.html")
        before = page.locator("#li-btn").inner_text()
        page.evaluate("code => localStorage.setItem('finace_lang', code)", code)
        page.reload()
        expect(page.locator("#li-btn")).not_to_have_text(before)
        assert page.evaluate("document.documentElement.lang") == code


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


def _open_sign_in(page, web):
    page.add_init_script("try { localStorage.setItem('finace_cookie_consent', JSON.stringify({version: 1})) } catch (e) {}")
    page.goto(f"{web}/auth.html")
    if page.locator("#reveal-toggle").is_visible():
        page.click("#reveal-toggle")


@pytest.mark.parametrize("width", [1366, 390])
def test_sign_in_page_shows_the_logo_of_each_theme(page, web, width):
    page.set_viewport_size({"width": width, "height": 800})
    _open_sign_in(page, web)
    logo = page.locator(".brand-logo img" if width > 720 else ".box-brand img")
    for theme in ("dark", "light"):
        page.evaluate("theme => finaceTheme.setTheme(theme)", theme)
        for _ in range(2):  # right after the switch, and after loading the page again
            expect(logo).to_have_attribute("src", f"assets/brand/finace-logo-{theme}.png")
            expect(logo).to_have_js_property("naturalWidth", 288)
            expect(logo).to_be_visible()
            page.reload()


def test_logo_comes_back_after_a_failed_request(page, web):
    """One lost request used to leave a plain green square where the logo belongs."""
    lost = []

    def lose_first_two(route):
        if len(lost) < 2:
            lost.append(1)
            route.abort()
        else:
            route.continue_()

    page.route("**/finace-logo-*.png", lose_first_two)
    page.goto(f"{web}/auth.html")
    expect(page.locator(".brand-logo img")).to_have_js_property("naturalWidth", 288)
    assert len(lost) == 2


def test_every_page_has_a_tab_icon(page, web):
    for name in sorted(p.name for p in (pathlib.Path(__file__).resolve().parent.parent / "frontend").glob("*.html")):
        html = page.request.get(f"{web}/{name}").text()
        assert 'rel="icon"' in html, name
    for icon in ("favicon.ico", "assets/brand/tab-icon.png"):
        assert page.request.get(f"{web}/{icon}").ok, icon


def test_enter_goes_to_the_next_box_and_sends_from_the_last(page, web):
    sent = []
    page.route("**/login", lambda route: (sent.append(1), route.fulfill(status=401, json={"detail": "Wrong email or password."})))
    _open_sign_in(page, web)
    page.fill("#li-email", "someone@example.test")
    page.press("#li-email", "Enter")
    expect(page.locator("#li-pass")).to_be_focused()
    assert not sent
    page.fill("#li-pass", "Teal-Harbor-2931")
    page.press("#li-pass", "Enter")
    expect(page.locator("#login-err")).to_be_visible()
    assert len(sent) == 1

    page.click("#tab-register")
    page.fill("#reg-name", "Enter Tester")
    page.press("#reg-name", "Enter")
    expect(page.locator("#reg-email")).to_be_focused()
    page.fill("#reg-email", "enter.tester@example.test")
    page.press("#reg-email", "Enter")
    expect(page.locator("#reg-dob-display")).to_be_focused()


def test_misspelled_mail_address_is_questioned_before_a_code_is_asked_for(page, web):
    asked = []

    def answer(route):
        asked.append(route.request.post_data)
        route.fulfill(status=200, json={"message": "ok"})

    page.route("**/forgot-password", answer)
    _open_sign_in(page, web)
    page.click("text=Forgot password?")
    page.fill("#fp-email", "someone@gmail.co")
    page.press("#fp-email", "Enter")
    expect(page.locator("#fp-email-err")).to_contain_text("someone@gmail.com")
    assert not asked
    page.click("text=Yes, use it")
    expect(page.locator("#fp-otp-sub")).to_contain_text("someone@gmail.com")
    assert len(asked) == 1 and "someone@gmail.com" in asked[0]
    expect(page.locator("#fp-resend")).to_be_disabled()  # the first mail needs a moment to arrive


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


def test_calculators_work_without_signing_in(page, web):
    page.goto(f"{web}/calculators.html")
    page.check("input[name=cl-type][value=flat]", force=True)
    expect(page.locator("#cl-out")).to_contain_text("₹18,056")  # ₹5 lakh at 10% flat for 36 months
    expect(page.locator("#cl-tip")).to_contain_text("reducing balance")
    page.fill("#ll-paid", "240")
    expect(page.locator("#ll-tip")).to_contain_text("fully repaid")
    page.select_option("#fd-comp", "0")
    expect(page.locator("#fd-out")).to_contain_text("₹1,21,000")  # ₹1 lakh at 7% simple for 3 years


def test_quick_add_in_plain_words(signed_in, web):
    page = signed_in
    page.goto(f"{web}/transactions.html")
    page.wait_for_load_state("networkidle")
    before = page.locator(".tx-table-row").count()
    page.fill("#txp-quick-text", "spent 640 on movies yesterday")
    page.keyboard.press("Enter")
    expect(page.locator("#txp-cash-modal")).to_have_class(re.compile("open"))
    expect(page.locator("#txp-cash-amt")).to_have_value("640")
    expect(page.locator("#txp-cash-desc")).to_have_value("Movies")
    page.click("#txp-cash-save")
    expect(page.locator(".tx-table-row")).to_have_count(before + 1, timeout=15000)


def test_link_a_phone_and_sync_a_payment(signed_in, web, account):
    import urllib.request, json as _json
    page = signed_in
    page.goto(f"{web}/profile.html")
    page.click("#pf-phone-btn")
    dialog = page.locator(".fs-overlay")
    expect(dialog).to_contain_text("Confirm it")
    dialog.locator("input[name=password]").fill(account["password"])
    dialog.locator("button[type=submit]").click()
    code = page.locator(".pf-code")
    expect(code).to_have_text(re.compile(r"^[A-Z0-9]{4}-[A-Z0-9]{4}$"), timeout=15000)

    api = page.evaluate("window.FINACE_API_BASE")
    def post(path, body, token=None):
        req = urllib.request.Request(api + path, data=_json.dumps(body).encode(), method="POST",
                                     headers={"Content-Type": "application/json", **({"Authorization": "Bearer " + token} if token else {})})
        with urllib.request.urlopen(req, timeout=10) as r:
            return _json.loads(r.read())
    linked = post("/phone/link", {"code": code.inner_text(), "device_name": "Test Pixel"})
    payment = {"amount": 450, "txn_type": "DEBIT", "merchant": "SWIGGY", "txn_date": "2026-11-28T13:05:00+05:30",
               "source": "ANDROID_SMS", "sender": "VK-HDFCBK", "reference": "634599990001", "account_mask": "XX4321"}
    first = post("/phone/sync", {"transactions": [payment]}, linked["token"])
    again = post("/phone/sync", {"transactions": [dict(payment, source="ANDROID_NOTIFICATION", sender="com.phonepe.app")]}, linked["token"])
    assert (first["added"], again["added"], again["duplicates"]) == (1, 0, 1)

    page.goto(f"{web}/transactions.html")
    expect(page.locator(".txp-src", has_text="phone")).to_have_count(1, timeout=15000)
    expect(page.locator("#txp-accounts")).to_contain_text("HDFC Bank XX4321")

    page.goto(f"{web}/profile.html")
    expect(page.locator("#pf-phone-list")).to_contain_text("Test Pixel")
    page.once("dialog", lambda d: d.accept())
    page.locator("#pf-phone-list [data-unlink]").click()
    expect(page.locator("#pf-phone-list")).to_contain_text("No phone linked yet", timeout=10000)
    try:
        post("/phone/sync", {"transactions": [payment]}, linked["token"])
        raise AssertionError("a removed phone could still sync")
    except urllib.error.HTTPError as exc:
        assert exc.code == 401


# ── Quick add, safe to spend, check-in, statement check, passkeys ───────────
def _quick_add(page, text):
    page.keyboard.press("Control+k")
    page.locator(".qa input").first.fill(text)
    page.keyboard.press("Enter")
    expect(page.locator(".qa-toast.on")).to_be_visible()


def test_quick_add_saves_and_waits_when_offline(signed_in, web):
    page = signed_in
    page.wait_for_load_state("networkidle")
    _quick_add(page, "spent 240 on swiggy today")
    expect(page.locator(".qa-toast")).to_contain_text("Saved")
    page.wait_for_timeout(500)
    page.context.set_offline(True)
    _quick_add(page, "auto 80 yesterday")
    expect(page.locator(".qa-toast")).to_contain_text("Saved on this device")
    page.context.set_offline(False)
    expect(page.locator(".qa-toast")).to_contain_text("Added the spend you wrote offline")
    page.goto(f"{web}/transactions.html")
    expect(page.locator("#txp-body")).to_contain_text("Swiggy")
    assert page.locator("#txp-body").inner_text().count("₹80") == 1  # sent once, not twice


def test_check_in_sorts_new_payments(signed_in, web):
    page = signed_in
    page.goto(f"{web}/checkin.html")
    for _ in range(8):
        card = page.locator("#ck-card")
        try:
            expect(card).to_be_visible(timeout=4000)
        except AssertionError:
            break
        page.click("#ck-yes" if page.locator("#ck-yes").count() else "#ck-skip")
        page.wait_for_timeout(700)
    expect(page.locator("#page-content")).to_contain_text(re.compile("All done for today|Nothing new to sort|Done for today"))


def test_statement_balances_are_checked(signed_in, web, tmp_path):
    page = signed_in
    page.goto(f"{web}/dashboard.html")
    good, bad = tmp_path / "good.csv", tmp_path / "bad.csv"
    good.write_text(STATEMENT_CSV, encoding="utf-8")
    bad.write_text(STATEMENT_CSV.replace(",650.00,", ",65.00,"), encoding="utf-8")
    page.evaluate("openUploadModal()")
    page.set_input_files("#stmt-file", str(good))
    expect(page.locator("#pp-check")).to_contain_text("Every balance matches")
    page.set_input_files("#stmt-file", str(bad))
    expect(page.locator("#pp-check")).to_contain_text("Please check")


def test_passkey_can_be_added_and_signs_in(signed_in, web, account):
    page = signed_in
    if "127.0.0.1" in web:
        pytest.skip("Browsers refuse passkeys on an IP address; set E2E_WEB=http://localhost:5517.")
    cdp = page.context.new_cdp_session(page)
    cdp.send("WebAuthn.enable")
    cdp.send("WebAuthn.addVirtualAuthenticator", {"options": {
        "protocol": "ctap2", "transport": "internal", "hasResidentKey": True, "hasUserVerification": True,
        "isUserVerified": True, "automaticPresenceSimulation": True}})
    page.goto(f"{web}/profile.html")
    page.click("#pf-pk-btn")
    confirm = page.locator("input[type=password]:visible").first
    confirm.fill(account["password"])
    confirm.press("Enter")
    expect(page.locator("#pf-pk-list [data-passkey]")).to_have_count(1)
    page.evaluate("finaceAuth.logout()")
    page.wait_for_url("**/auth.html*")
    if page.evaluate("document.getElementById('auth-content').inert"):
        page.click("#reveal-toggle")
    page.click("#passkey-btn")
    page.wait_for_url("**/Home.html", timeout=15000)

/* The script of auth.html. */
const API = window.FINACE_API_BASE || 'http://127.0.0.1:8000';
let fpEmail = '';
let fpToken = '';
let regPendingEmail = '';
let regPendingName = '';
let closeDOBPicker = null;

/* ── UTILS ── */
function showToast(icon, msg) {
    document.getElementById('toast-icon').textContent = icon;
    document.getElementById('toast-text').textContent = msg;
    const t = document.getElementById('toast');
    t.classList.add('show');
    setTimeout(() => t.classList.remove('show'), 3200);
}

function showMsg(id, msg, type = 'err') {
    const el = document.getElementById(id);
    if (!el) return;
    el.textContent = msg;
    el.className = `msg-box ${type}`;
    el.style.display = 'flex';
}
function hideMsg(id) {
    const el = document.getElementById(id);
    if (el) el.style.display = 'none';
}

/* ── "gmail.co" → "gmail.com" ──
   Finace can't say "no account with that address" (that would tell strangers who
   has one), so a spelling slip looked like a mail that never arrived. */
const MAIL_SLIPS = {
    'gmail.com': ['gmail.co', 'gmail.cm', 'gmail.om', 'gmail.con', 'gmail.cim', 'gmail.comm', 'gmail.in', 'gmail.co.in', 'gmail', 'gmai.com', 'gmial.com', 'gmal.com', 'gamil.com', 'gnail.com', 'gmaill.com', 'gmil.com', 'gail.com', 'googlemail.co'],
    'yahoo.com': ['yahoo.co', 'yahoo.con', 'yahoo.cm', 'yaho.com', 'yahooo.com', 'yhoo.com'],
    'outlook.com': ['outlook.co', 'outlook.con', 'outlok.com', 'outllook.com', 'outloo.com'],
    'hotmail.com': ['hotmail.co', 'hotmail.con', 'hotmai.com', 'hotmial.com', 'hotmal.com'],
    'icloud.com': ['icloud.co', 'icloud.con', 'iclod.com', 'icoud.com'],
    'rediffmail.com': ['rediffmail.co', 'redifmail.com', 'rediffmail.con']
};
function correctedEmail(email) {
    const at = email.lastIndexOf('@');
    if (at < 1) return '';
    const domain = email.slice(at + 1).toLowerCase();
    const right = Object.keys(MAIL_SLIPS).find(name => MAIL_SLIPS[name].includes(domain));
    return right ? email.slice(0, at + 1) + right : '';
}
let keptEmail = ''; // "No, keep it" was pressed for this one
/** Asks "Did you mean …?" in the form's message box. True means: wait for the answer. */
function askAboutSlip(input, boxId, carryOn) {
    const typed = input.value.trim();
    const better = correctedEmail(typed);
    if (!better || typed === keptEmail) return false;
    showMsg(boxId, 'Is this the address you meant?', 'warn');
    const box = document.getElementById(boxId);
    const suggestion = document.createElement('strong');
    suggestion.textContent = better;
    box.appendChild(suggestion);
    const choice = (label, pick) => {
        const button = document.createElement('button');
        button.type = 'button'; button.className = 'slip-btn'; button.textContent = label;
        button.addEventListener('click', () => { pick(); hideMsg(boxId); carryOn(); });
        box.appendChild(button);
        return button;
    };
    const yes = choice('Yes, use it', () => { input.value = better; });
    choice('No, keep mine', () => { keptEmail = typed; });
    yes.focus();
    return true;
}

/* ── RESEND ── a mail takes a few seconds; asking again straight away cancels
   the code that is already on its way. */
const RESEND_WAIT = 45;
const resendTimers = {};
function startResendWait(buttonId) {
    const button = document.getElementById(buttonId);
    if (!button) return;
    clearInterval(resendTimers[buttonId]);
    let left = RESEND_WAIT;
    const show = () => {
        button.disabled = left > 0;
        button.textContent = left > 0 ? `Resend in ${left}s` : 'Resend OTP';
        if (left-- <= 0) clearInterval(resendTimers[buttonId]);
    };
    show();
    resendTimers[buttonId] = setInterval(show, 1000);
}
/** The line above the code boxes. The address is its own element, so the words around it can be translated. */
function sayCodeIsComing(id, words, email) {
    const address = document.createElement('strong');
    address.textContent = email;
    address.style.overflowWrap = 'anywhere';
    document.getElementById(id).replaceChildren(words + ' ', address, document.createElement('br'),
        'It usually arrives within a minute. Nothing? Check the spelling of the address, then your spam folder.');
}

function parseISODateValue(value) {
    const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(value || '');
    if (!match) return null;
    const date = new Date(0);
    date.setHours(0, 0, 0, 0);
    date.setFullYear(Number(match[1]), Number(match[2]) - 1, Number(match[3]));
    return date.getFullYear() === Number(match[1])
        && date.getMonth() === Number(match[2]) - 1
        && date.getDate() === Number(match[3]) ? date : null;
}

function initDateOfBirthPicker() {
    const valueInput = document.getElementById('reg-dob');
    const displayInput = document.getElementById('reg-dob-display');
    const calendar = document.getElementById('reg-dob-calendar');
    const monthLabel = document.getElementById('reg-dob-month');
    const grid = document.getElementById('reg-dob-grid');
    const status = document.getElementById('reg-dob-status');
    const clearButton = calendar?.querySelector('[data-calendar-action="clear"]');
    const monthSelect = document.getElementById('reg-dob-month-select');
    const yearSelect = document.getElementById('reg-dob-year-select');
    const nextButton = calendar?.querySelector('[data-calendar-action="next"]');
    const prevButton = calendar?.querySelector('[data-calendar-action="previous"]');
    if (!valueInput || !displayInput || !calendar || !monthLabel || !grid || !status || !clearButton || !monthSelect || !yearSelect) return;

    const displayFormatter = new Intl.DateTimeFormat('en-GB', {
        day: '2-digit',
        month: 'short',
        year: 'numeric'
    });
    const dateLabelFormatter = new Intl.DateTimeFormat('en-US', {
        weekday: 'long',
        month: 'long',
        day: 'numeric',
        year: 'numeric'
    });
    const monthFormatter = new Intl.DateTimeFormat('en-US', { month: 'long', year: 'numeric' });
    const today = new Date();
    today.setHours(0, 0, 0, 0);
    const MIN_YEAR = today.getFullYear() - 110;
    const MAX_YEAR = today.getFullYear();
    const defaultBirthDate = () => new Date(today.getFullYear() - 25, 0, 1);
    const monthNames = Array.from({ length: 12 }, (_, m) => new Intl.DateTimeFormat('en-US', { month: 'long' }).format(new Date(2000, m, 1)));
    monthNames.forEach((name, m) => monthSelect.add(new Option(name, String(m))));
    for (let y = MAX_YEAR; y >= MIN_YEAR; y--) yearSelect.add(new Option(String(y), String(y)));
    let selectedDate = parseISODateValue(valueInput.value);
    let activeDate = selectedDate || defaultBirthDate();
    let viewYear = activeDate.getFullYear();
    let viewMonth = activeDate.getMonth();
    let closeTimer = null;

    if (selectedDate) displayInput.value = displayFormatter.format(selectedDate);
    else valueInput.value = '';

    function toISODate(date) {
        return `${String(date.getFullYear()).padStart(4, '0')}-${String(date.getMonth() + 1).padStart(2, '0')}-${String(date.getDate()).padStart(2, '0')}`;
    }

    function createDate(year, month, day) {
        const date = new Date(0);
        date.setHours(0, 0, 0, 0);
        date.setFullYear(year, month, day);
        return date;
    }

    function daysInMonth(year, month) {
        return createDate(year, month + 1, 0).getDate();
    }

    function renderCalendar() {
        const firstDay = createDate(viewYear, viewMonth, 1).getDay();
        const selectedISO = selectedDate ? toISODate(selectedDate) : '';
        const todayISO = toISODate(today);
        monthLabel.textContent = monthFormatter.format(createDate(viewYear, viewMonth, 1));
        monthSelect.value = String(viewMonth);
        yearSelect.value = String(viewYear);
        // Months after the current one can't be picked in the current year.
        Array.from(monthSelect.options).forEach((option, m) => { option.disabled = viewYear === MAX_YEAR && m > today.getMonth(); });
        if (nextButton) nextButton.disabled = viewYear === MAX_YEAR && viewMonth >= today.getMonth();
        if (prevButton) prevButton.disabled = viewYear === MIN_YEAR && viewMonth === 0;
        grid.replaceChildren();

        for (let index = 0; index < 42; index++) {
            const date = createDate(viewYear, viewMonth, index - firstDay + 1);
            const iso = toISODate(date);
            const button = document.createElement('button');
            button.type = 'button';
            button.dataset.date = iso;
            button.setAttribute('role', 'gridcell');
            button.setAttribute('aria-label', dateLabelFormatter.format(date));
            button.setAttribute('aria-selected', String(iso === selectedISO));
            button.tabIndex = iso === toISODate(activeDate) ? 0 : -1;
            button.textContent = String(date.getDate());
            if (date.getMonth() !== viewMonth) button.classList.add('is-outside-month');
            if (iso === todayISO) {
                button.classList.add('is-today');
                button.setAttribute('aria-current', 'date');
            }
            if (iso === selectedISO) button.classList.add('is-selected');
            if (date > today || date.getFullYear() < MIN_YEAR) button.disabled = true;
            grid.appendChild(button);
        }

        clearButton.disabled = !selectedDate;
        status.replaceChildren();
        if (selectedDate) {
            const mark = document.createElement('span');
            mark.className = 'dob-calendar-status-mark';
            mark.setAttribute('aria-hidden', 'true');
            mark.textContent = '✓';
            status.append(mark, document.createTextNode(`Selected ${displayFormatter.format(selectedDate)}`));
        } else {
            status.textContent = 'Choose a date';
        }
    }

    function focusActiveDate() {
        grid.querySelector(`[data-date="${toISODate(activeDate)}"]`)?.focus({ preventScroll: true });
    }

    function positionCalendar() {
        if (calendar.hidden) return;
        const anchor = displayInput.getBoundingClientRect();
        const viewportHeight = document.documentElement.clientHeight;
        const viewportWidth = document.documentElement.clientWidth;
        const gap = 8;
        const gutter = 12;
        calendar.style.maxHeight = `${Math.max(180, viewportHeight - gutter * 2)}px`;
        calendar.style.left = `${Math.max(gutter, Math.min(anchor.left, viewportWidth - calendar.offsetWidth - gutter))}px`;

        const expectedHeight = Math.min(calendar.scrollHeight, viewportHeight - gutter * 2);
        const below = viewportHeight - anchor.bottom - gap - gutter;
        const above = anchor.top - gap - gutter;
        let top;
        if (below >= Math.min(expectedHeight, 300) || below >= above) {
            top = anchor.bottom + gap;
        } else {
            top = anchor.top - gap - expectedHeight;
        }
        top = Math.max(gutter, Math.min(top, viewportHeight - expectedHeight - gutter));
        calendar.style.top = `${top}px`;
    }

    function closeCalendar(returnFocus) {
        if (calendar.hidden || calendar.classList.contains('is-closing')) return;
        window.clearTimeout(closeTimer);
        displayInput.setAttribute('aria-expanded', 'false');
        calendar.classList.remove('is-opening');
        calendar.classList.add('is-closing');
        if (returnFocus) displayInput.focus({ preventScroll: true });
        closeTimer = window.setTimeout(() => {
            calendar.hidden = true;
            calendar.classList.remove('is-closing');
        }, window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 0 : 140);
    }

    function openCalendar() {
        window.clearTimeout(closeTimer);
        calendar.classList.remove('is-closing');
        if (calendar.hidden) {
            const current = parseISODateValue(valueInput.value);
            activeDate = current || defaultBirthDate();
            viewYear = activeDate.getFullYear();
            viewMonth = activeDate.getMonth();
        }
        renderCalendar();
        calendar.hidden = false;
        displayInput.setAttribute('aria-expanded', 'true');
        calendar.classList.remove('is-opening');
        void calendar.offsetWidth;
        calendar.classList.add('is-opening');
        positionCalendar();
        focusActiveDate();
    }

    function clampDate(date) {
        if (date > today) return new Date(today);
        if (date.getFullYear() < MIN_YEAR) return createDate(MIN_YEAR, 0, 1);
        return date;
    }

    function jumpTo(year, month) {
        const last = daysInMonth(year, month);
        activeDate = clampDate(createDate(year, month, Math.min(activeDate.getDate(), last)));
        viewYear = year;
        viewMonth = month;
        renderCalendar();
        positionCalendar();
    }
    monthSelect.addEventListener('change', () => jumpTo(viewYear, Number(monthSelect.value)));
    yearSelect.addEventListener('change', () => {
        let month = viewMonth;
        if (Number(yearSelect.value) === MAX_YEAR && month > today.getMonth()) month = today.getMonth();
        jumpTo(Number(yearSelect.value), month);
    });

    function moveToDate(date) {
        date = clampDate(date);
        activeDate = date;
        viewYear = date.getFullYear();
        viewMonth = date.getMonth();
        renderCalendar();
        positionCalendar();
        focusActiveDate();
    }

    function shiftMonth(amount) {
        let nextMonth = createDate(viewYear, viewMonth + amount, 1);
        if (nextMonth > today) nextMonth = createDate(today.getFullYear(), today.getMonth(), 1);
        if (nextMonth.getFullYear() < MIN_YEAR) nextMonth = createDate(MIN_YEAR, 0, 1);
        viewYear = nextMonth.getFullYear();
        viewMonth = nextMonth.getMonth();
        activeDate = clampDate(createDate(viewYear, viewMonth, Math.min(activeDate.getDate(), daysInMonth(viewYear, viewMonth))));
        renderCalendar();
        positionCalendar();
        focusActiveDate();
    }

    function updateSelectedDate(date) {
        selectedDate = date;
        valueInput.value = date ? toISODate(date) : '';
        displayInput.value = date ? displayFormatter.format(date) : '';
        valueInput.dispatchEvent(new Event('input', { bubbles: true }));
        valueInput.dispatchEvent(new Event('change', { bubbles: true }));
        displayInput.dispatchEvent(new Event('change', { bubbles: true }));
        renderCalendar();
    }

    displayInput.addEventListener('click', () => {
        if (calendar.hidden || calendar.classList.contains('is-closing')) openCalendar();
        else closeCalendar(false);
    });
    displayInput.addEventListener('keydown', event => {
        if (event.key === 'ArrowDown' || event.key === 'Enter' || event.key === ' ') {
            event.preventDefault();
            openCalendar();
        } else if (event.key === 'Escape') {
            event.preventDefault();
            closeCalendar(true);
        }
    });
    calendar.addEventListener('click', event => {
        const button = event.target.closest('button');
        if (!button || !calendar.contains(button) || button.disabled) return;
        if (button.dataset.calendarAction === 'previous') shiftMonth(-1);
        else if (button.dataset.calendarAction === 'next') shiftMonth(1);
        else if (button.dataset.calendarAction === 'clear') {
            updateSelectedDate(null);
            focusActiveDate();
        } else if (button.dataset.date) {
            const date = parseISODateValue(button.dataset.date);
            if (date) {
                activeDate = date;
                updateSelectedDate(date);
                closeCalendar(true);
            }
        }
    });
    calendar.addEventListener('keydown', event => {
        if (event.key === 'Escape') {
            event.preventDefault();
            event.stopPropagation();
            closeCalendar(true);
            return;
        }
        const dayButton = event.target.closest('[data-date]');
        if (!dayButton) return;
        const current = parseISODateValue(dayButton.dataset.date);
        if (!current) return;
        let nextDate = null;
        if (event.key === 'ArrowLeft') nextDate = createDate(current.getFullYear(), current.getMonth(), current.getDate() - 1);
        else if (event.key === 'ArrowRight') nextDate = createDate(current.getFullYear(), current.getMonth(), current.getDate() + 1);
        else if (event.key === 'ArrowUp') nextDate = createDate(current.getFullYear(), current.getMonth(), current.getDate() - 7);
        else if (event.key === 'ArrowDown') nextDate = createDate(current.getFullYear(), current.getMonth(), current.getDate() + 7);
        else if (event.key === 'Home') nextDate = createDate(current.getFullYear(), current.getMonth(), current.getDate() - current.getDay());
        else if (event.key === 'End') nextDate = createDate(current.getFullYear(), current.getMonth(), current.getDate() + 6 - current.getDay());
        else if (event.key === 'PageUp') {
            event.preventDefault();
            shiftMonth(event.shiftKey ? -12 : -1);
        } else if (event.key === 'PageDown') {
            event.preventDefault();
            shiftMonth(event.shiftKey ? 12 : 1);
        }
        if (nextDate) {
            event.preventDefault();
            moveToDate(nextDate);
        }
    });
    document.addEventListener('pointerdown', event => {
        if (!calendar.hidden && !calendar.contains(event.target) && event.target !== displayInput) closeCalendar(false);
    });
    document.addEventListener('focusin', event => {
        if (!calendar.hidden && !calendar.classList.contains('is-closing')
            && !calendar.contains(event.target) && event.target !== displayInput) closeCalendar(false);
    });
    window.addEventListener('resize', positionCalendar);
    window.addEventListener('scroll', positionCalendar, true);
    closeDOBPicker = closeCalendar;
}

function setBtnLoading(id, loading, label) {
    const b = document.getElementById(id);
    if (!b) return;
    b.disabled = loading;
    b.innerHTML = loading
        ? `<span class="spinner"></span> Please wait…`
        : label;
}

async function apiPost(path, formData) {
    let res;
    try {
        res = await fetch(API + path, { method: 'POST', body: formData });
    } catch (_) {
        throw new Error("Can't reach Finace right now. Check your connection and try again.");
    }
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
        const detail = typeof data.detail === 'string' ? data.detail
            : res.status === 429 ? 'Too many attempts. Please wait a few minutes and try again.'
            : res.status >= 500 ? 'The server had a problem. Please try again shortly.'
            : 'Request failed. Please check your details and try again.';
        throw new Error(detail);
    }
    return data;
}

// One request at a time per form: auto-submit on the last OTP digit,
// Enter and button clicks could otherwise fire the same call twice.
const inFlight = new Set();
function once(key, run) {
    if (inFlight.has(key)) return;
    inFlight.add(key);
    Promise.resolve().then(run).finally(() => inFlight.delete(key));
}

/* ── SECTION SWITCHING ── */
function showSection(id) {
    if (id !== 'section-register' && closeDOBPicker) closeDOBPicker(false);
    document.querySelectorAll('.form-section').forEach(s => s.classList.remove('visible'));
    const s = document.getElementById(id);
    if (s) { s.classList.add('visible'); s.classList.add('slide-in'); setTimeout(() => s.classList.remove('slide-in'), 400); }
    // hide tabs for sub-flows
    const tabs = document.getElementById('tabs');
    const showTabs = ['section-login', 'section-register'].includes(id);
    tabs.style.display = showTabs ? 'flex' : 'none';
}

function switchTab(tab) {
    document.getElementById('tab-login').classList.toggle('active', tab === 'login');
    document.getElementById('tab-register').classList.toggle('active', tab === 'register');
    showSection(tab === 'login' ? 'section-login' : 'section-register');
    ['login-err', 'login-ok', 'reg-err'].forEach(hideMsg);
}

function showForgot() { showSection('section-forgot-email'); hideMsg('fp-email-err'); hideMsg('fp-email-ok'); }
function showLogin() { switchTab('login'); }

/* ── LOGIN ── */
function doLogin() {
    const email = document.getElementById('li-email').value.trim();
    const pass = document.getElementById('li-pass').value;
    hideMsg('login-err'); hideMsg('login-ok');
    if (!email || !pass) { showMsg('login-err', 'Please fill in all fields.'); return; }
    if (askAboutSlip(document.getElementById('li-email'), 'login-err', () => once('login', doLogin))) return;
    setBtnLoading('li-btn', true, 'Sign In');

    const fd = new FormData();
    fd.append('email', email);
    fd.append('password', pass);

    return apiPost('/login', fd)
        .then(data => {
            if (data.two_factor_required) { setBtnLoading('li-btn', false, 'Sign In'); startTwoFactor(data.challenge, false); return; }
            const user = storeSession(data, data.profile);
            showMsg('login-ok', '✓ Welcome back, ' + user.name + '! Redirecting…', 'ok');
            setTimeout(() => redirectToApp(), 1200);
        })
        .catch(err => {
            setBtnLoading('li-btn', false, 'Sign In');
            showMsg('login-err', err.message);
        });
}

/* ── REGISTER ── */
function doRegister() {
    const name = document.getElementById('reg-name').value.trim();
    const email = document.getElementById('reg-email').value.trim();
    const dob = document.getElementById('reg-dob').value;
    const pass = document.getElementById('reg-pass').value;
    hideMsg('reg-err');
    if (!name || !email || !dob || !pass) { showMsg('reg-err', 'Please fill in all fields.'); return; }
    if (!parseISODateValue(dob)) { showMsg('reg-err', 'Please choose a valid date of birth.'); return; }
    if (pass.length < 8) { showMsg('reg-err', 'Password must be at least 8 characters.'); return; }
    if (!document.getElementById('reg-consent').checked) { showMsg('reg-err', 'Please agree to the privacy notice to create your account.'); return; }
    if (askAboutSlip(document.getElementById('reg-email'), 'reg-err', doRegister)) return;
    setBtnLoading('reg-btn', true, 'Create Account & Verify Email');

    const fd = new FormData();
    fd.append('full_name', name);
    fd.append('email', email);
    fd.append('dob', dob);
    fd.append('password', pass);
    fd.append('consent', 'on');
    const ref = inviteCode();
    if (ref) fd.append('ref', ref);

    window.finaceSecurity.humanToken()
        .then(token => { if (token) fd.append('cf_turnstile_response', token); return apiPost('/register', fd); },
              () => { throw new Error('Please complete the quick check to create your account.'); })
        .then(() => {
            regPendingEmail = email;
            regPendingName = name;
            sayCodeIsComing('otp-reg-sub', 'A 6-digit code is on its way to', email);
            hideMsg('otp-reg-ok'); hideMsg('otp-reg-err');
            startResendWait('otp-reg-resend');
            showSection('section-otp-reg');
            setupOTPInputs('r', 6, () => once('verify-reg', doVerifyRegOTP));
            setTimeout(() => document.getElementById('rotp0').focus(), 100);
        })
        .catch(err => {
            setBtnLoading('reg-btn', false, 'Create Account & Verify Email');
            showMsg('reg-err', err.message);
        });
}

function doVerifyRegOTP() {
    const otp = getOTP('r');
    hideMsg('otp-reg-err');
    if (otp.length < 6) { showMsg('otp-reg-err', 'Please enter all 6 digits.'); return; }
    setBtnLoading('otp-reg-btn', true, 'Verify & Continue →');

    const fd = new FormData();
    fd.append('email', regPendingEmail);
    fd.append('otp', otp);

    return apiPost('/verify-otp', fd)
        .then(data => {
            const user = storeSession(data, {});
            showSuccess('🎉', 'Account Verified!', 'Your account is all set. Redirecting you to the app…');
            setTimeout(() => redirectToApp(true), 2000);
        })
        .catch(err => {
            setBtnLoading('otp-reg-btn', false, 'Verify & Continue →');
            showMsg('otp-reg-err', err.message);
        });
}

function resendRegOTP() {
    const fd = new FormData();
    fd.append('email', regPendingEmail);
    hideMsg('otp-reg-ok'); hideMsg('otp-reg-err');
    startResendWait('otp-reg-resend');
    apiPost('/resend-otp', fd)
        .then(() => showMsg('otp-reg-ok', 'A new code is on its way. Use the newest one; older codes stop working.', 'ok'))
        .catch(err => showMsg('otp-reg-err', err.message));
}

/* ── FORGOT PASSWORD ── */
function sendForgotOTP(resend = false) {
    const emailInput = document.getElementById('fp-email');
    const email = resend ? fpEmail : (emailInput ? emailInput.value.trim() : fpEmail);
    hideMsg('fp-email-err'); hideMsg('fp-email-ok');
    hideMsg('fp-otp-err'); hideMsg('fp-otp-ok');

    if (!email) { showMsg('fp-email-err', 'Please enter your registered email.'); return; }
    if (!resend && askAboutSlip(emailInput, 'fp-email-err', () => sendForgotOTP())) return;
    if (resend) startResendWait('fp-resend');
    if (!resend) setBtnLoading('fp-email-btn', true, 'Send OTP →');

    const fd = new FormData();
    fd.append('email', email);

    window.finaceSecurity.humanToken()
        .then(token => { if (token) fd.append('cf_turnstile_response', token); return apiPost('/forgot-password', fd); },
              () => { throw new Error('Please complete the quick check to get a code.'); })
        .then(() => {
            fpEmail = email;
            if (!resend) {
                sayCodeIsComing('fp-otp-sub', 'If this address has a Finace account, a 6-digit code is on its way to', email);
                startResendWait('fp-resend');
                showSection('section-forgot-otp');
                setupOTPInputs('f', 6, () => once('verify-forgot', verifyForgotOTP));
                setTimeout(() => document.getElementById('fotp0').focus(), 100);
            } else {
                showMsg('fp-otp-ok', 'If that address has an account, a new code is on its way. Use the newest one; older codes stop working.', 'ok');
            }
        })
        .catch(err => {
            if (!resend) {
                setBtnLoading('fp-email-btn', false, 'Send OTP →');
                showMsg('fp-email-err', err.message);
            } else {
                showMsg('fp-otp-err', err.message);
            }
        })
        .finally(() => {
            if (!resend) setBtnLoading('fp-email-btn', false, 'Send OTP →');
        });
}

function verifyForgotOTP() {
    const otp = getOTP('f');
    hideMsg('fp-otp-err');
    if (otp.length < 6) { showMsg('fp-otp-err', 'Please enter all 6 digits.'); return; }
    setBtnLoading('fp-otp-btn', true, 'Verify OTP →');

    const fd = new FormData();
    fd.append('email', fpEmail);
    fd.append('otp', otp);

    return apiPost('/verify-forgot-otp', fd)
        .then(data => {
            fpToken = data.token || '';
            setBtnLoading('fp-otp-btn', false, 'Verify OTP →');
            showSection('section-forgot-newpass');
            setTimeout(() => document.getElementById('fp-new-pass').focus(), 100);
        })
        .catch(err => {
            setBtnLoading('fp-otp-btn', false, 'Verify OTP →');
            showMsg('fp-otp-err', err.message);
        });
}

function resetPassword() {
    const np = document.getElementById('fp-new-pass').value;
    const cp = document.getElementById('fp-confirm-pass').value;
    hideMsg('fp-pass-err');
    if (!np || np.length < 8) { showMsg('fp-pass-err', 'Password must be at least 8 characters.'); return; }
    if (np !== cp) { showMsg('fp-pass-err', 'Passwords do not match.'); return; }
    setBtnLoading('fp-pass-btn', true, 'Set New Password →');

    const fd = new FormData();
    fd.append('email', fpEmail);
    fd.append('new_password', np);
    if (fpToken) fd.append('token', fpToken);

    apiPost('/reset-password', fd)
        .then(() => {
            setBtnLoading('fp-pass-btn', false, 'Set New Password →');
            showSuccess('🔑', 'Password Reset!', 'Your password has been updated. Please sign in with your new password.');
            setTimeout(() => { switchTab('login'); document.getElementById('li-email').value = fpEmail; }, 2800);
        })
        .catch(err => {
            setBtnLoading('fp-pass-btn', false, 'Set New Password →');
            showMsg('fp-pass-err', err.message);
        });
}

function showSuccess(icon, title, sub) {
    document.getElementById('success-icon').textContent = icon;
    document.getElementById('success-title').textContent = title;
    document.getElementById('success-sub').textContent = sub;
    showSection('section-success');
}

/* ── INVITE LINKS (auth.html?ref=CODE) ── */
function inviteCode() {
    try { return sessionStorage.getItem('finace_ref') || ''; } catch (_) { return ''; }
}
function initInvite() {
    const raw = new URLSearchParams(location.search).get('ref') || '';
    const code = raw.trim().toUpperCase();
    if (/^[A-Z0-9]{6,12}$/.test(code)) {
        try { sessionStorage.setItem('finace_ref', code); } catch (_) { }
        history.replaceState(null, '', location.pathname);
    }
    if (!inviteCode()) return;
    const box = document.getElementById('auth-box');
    if (box && !box.classList.contains('is-expanded')) document.getElementById('reveal-toggle')?.click();
    switchTab('register');
    showMsg('reg-invite', '🎁 A friend invited you. Create your account and you both get a ❄️ streak freeze, and you start with a savings challenge.', 'ok');
}

function storeSession(data, profile) {
    const fullName = data.user.full_name || '';
    const user = {
        id: data.user.id,
        name: fullName.split(' ')[0],
        fullName: fullName,
        email: data.user.email,
        initials: fullName.split(' ').filter(Boolean).map(w => w[0]).join('').toUpperCase().slice(0, 2),
        profile: profile || {},
        dob: data.user.dob,
        created_at: data.user.created_at,
        auth_provider: data.user.auth_provider || 'password'
    };
    if (window.finaceAuth) window.finaceAuth.setUser(user);
    else try { localStorage.setItem('ft_user', JSON.stringify(user)); } catch (_) { }
    return user;
}

/* ── GOOGLE SIGN-IN ──
   The button is always shown. With FIN_AI_GOOGLE_CLIENT_ID set on the API,
   Google's own button replaces it (needed for a verified ID token).
   Without it, the button explains that Google sign-in isn't set up. */
function googleMessageTarget() {
    return document.getElementById('section-register').classList.contains('visible') ? 'reg-err' : 'login-err';
}

function initGoogleSignIn() {
    const slots = [...document.querySelectorAll('[data-google-slot]')];
    slots.forEach(slot => slot.querySelector('[data-google-fallback]').addEventListener('click', () => {
        const target = googleMessageTarget();
        hideMsg('login-ok');
        showMsg(target, "Google sign-in isn't switched on yet. Please use your email for now.");
        console.info('[Finace] Set FIN_AI_GOOGLE_CLIENT_ID in backend/.env to enable Google sign-in (see README).');
    }));
    fetch(API + '/auth/config').then(r => r.ok ? r.json() : null).then(cfg => {
        const clientId = cfg && cfg.google_client_id;
        if (!clientId) return;
        const script = document.createElement('script');
        script.src = 'https://accounts.google.com/gsi/client';
        script.async = true;
        script.onload = () => {
            if (!window.google || !google.accounts || !google.accounts.id) return;
            google.accounts.id.initialize({ client_id: clientId, callback: onGoogleCredential, ux_mode: 'popup' });
            renderGoogleButtons();
            new MutationObserver(renderGoogleButtons)
                .observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme'] });
        };
        document.head.appendChild(script);
    }).catch(() => { });
}

function renderGoogleButtons() {
    const dark = document.documentElement.getAttribute('data-theme') !== 'light';
    document.querySelectorAll('[data-google-slot]').forEach(slot => {
        const mount = slot.querySelector('.google-gis');
        const width = Math.round(Math.min(400, Math.max(200, slot.clientWidth || 320)));
        mount.textContent = '';
        google.accounts.id.renderButton(mount, {
            theme: dark ? 'filled_black' : 'outline', size: 'large', shape: 'pill',
            text: slot.dataset.googleSlot === 'register' ? 'signup_with' : 'continue_with',
            logo_alignment: 'center', width
        });
        mount.hidden = false;
        slot.querySelector('[data-google-fallback]').hidden = true;
    });
}

function onGoogleCredential(resp) {
    const target = googleMessageTarget();
    hideMsg('login-err'); hideMsg('reg-err'); hideMsg('login-ok');
    if (!resp || !resp.credential) return;
    fetch(API + '/auth/google', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ credential: resp.credential, ref: inviteCode() })
    }).then(async res => {
        const data = await res.json().catch(() => ({}));
        if (!res.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'Google sign-in failed. Please try again.');
        if (data.two_factor_required) { startTwoFactor(data.challenge, false); return; }
        const user = storeSession(data, data.profile);
        showMsg('login-ok', '✓ Welcome, ' + user.name + '! Redirecting…', 'ok');
        setTimeout(() => redirectToApp(!!data.is_new), 900);
    }).catch(err => showMsg(target, err.message));
}

/* ── PASSKEY: fingerprint, face or PIN of this device ── */
function initPasskey() {
    if (!window.finacePasskey || !window.finacePasskey.supported()) return;
    document.getElementById('passkey-btn').hidden = false;
}
function doPasskey() {
    hideMsg('login-err'); hideMsg('login-ok');
    return window.finacePasskey.signIn().then(data => {
        const user = storeSession(data, data.profile);
        showMsg('login-ok', '✓ Welcome back, ' + user.name + '! Redirecting…', 'ok');
        setTimeout(() => redirectToApp(), 700);
    }).catch(err => { if (!err.cancelled) showMsg('login-err', err.message); });
}

/* ── TWO-FACTOR STEP ── */
let tfaChallenge = '';
function startTwoFactor(challenge) {
    tfaChallenge = challenge;
    hideMsg('tfa-login-err'); hideMsg('tfa-login-ok');
    document.getElementById('tfa-recovery-field').hidden = true;
    document.getElementById('tfa-boxes').hidden = false;
    document.getElementById('tfa-toggle').textContent = 'Lost your phone? Use a recovery code';
    showSection('section-2fa');
    setupOTPInputs('t', 6, () => once('verify-2fa', doVerifyTwoFactor));
    setTimeout(() => document.getElementById('totp0').focus(), 100);
}
function toggleRecovery() {
    const field = document.getElementById('tfa-recovery-field');
    const useRecovery = field.hidden;
    field.hidden = !useRecovery;
    document.getElementById('tfa-boxes').hidden = useRecovery;
    document.getElementById('tfa-toggle').textContent = useRecovery ? 'Use the app code instead' : 'Lost your phone? Use a recovery code';
    setTimeout(() => document.getElementById(useRecovery ? 'tfa-recovery' : 'totp0').focus(), 50);
}
function doVerifyTwoFactor() {
    const recovery = !document.getElementById('tfa-recovery-field').hidden;
    const code = recovery ? document.getElementById('tfa-recovery').value.trim() : getOTP('t');
    hideMsg('tfa-login-err');
    if (!recovery && code.length < 6) { showMsg('tfa-login-err', 'Please enter all 6 digits.'); return; }
    if (recovery && code.length < 8) { showMsg('tfa-login-err', 'Recovery codes look like ab12-cd34.'); return; }
    setBtnLoading('tfa-btn', true, 'Verify & sign in');
    return fetch(API + '/auth/2fa/verify', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ challenge: tfaChallenge, code })
    }).then(async res => {
        const data = await res.json().catch(() => ({}));
        if (!res.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'That code did not work. Try again.');
        const user = storeSession(data, data.profile);
        showMsg('tfa-login-ok', '✓ Welcome back, ' + user.name + '! Redirecting…', 'ok');
        setTimeout(() => redirectToApp(), 800);
    }).catch(err => {
        setBtnLoading('tfa-btn', false, 'Verify & sign in');
        showMsg('tfa-login-err', err.message);
        if (/expired/i.test(err.message)) setTimeout(() => switchTab('login'), 1600);
    });
}

function redirectToApp(isNewUser = false) {
    const go = () => { window.location.href = isNewUser ? 'Home.html?onboard=1' : 'Home.html'; };
    // Bring the account's language to this device before showing the app.
    fetch(API + '/prefs').then(r => r.ok ? r.json() : null).then(p => {
        if (p && p.language) { try { localStorage.setItem('finace_lang', p.language); } catch (_) { } }
    }).catch(() => { }).finally(go);
    return;
}

function setupAuthReveal() {
    const box = document.getElementById('auth-box');
    const content = document.getElementById('auth-content');
    const toggle = document.getElementById('reveal-toggle');
    const toggleLabel = toggle.querySelector('.reveal-toggle-label');
    const pointerGlow = document.getElementById('pointer-glow');
    const listeners = new AbortController();
    const openDistance = 175;
    const closeDistance = 285;
    let expanded = false;
    let pinned = false;
    let closeTimer = 0;
    let focusTimer = 0;
    let animationFrame = 0;
    let targetX = window.innerWidth / 2;
    let targetY = window.innerHeight / 2;
    let currentX = targetX;
    let currentY = targetY;

    function updateToggleLabel() {
        toggleLabel.textContent = !expanded
            ? 'Open sign in'
            : pinned ? 'Close sign-in panel' : 'Keep panel open';
    }

    function setExpanded(next) {
        if (expanded === next) return;
        expanded = next;
        content.classList.remove('is-scroll-ready');
        box.classList.toggle('is-expanded', expanded);
        toggle.setAttribute('aria-expanded', String(expanded));
        content.setAttribute('aria-hidden', String(!expanded));
        content.inert = !expanded;
        updateToggleLabel();
    }

    content.addEventListener('transitionend', event => {
        if (event.target === content && event.propertyName === 'grid-template-rows') {
            content.classList.toggle('is-scroll-ready', expanded);
        }
    }, { signal: listeners.signal });

    function hasActiveSelection() {
        const selection = window.getSelection();
        return !!selection && !selection.isCollapsed;
    }

    function distanceToBox(x, y) {
        const rect = box.getBoundingClientRect();
        const dx = Math.max(rect.left - x, 0, x - rect.right);
        const dy = Math.max(rect.top - y, 0, y - rect.bottom);
        return Math.hypot(dx, dy);
    }

    function interactionKeepsOpen() {
        return pinned || box.contains(document.activeElement) || hasActiveSelection();
    }

    function clearCloseTimer() {
        window.clearTimeout(closeTimer);
        closeTimer = 0;
    }

    function scheduleClose(force = false) {
        clearCloseTimer();
        if (interactionKeepsOpen()) return;
        closeTimer = window.setTimeout(() => {
            closeTimer = 0;
            if (expanded && !interactionKeepsOpen() &&
                (force || distanceToBox(targetX, targetY) >= closeDistance)) {
                setExpanded(false);
            }
        }, 180);
    }

    function drawPointer() {
        animationFrame = 0;
        currentX += (targetX - currentX) * 0.16;
        currentY += (targetY - currentY) * 0.16;
        pointerGlow.style.transform = `translate3d(${currentX}px, ${currentY}px, 0)`;

        if (Math.abs(targetX - currentX) > 0.5 || Math.abs(targetY - currentY) > 0.5) {
            animationFrame = window.requestAnimationFrame(drawPointer);
        }
    }

    function handlePointerMove(event) {
        if (event.pointerType === 'touch') return;

        targetX = event.clientX;
        targetY = event.clientY;
        pointerGlow.classList.add('is-visible');

        if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
            currentX = targetX;
            currentY = targetY;
            pointerGlow.style.transform = `translate3d(${currentX}px, ${currentY}px, 0)`;
        } else if (!animationFrame) {
            animationFrame = window.requestAnimationFrame(drawPointer);
        }

        if (!expanded && toggle.contains(event.target)) return;

        const distance = distanceToBox(targetX, targetY);
        if (distance <= openDistance) {
            clearCloseTimer();
            if (!pinned && !expanded) setExpanded(true);
        } else if (distance >= closeDistance && expanded) {
            scheduleClose();
        } else {
            clearCloseTimer();
        }
    }

    function handlePointerOut(event) {
        if (!event.relatedTarget) {
            targetX = event.clientX;
            targetY = event.clientY;
            pointerGlow.classList.remove('is-visible');
            scheduleClose(true);
        }
    }

    function handleViewportResize() {
        if (!pointerGlow.classList.contains('is-visible')) return;
        targetX = Math.min(Math.max(targetX, 0), Math.max(window.innerWidth - 1, 0));
        targetY = Math.min(Math.max(targetY, 0), Math.max(window.innerHeight - 1, 0));
        if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
            currentX = targetX;
            currentY = targetY;
            pointerGlow.style.transform = `translate3d(${currentX}px, ${currentY}px, 0)`;
        } else if (!animationFrame) {
            animationFrame = window.requestAnimationFrame(drawPointer);
        }
    }

    function handleFocusIn(event) {
        if (!box.contains(event.target)) return;
        clearCloseTimer();
        if (!expanded) setExpanded(true);
        else {
            pinned = true;
            updateToggleLabel();
        }
    }

    function handleFocusOut() {
        window.clearTimeout(focusTimer);
        focusTimer = window.setTimeout(() => {
            if (!box.contains(document.activeElement)) {
                pinned = false;
                scheduleClose();
            }
        }, 0);
    }

    function handleSelectionChange() {
        if (hasActiveSelection()) {
            clearCloseTimer();
        } else if (expanded && !box.contains(document.activeElement)) {
            scheduleClose();
        }
    }

    toggle.addEventListener('click', () => {
        if (expanded && pinned) {
            pinned = false;
            setExpanded(false);
            return;
        }
        pinned = true;
        clearCloseTimer();
        if (!expanded) setExpanded(true);
        else updateToggleLabel();
    }, { signal: listeners.signal });
    window.addEventListener('pointermove', handlePointerMove, {
        passive: true,
        signal: listeners.signal
    });
    window.addEventListener('pointerout', handlePointerOut, { signal: listeners.signal });
    window.addEventListener('resize', handleViewportResize, { signal: listeners.signal });
    window.addEventListener('blur', scheduleClose, { signal: listeners.signal });
    box.addEventListener('focusin', handleFocusIn, { signal: listeners.signal });
    box.addEventListener('focusout', handleFocusOut, { signal: listeners.signal });
    document.addEventListener('selectionchange', handleSelectionChange, { signal: listeners.signal });

    return function cleanupAuthReveal() {
        listeners.abort();
        clearCloseTimer();
        window.clearTimeout(focusTimer);
        if (animationFrame) window.cancelAnimationFrame(animationFrame);
    };
}

const cleanupAuthReveal = setupAuthReveal();
window.addEventListener('pagehide', cleanupAuthReveal, { once: true });

/* ── OTP HELPERS ── */
function getOTP(prefix) {
    return [0, 1, 2, 3, 4, 5].map(i => document.getElementById(prefix + 'otp' + i)?.value || '').join('');
}

const otpHandlers = {};
function setupOTPInputs(prefix, count, onComplete) {
    otpHandlers[prefix] = onComplete;
    const complete = () => otpHandlers[prefix] && otpHandlers[prefix]();
    for (let i = 0; i < count; i++) {
        const el = document.getElementById(prefix + 'otp' + i);
        if (!el) continue;
        el.value = '';
        el.classList.remove('filled');
        if (el.dataset.otpWired === '1') continue;
        el.dataset.otpWired = '1';

        el.addEventListener('input', () => {
            el.value = el.value.replace(/[^0-9]/g, '');
            el.classList.toggle('filled', el.value.length > 0);
            if (el.value && i < count - 1) {
                document.getElementById(prefix + 'otp' + (i + 1))?.focus();
            }
            // Auto-submit when last digit entered
            if (i === count - 1 && el.value) {
                setTimeout(complete, 200);
            }
        });

        el.addEventListener('keydown', e => {
            if (e.key === 'Backspace' && !el.value && i > 0) {
                document.getElementById(prefix + 'otp' + (i - 1))?.focus();
            }
        });

        el.addEventListener('paste', e => {
            e.preventDefault();
            const paste = (e.clipboardData || window.clipboardData).getData('text').replace(/\D/g, '');
            for (let j = 0; j < count && j < paste.length; j++) {
                const box = document.getElementById(prefix + 'otp' + j);
                if (box) { box.value = paste[j]; box.classList.add('filled'); }
            }
            const lastFilled = Math.min(paste.length, count) - 1;
            document.getElementById(prefix + 'otp' + lastFilled)?.focus();
            if (paste.length >= count) setTimeout(complete, 200);
        });
    }
}

/* ── ENTER KEY ── goes to the next box; on the last one it sends the form. */
function nextField(section, current) {
    if (current.matches('.otp-box')) return null; // the code boxes move on by themselves
    const fields = [...section.querySelectorAll('input:not([type="hidden"])')].filter(el => !el.disabled && el.offsetParent);
    const next = fields[fields.indexOf(current) + 1] || null;
    return next && next.type === 'checkbox' && next.checked ? null : next; // already agreed
}
document.addEventListener('keydown', e => {
    if (e.key !== 'Enter' || e.defaultPrevented) return;
    const visible = document.querySelector('.form-section.visible');
    if (!visible || !visible.contains(e.target) || e.target.closest('button, a')) return;
    // Without this, the same key press would also "click" whatever gets the focus next.
    e.preventDefault();
    const next = e.target.matches('input') ? nextField(visible, e.target) : null;
    if (next) { next.focus(); return; }
    const id = visible.id;
    if (id === 'section-login') once('login', doLogin);
    else if (id === 'section-register') doRegister();
    else if (id === 'section-otp-reg') once('verify-reg', doVerifyRegOTP);
    else if (id === 'section-2fa') once('verify-2fa', doVerifyTwoFactor);
    else if (id === 'section-forgot-email') sendForgotOTP();
    else if (id === 'section-forgot-otp') once('verify-forgot', verifyForgotOTP);
    else if (id === 'section-forgot-newpass') resetPassword();
});

initDateOfBirthPicker();
initGoogleSignIn(); initPasskey();
initInvite();

/* ── CHECK EXISTING SESSION ── */
try {
    const params = new URLSearchParams(location.search);
    if (params.get('expired') === '1') {
        showMsg('login-err', 'Your session has expired. Please sign in again.');
        history.replaceState(null, '', location.pathname);
    }
    const u = JSON.parse(localStorage.getItem('ft_user') || 'null');
    // Signed in already (cookie session still valid)? Go straight in.
    if (u && u.id && window.finaceAuth) {
        window.finaceAuth.checkSession().then(data => {
            if (data && data.user && String(data.user.id) === String(u.id)) redirectToApp();
        });
    }
} catch (_) { }

// What the page's data-on-* attributes may call.
FinaceActions.expose({ doPasskey,
  doLogin, doRegister, doVerifyRegOTP, doVerifyTwoFactor, once, redirectToApp, resendRegOTP,
  resetPassword, sendForgotOTP, showForgot, showLogin, switchTab, toggleRecovery, verifyForgotOTP
});

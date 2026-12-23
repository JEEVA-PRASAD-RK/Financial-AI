// profile.js — moved out of profile.html so it can be edited, linted and cached on its own.
// Loaded from the same place in the page as before (end of <body>), so globals and
// the data-on-* actions (finace-actions.js) keep working.
    const API = window.FINACE_API_BASE || 'http://127.0.0.1:8000';
    const esc = value => window.finaceUI ? window.finaceUI.escapeHtml(value) : String(value ?? '');
    let currentUser = null;
    let obAnswers = {};
    let pendingRegistration = null;

    // Modal functions
    function openLoginModal() { document.getElementById('login-modal').classList.add('open'); }
    function closeLoginModal() { document.getElementById('login-modal').classList.remove('open'); }
    function openRegisterModal() { document.getElementById('register-modal').classList.add('open'); }
    function closeRegisterModal() { document.getElementById('register-modal').classList.remove('open'); }
    function openOtpModal() { document.getElementById('otp-modal').classList.add('open'); }
    function closeOtpModal() { document.getElementById('otp-modal').classList.remove('open'); }

    function switchToRegister() { closeLoginModal(); openRegisterModal(); }
    function switchToLogin() { closeRegisterModal(); openLoginModal(); }

    function showAuthErr(modalId, msg) {
      const errDiv = document.getElementById(modalId);
      if (errDiv) { errDiv.textContent = msg; errDiv.style.display = 'block'; setTimeout(() => errDiv.style.display = 'none', 3000); }
    }

    function showToast(icon, msg) {
      const toast = document.getElementById('toast');
      document.getElementById('toast-icon').textContent = icon;
      document.getElementById('toast-text').textContent = msg;
      toast.classList.add('show');
      setTimeout(() => toast.classList.remove('show'), 3200);
    }

    async function doLogin() {
      const email = document.getElementById('login-email')?.value.trim();
      const password = document.getElementById('login-password')?.value;
      if (!email || !password) { showAuthErr('login-err', 'Please fill in all fields.'); return; }

      const btn = document.querySelector('#login-modal .auth-submit');
      btn.disabled = true; btn.textContent = 'Please wait...';

      try {
        const fd = new FormData(); fd.append('email', email); fd.append('password', password);
        const res = await fetch(API + '/login', { method: 'POST', body: fd });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || 'Login failed');

        currentUser = {
          id: data.user.id,
          name: data.user.full_name.split(' ')[0],
          fullName: data.user.full_name,
          email: data.user.email,
          initials: data.user.full_name.split(' ').map(w => w[0]).join('').toUpperCase().slice(0, 2),
          profile: data.profile || {},
          dob: data.user.dob,
          created_at: data.user.created_at
        };

        window.finaceAuth.setUser(currentUser);
        closeLoginModal();
        showToast('👋', `Welcome back, ${currentUser.name}!`);
        setTimeout(() => window.location.reload(), 1000);
      } catch (err) { showAuthErr('login-err', err.message); }
      finally { btn.disabled = false; btn.textContent = 'Sign In'; }
    }

    async function doRegister() {
      const name = document.getElementById('reg-name')?.value.trim();
      const email = document.getElementById('reg-email')?.value.trim();
      const dob = document.getElementById('reg-dob')?.value;
      const pass = document.getElementById('reg-password')?.value;

      if (!name || !email || !dob || !pass) { showAuthErr('register-err', 'Please fill in all fields.'); return; }
      if (pass.length < 8) { showAuthErr('register-err', 'Password must be at least 8 characters.'); return; }

      const btn = document.querySelector('#register-modal .auth-submit');
      btn.disabled = true; btn.textContent = 'Please wait...';

      try {
        const fd = new FormData(); fd.append('full_name', name); fd.append('email', email); fd.append('dob', dob); fd.append('password', pass);
        const res = await fetch(API + '/register', { method: 'POST', body: fd });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || 'Registration failed');

        pendingRegistration = { name, email };
        closeRegisterModal();
        document.getElementById('otp-email').textContent = email;
        openOtpModal();
      } catch (err) { showAuthErr('register-err', err.message); }
      finally { btn.disabled = false; btn.textContent = 'Create Account'; }
    }

    async function verifyOtp() {
      const otp = document.getElementById('otp-code')?.value.trim();
      if (!otp || otp.length < 6) { showAuthErr('otp-err', 'Please enter the 6-digit OTP.'); return; }
      if (!pendingRegistration) { showAuthErr('otp-err', 'Session expired. Please register again.'); return; }

      const btn = document.querySelector('#otp-modal .auth-submit');
      btn.disabled = true; btn.textContent = 'Verifying...';

      try {
        const fd = new FormData(); fd.append('email', pendingRegistration.email); fd.append('otp', otp);
        const res = await fetch(API + '/verify-otp', { method: 'POST', body: fd });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || 'Verification failed');

        currentUser = {
          id: data.user.id,
          name: data.user.full_name.split(' ')[0],
          fullName: data.user.full_name,
          email: data.user.email,
          initials: data.user.full_name.split(' ').map(w => w[0]).join('').toUpperCase().slice(0, 2),
          profile: {},
          dob: data.user.dob,
          created_at: data.user.created_at
        };

        window.finaceAuth.setUser(currentUser);
        closeOtpModal();
        showToast('🎉', 'Account verified! Welcome to Finace!');
        setTimeout(() => window.location.reload(), 1000);
      } catch (err) { showAuthErr('otp-err', err.message); }
      finally { btn.disabled = false; btn.textContent = 'Verify & Continue →'; }
    }

    async function resendOtp() {
      if (!pendingRegistration) { showAuthErr('otp-err', 'Session expired. Please register again.'); return; }
      try {
        const fd = new FormData(); fd.append('email', pendingRegistration.email);
        await fetch(API + '/resend-otp', { method: 'POST', body: fd });
        showToast('📬', 'New OTP sent to your email!');
      } catch (err) { showAuthErr('otp-err', 'Failed to resend OTP.'); }
    }

    function checkLoginStatus() {
      try {
        const user = window.finaceAuth.getUser();
        if (user && user.id) return user;
      } catch (e) { console.error('Error checking login status:', e); }
      return null;
    }

    async function loadUser() {
      currentUser = checkLoginStatus();
      try {
        const ob = sessionStorage.getItem('ft_ob') || localStorage.getItem('ft_ob');
        if (ob && ob !== 'null') obAnswers = JSON.parse(ob);
      } catch (e) { }

      if (currentUser && currentUser.id) {
        // Fetch fresh profile from backend every time
        try {
          const res = await fetch(API + '/get-profile?user_id=' + currentUser.id);
          if (res.ok) {
            const data = await res.json();
            // Merge fresh user data
            if (data.user) {
              currentUser.dob = data.user.dob;
              currentUser.created_at = data.user.created_at;
              currentUser.email = data.user.email;
              currentUser.fullName = data.user.full_name;
            }
            // Overwrite profile with fresh DB data
            if (data.profile) {
              currentUser.profile = data.profile;
              // Sync obAnswers so renderProfile picks them up
              const p = data.profile;
              if (p.monthly_income) obAnswers['ob-income'] = String(p.monthly_income);
              if (p.monthly_expense) obAnswers['ob-expense'] = String(p.monthly_expense);
              if (p.gender) obAnswers['ob-gender'] = p.gender;
              if (p.work_field) obAnswers['ob-field'] = p.work_field;
              if (p.has_insurance) obAnswers['ob-insurance'] = p.has_insurance;
              if (p.emergency_fund) obAnswers['ob-emergency'] = p.emergency_fund;
            }
            // Persist the updated user back to storage
            try {
              window.finaceAuth.setUser(currentUser);
            } catch (_) { }
          }
        } catch (e) { console.warn('Profile fetch failed:', e); }

        updateSidebar();
        renderProfile();
      } else {
        renderNotLoggedIn();
      }
    }

    function updateSidebar() {
      if (currentUser) {
        const fullName = currentUser.fullName || currentUser.name || 'User';
        const initials = currentUser.initials || (fullName ? fullName.charAt(0).toUpperCase() : 'U');
        const email = currentUser.email || '—';
        document.getElementById('sb-av').textContent = initials;
        document.getElementById('sb-uname').textContent = fullName;
        document.getElementById('sb-uemail').textContent = email;
        const logoutBtn = document.querySelector('.sb-logout');
        if (logoutBtn) logoutBtn.style.display = 'flex';
      } else {
        document.getElementById('sb-av').textContent = '?';
        document.getElementById('sb-uname').textContent = 'Guest';
        document.getElementById('sb-uemail').textContent = 'Not logged in';
        const logoutBtn = document.querySelector('.sb-logout');
        if (logoutBtn) logoutBtn.style.display = 'none';
      }
    }

    function renderNotLoggedIn() {
      updateSidebar();
      document.getElementById('profile-content').innerHTML = `
  <div class="not-logged-in">
    <div class="not-logged-in-icon" aria-hidden="true" style="display:inline-flex;width:56px;height:56px;padding:13px;border:1px solid var(--cap-edge);border-radius:14px;background:var(--icon-badge,linear-gradient(180deg,#4A5465,#232A36));color:var(--icon-badge-fg,#F2F4F7);font-size:0"><svg viewBox="0 0 24 24" width="100%" height="100%" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"><circle cx="12" cy="8" r="4"/><path d="M4 21c0-4 4-6 8-6s8 2 8 6"/></svg></div>
    <h2>You're not logged in</h2>
    <p>Log in to view and manage your financial profile, update your income details, and get personalised recommendations.</p>
    <button class="login-cta" data-on-click="go('auth.html')">Sign in or create an account</button>
  </div>`;
    }

    function renderProfile() {
      if (!currentUser || !currentUser.id) { renderNotLoggedIn(); return; }

      const profile = currentUser.profile || {};
      const fullName = currentUser.fullName || currentUser.name || 'User';
      const email = currentUser.email || '—';
      const dob = currentUser.dob;
      const dobFmt = dob ? new Date(String(dob).slice(0, 10) + 'T00:00:00').toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' }) : 'Not set';
      const memberSince = (() => {
        const raw = currentUser.created_at;
        if (!raw) return 'Recently';
        // If backend already formatted it (e.g. "31 March 2026"), use it directly
        if (typeof raw === 'string' && isNaN(Date.parse(raw)) === false) {
          return new Date(raw).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' });
        }
        // If it's already a human-readable string from the backend, use as-is
        if (typeof raw === 'string' && raw.match(/[a-zA-Z]/)) return raw;
        return 'Recently';
      })();
      const field = profile.work_field || obAnswers['ob-field'] || '';
      const ins = profile.has_insurance || obAnswers['ob-insurance'] || '';
      const income = profile.monthly_income || obAnswers['ob-income'] || '';
      const expense = profile.monthly_expense || obAnswers['ob-expense'] || '';
      const emergency = profile.emergency_fund || obAnswers['ob-emergency'] || '';
      const gender = profile.gender || obAnswers['ob-gender'] || '';
      const savingsRate = income && expense ? Math.max(0, Math.min(100, Math.round(((parseFloat(income) - parseFloat(expense)) / parseFloat(income)) * 100))) : 0;

      document.getElementById('profile-content').innerHTML = `
  <div class="profile-header">
    <div class="profile-avatar"><div class="profile-avatar-inner">${esc(fullName.charAt(0).toUpperCase())}</div><div class="profile-avatar-badge">✓</div></div>
    <div class="profile-info"><h1>${esc(fullName)}</h1><div class="profile-email"><span>📧</span> ${esc(email)}</div>

    </div>
  </div>
  <div class="profile-grid">
    <div class="profile-card" id="card-account">
      <div class="profile-card-header"><div class="profile-card-title"><div class="profile-card-title-icon">👤</div>Account Information</div></div>
      <div class="profile-card-body">
        <div class="profile-info-row"><div class="profile-info-label">Full Name</div><div class="profile-info-value">${esc(fullName)}</div></div>
        <div class="profile-info-row"><div class="profile-info-label">Date of Birth</div><div class="profile-info-value">${dobFmt}</div></div>
        <div class="profile-info-row"><div class="profile-info-label">Gender</div><div class="profile-info-value">${gender ? esc(gender) : '<span class="profile-info-empty">Not specified</span>'}</div></div>
        <div class="profile-info-row"><div class="profile-info-label">Member Since</div><div class="profile-info-value">${esc(memberSince)}</div></div>
      </div>
    </div>
    <div class="profile-card" id="card-contact-professional">
      <div class="profile-card-header"><div class="profile-card-title"><div class="profile-card-title-icon">📇</div>Contact & Professional</div>
        <button class="edit-btn" data-on-click="startEdit('contact')"><span>✏️</span> Edit</button>
        <div class="action-buttons" style="display:none" id="contact-actions"><button class="save-btn" data-on-click="saveContactProfessional()"><span>💾</span> Save</button><button class="cancel-btn" data-on-click="cancelEdit('contact')"><span>✕</span> Cancel</button></div>
      </div>
      <div class="profile-card-body">
        <div class="profile-info-row"><div class="profile-info-label">Email Address</div><div class="profile-info-value" id="display-email">${esc(email)}</div><div class="edit-field" style="width:100%"><input type="email" id="edit-email" value="${esc(email)}" placeholder="your@email.com" autocomplete="email" style="width:100%"/></div></div>
        <div class="profile-info-row edit-only-row"><div class="profile-info-label">Current password</div><div class="edit-field" style="width:100%"><input type="password" id="edit-email-password" placeholder="Needed only to change your email" autocomplete="current-password" style="width:100%"/></div></div>
        <div class="profile-info-row"><div class="profile-info-label">Working Field</div><div class="profile-info-value" id="display-field">${field ? esc(field) : '<span class="profile-info-empty">Not specified</span>'}</div><div class="edit-field" style="width:100%"><select id="edit-field" style="width:100%"><option value="">Select working field</option>${['IT / Tech', 'Finance', 'Healthcare', 'Education', 'Business', 'Government', 'Student', 'Other'].map(o => `<option${field === o ? ' selected' : ''}>${o}</option>`).join('')}</select></div></div>
      </div>
    </div>
    <div class="profile-card" id="card-financial">
      <div class="profile-card-header"><div class="profile-card-title"><div class="profile-card-title-icon">💰</div>Financial Overview</div>
        <button class="edit-btn" data-on-click="startEdit('financial')"><span>✏️</span> Edit</button>
        <div class="action-buttons" style="display:none" id="financial-actions"><button class="save-btn" data-on-click="saveFinancial()"><span>💾</span> Save</button><button class="cancel-btn" data-on-click="cancelEdit('financial')"><span>✕</span> Cancel</button></div>
      </div>
      <div class="profile-card-body">
        <div class="profile-info-row"><div class="profile-info-label">Monthly Income</div><div class="profile-info-value" id="display-income">${income ? '₹' + parseFloat(income).toLocaleString('en-IN') : '<span class="profile-info-empty">Not set</span>'}</div><div class="edit-field inp-wrap" style="width:100%"><span class="inp-pre">₹</span><input type="number" id="edit-income" placeholder="50000" value="${esc(income || '')}" style="width:100%;padding-left:32px"/></div></div>
        <div class="profile-info-row"><div class="profile-info-label">Monthly Expense</div><div class="profile-info-value" id="display-expense">${expense ? '₹' + parseFloat(expense).toLocaleString('en-IN') : '<span class="profile-info-empty">Not set</span>'}</div><div class="edit-field inp-wrap" style="width:100%"><span class="inp-pre">₹</span><input type="number" id="edit-expense" placeholder="30000" value="${esc(expense || '')}" style="width:100%;padding-left:32px"/></div></div>
        ${income && expense ? `<div class="savings-bar-container"><div class="savings-label">Savings Rate</div><div class="savings-bar-track"><div class="savings-bar-fill" style="width:${savingsRate}%;background:linear-gradient(90deg,var(--teal),#00A89E)"></div></div><div class="savings-percent">${savingsRate}% of income saved</div></div>` : ''}
      </div>
    </div>
    <div class="profile-card" id="card-safety">
      <div class="profile-card-header"><div class="profile-card-title"><div class="profile-card-title-icon">🛡️</div>Safety Net</div>
        <button class="edit-btn" data-on-click="startEdit('safety')"><span>✏️</span> Edit</button>
        <div class="action-buttons" style="display:none" id="safety-actions"><button class="save-btn" data-on-click="saveSafety()"><span>💾</span> Save</button><button class="cancel-btn" data-on-click="cancelEdit('safety')"><span>✕</span> Cancel</button></div>
      </div>
      <div class="profile-card-body">
        <div class="profile-info-row"><div class="profile-info-label">Insurance</div><div class="profile-info-value" id="display-insurance">${ins ? esc(ins) : '<span class="profile-info-empty">Not specified</span>'}</div><div class="edit-field" style="width:100%"><select id="edit-insurance" style="width:100%"><option value="">Select insurance status</option>${['Yes — Health', 'Yes — Life', 'Both', 'No'].map(o => `<option${ins === o ? ' selected' : ''}>${o}</option>`).join('')}</select></div></div>
        <div class="profile-info-row"><div class="profile-info-label">Emergency Fund</div><div class="profile-info-value" id="display-emergency">${emergency ? esc(emergency) : '<span class="profile-info-empty">Not specified</span>'}</div><div class="edit-field" style="width:100%"><select id="edit-emergency" style="width:100%"><option value="">Select emergency fund status</option>${['Yes, 3-6 months', 'Yes, 6+ months', 'Working on it', 'Not yet'].map(o => `<option${emergency === o ? ' selected' : ''}>${o}</option>`).join('')}</select></div></div>
        <div id="insurance-congrats" class="congrats-banner" style="${['Yes — Health', 'Yes — Life', 'Both'].includes(ins) ? 'display:flex' : 'display:none'}"><span>🎉</span> Great! You're on the right track with insurance coverage!</div>
      </div>
    </div>
  </div>
  <div class="logout-section"><div class="logout-info"><h4>Sign out of your account</h4><p>You'll need to log in again to access your data</p></div><button class="logout-btn-red" data-on-click="doLogout()"><span>→</span> Sign Out</button></div>
  <div class="logout-section data-section"><div class="logout-info"><h4>Your data</h4><p>Download a copy of everything Finace stores for you, or delete your account for good.</p></div>
    <div class="data-actions"><button class="data-btn" id="export-btn" type="button" data-on-click="downloadMyData()"><span>⬇</span> Download my data</button><button class="logout-btn-red" type="button" data-on-click="openDeleteModal()"><span>🗑</span> Delete account</button></div></div>
  <section class="pf-card pf-checkup" aria-labelledby="pf-check-title">
    <div class="pf-check-head">
      <div><h4 id="pf-check-title"><span class="pf-ic" aria-hidden="true">🔐</span>Security checkup</h4>
        <p>How well your account is protected. Aim for all green.</p></div>
      <div class="pf-check-score" id="pf-check-score" aria-live="polite">…</div>
    </div>
    <ul class="pf-check-list" id="pf-check-list"></ul>
    <div class="pf-row"><button class="data-btn" id="pw-btn" type="button" data-on-click="changePassword()">Change password</button></div>
  </section>
  <div class="pf-extras">
    <section class="pf-card" aria-labelledby="pf-sec-title">
      <h4 id="pf-sec-title"><span class="pf-ic" aria-hidden="true">🛡️</span>Two-factor sign-in</h4>
      <span class="pf-status" id="tfa-status">Checking…</span>
      <p>Ask for a 6-digit code from an authenticator app (Google Authenticator, Microsoft Authenticator, Authy) every time you sign in.</p>
      <div class="pf-row"><button class="data-btn" id="tfa-btn" type="button" data-on-click="openTwoFactor()">Turn on</button></div>
    </section>
    <section class="pf-card" aria-labelledby="pf-pk-title">
      <h4 id="pf-pk-title"><span class="pf-ic" aria-hidden="true">👆</span>Passkeys</h4>
      <p>Sign in with your fingerprint, face or device PIN instead of a password. Nobody can guess it or steal it on a fake page.</p>
      <div id="pf-pk-list"><p>Loading…</p></div>
      <div class="pf-row"><button class="data-btn" id="pf-pk-btn" type="button" data-on-click="addPasskey()">Add this device</button></div>
    </section>
    <section class="pf-card" aria-labelledby="pf-week-title">
      <h4 id="pf-week-title"><span class="pf-ic" aria-hidden="true">✉️</span>Weekly money email</h4>
      <p>Every Monday morning: your money pulse, bills due that week, goal progress and one AI tip for the week ahead.</p>
      <label class="pf-switch"><input type="checkbox" id="weekly-toggle" data-on-change="saveWeekly(this.checked)" /><i aria-hidden="true"></i><span>Send me the weekly email</span></label>
      <div class="pf-row"><button class="data-btn" id="weekly-preview" type="button" data-on-click="sendWeeklyPreview()">Send me a preview now</button></div>
    </section>
    <section class="pf-card" aria-labelledby="pf-push-title">
      <h4 id="pf-push-title"><span class="pf-ic" aria-hidden="true">🔔</span>Phone notifications</h4>
      <span class="pf-status" id="push-status">Checking…</span>
      <p>Budgets at 80% and 100%, trials about to end, bills due tomorrow, streaks and challenges. At most 3 a day, between 9 am and 9 pm. On iPhone, add Finace to your Home Screen first.</p>
      <div class="pf-row"><button class="data-btn" id="push-btn" type="button" data-on-click="togglePush()">Turn on</button></div>
      <label class="pf-switch"><input type="checkbox" id="haptics-toggle" data-on-change="saveHaptics(this.checked)" /><i aria-hidden="true"></i><span>Small vibrations when I save something</span></label>
      <p id="haptics-note" hidden>This device can't vibrate from a website (iPhones and computers can't), so you see a small movement instead.</p>
    </section>
    <section class="pf-card" aria-labelledby="pf-lang-title">
      <h4 id="pf-lang-title"><span class="pf-ic" aria-hidden="true">🌐</span>Language &amp; UPI</h4>
      <p>Menus and the AI Advisor's answers in your language.</p>
      <div class="pf-lang" id="pf-lang"></div>
      <label class="pf-note" for="pf-upi" style="color:var(--tx-sec);font-size:.76rem">Your UPI ID (for friends paying back split bills)</label>
      <div class="pf-row"><input class="pf-input" id="pf-upi" placeholder="yourname@okicici" style="flex:1" /><button class="data-btn" type="button" data-on-click="savePrefs()">Save</button></div>
    </section>
    <section class="pf-card" aria-labelledby="pf-report-title">
      <h4 id="pf-report-title"><span class="pf-ic" aria-hidden="true">📄</span>Monthly report (PDF)</h4>
      <p>A one-page summary of a month: money in and out, categories against budgets, biggest transactions, bills and goals.</p>
      <div class="pf-row"><select class="pf-select" id="report-month" aria-label="Report month"><option value="">Latest month</option></select>
        <button class="data-btn" id="report-btn" type="button" data-on-click="downloadReport()"><span>⬇</span> Download PDF</button></div>
    </section>
    <section class="pf-card pf-devices" aria-labelledby="pf-dev-title">
      <h4 id="pf-dev-title"><span class="pf-ic" aria-hidden="true">📱</span>Signed-in devices</h4>
      <p>Don't recognise a device? Sign it out, then change your password.</p>
      <div id="pf-dev-list"><p>Loading…</p></div>
      <div class="pf-row"><button class="logout-btn-red" type="button" data-on-click="signOutOthers()">Sign out all other devices</button></div>
      <div class="pf-events" id="pf-events"></div>
    </section>
    <section class="pf-card pf-devices" aria-labelledby="pf-phone-title">
      <h4 id="pf-phone-title"><span class="pf-ic" aria-hidden="true">🤖</span>Phone app (Android)</h4>
      <p>The Finace phone app adds payments by itself from new bank SMS and from payment apps like Google Pay and PhonePe. It sends only the amount, who, when and the reference, never your messages.</p>
      <label class="pf-switch"><input type="checkbox" id="amounts-toggle" data-on-change="savePhoneAmounts(this.checked)" /><i aria-hidden="true"></i><span>Show what I can still spend in the app, its alerts and its widget</span></label>
      <div id="pf-phone-list"><p>Loading…</p></div>
      <div class="pf-phone-code" id="pf-phone-code" hidden></div>
      <div class="pf-row"><button class="data-btn" id="pf-phone-btn" type="button" data-on-click="makePhoneCode()">Generate a code for another phone</button></div>
      <div class="pf-row"><button class="data-btn finace-mobile-only" id="pf-connect-this-phone" type="button" hidden>Connect this phone using a code</button></div>
      <p class="finace-mobile-only" id="pf-connect-help" hidden>Use a code shown in the Phone app section of another Finace account to connect this phone to it.</p>
    </section>
  </div>
`;
    }

    function startEdit(section) {
      const cardMap = { contact: 'card-contact-professional', financial: 'card-financial', safety: 'card-safety' };
      const card = document.getElementById(cardMap[section]);
      if (card) card.classList.add('edit-mode');
      const actions = document.getElementById(`${section}-actions`);
      if (actions) actions.style.display = 'flex';
    }

    function cancelEdit(section) {
      const cardMap = { contact: 'card-contact-professional', financial: 'card-financial', safety: 'card-safety' };
      const card = document.getElementById(cardMap[section]);
      if (card) card.classList.remove('edit-mode');
      const actions = document.getElementById(`${section}-actions`);
      if (actions) actions.style.display = 'none';
      renderProfile();
    }

    async function saveContactProfessional() {
      if (!currentUser) { showToast('❌', 'Please log in first'); return; }
      const email = document.getElementById('edit-email')?.value.trim();
      const password = document.getElementById('edit-email-password')?.value || '';
      const field = document.getElementById('edit-field')?.value;
      if (!email || !/^[^@\s]+@[^@\s]+\.[^@\s]{2,}$/.test(email)) { showToast('❌', 'Please enter a valid email'); return; }
      const emailChanged = email.toLowerCase() !== String(currentUser.email || '').toLowerCase();
      const googleUser = currentUser.auth_provider === 'google';
      if (emailChanged && !password && !googleUser) { showToast('🔒', 'Enter your current password to change your email.'); document.getElementById('edit-email-password')?.focus(); return; }
      const btn = document.querySelector('#contact-actions .save-btn');
      if (btn) { btn.disabled = true; btn.innerHTML = '<span>⏳</span> Saving...'; }
      try {
        let savedEmail = currentUser.email;
        if (emailChanged) {
          const fd1 = new FormData(); fd1.append('user_id', currentUser.id); fd1.append('email', email); fd1.append('current_password', password);
          const res1 = await fetch(API + '/update-email', { method: 'POST', body: fd1 });
          const data1 = await res1.json().catch(() => ({}));
          if (!res1.ok) throw new Error(data1.detail || 'Email update failed');
          if (data1.verification_sent) {
            // Step 2: the new inbox proves it's yours.
            const done = await window.finaceSecurity.dialog({
              title: 'Check your new inbox',
              text: `We sent a 6-digit code to ${email}. Enter it to finish changing your email.`,
              fields: [{ name: 'otp', label: 'Code', autocomplete: 'one-time-code', inputmode: 'numeric', maxlength: 6 }],
              submitLabel: 'Change email',
              onSubmit: async (v) => {
                const fd2 = new FormData(); fd2.append('user_id', currentUser.id); fd2.append('otp', (v.otp || '').trim());
                const r2 = await fetch(API + '/update-email/confirm', { method: 'POST', body: fd2 });
                const d2 = await r2.json().catch(() => ({}));
                if (!r2.ok) throw new Error(d2.detail || 'That code didn\'t work.');
                return d2;
              }
            }).catch(() => null);
            if (!done) throw new Error('Email not changed.');
            savedEmail = done.email || email;
          } else {
            savedEmail = data1.email || email;
          }
        }
        await saveToBackend({ work_field: field });
        currentUser.email = savedEmail;
        if (!currentUser.profile) currentUser.profile = {};
        currentUser.profile.work_field = field;
        obAnswers['ob-field'] = field;
        window.finaceAuth.setUser(currentUser);
        sessionStorage.setItem('ft_ob', JSON.stringify(obAnswers));
        cancelEdit('contact');
        showToast('✅', 'Contact & Professional info updated!');
      } catch (err) { showToast('❌', 'Save failed: ' + err.message); }
      finally { if (btn) { btn.disabled = false; btn.innerHTML = '<span>💾</span> Save'; } }
    }

    async function saveFinancial() {
      if (!currentUser) { showToast('❌', 'Please log in first'); return; }
      const income = document.getElementById('edit-income')?.value;
      const expense = document.getElementById('edit-expense')?.value;
      const btn = document.querySelector('#financial-actions .save-btn');
      if (btn) { btn.disabled = true; btn.innerHTML = '<span>⏳</span> Saving...'; }
      try {
        await saveToBackend({ monthly_income: income || 0, monthly_expense: expense || 0 });
        if (!currentUser.profile) currentUser.profile = {};
        currentUser.profile.monthly_income = income;
        currentUser.profile.monthly_expense = expense;
        obAnswers['ob-income'] = income;
        obAnswers['ob-expense'] = expense;
        window.finaceAuth.setUser(currentUser);
        sessionStorage.setItem('ft_ob', JSON.stringify(obAnswers));
        cancelEdit('financial');
        showToast('✅', 'Financial info updated!');
      } catch (err) { showToast('❌', 'Save failed: ' + err.message); }
      finally { if (btn) { btn.disabled = false; btn.innerHTML = '<span>💾</span> Save'; } }
    }

    async function saveSafety() {
      if (!currentUser) { showToast('❌', 'Please log in first'); return; }
      const ins = document.getElementById('edit-insurance')?.value;
      const emerg = document.getElementById('edit-emergency')?.value;
      const btn = document.querySelector('#safety-actions .save-btn');
      if (btn) { btn.disabled = true; btn.innerHTML = '<span>⏳</span> Saving...'; }
      try {
        await saveToBackend({ has_insurance: ins, emergency_fund: emerg });
        if (!currentUser.profile) currentUser.profile = {};
        currentUser.profile.has_insurance = ins;
        currentUser.profile.emergency_fund = emerg;
        obAnswers['ob-insurance'] = ins;
        obAnswers['ob-emergency'] = emerg;
        window.finaceAuth.setUser(currentUser);
        sessionStorage.setItem('ft_ob', JSON.stringify(obAnswers));
        cancelEdit('safety');
        showToast('✅', 'Safety net updated!');
      } catch (err) { showToast('❌', 'Save failed: ' + err.message); }
      finally { if (btn) { btn.disabled = false; btn.innerHTML = '<span>💾</span> Save'; } }
    }

    async function saveToBackend(fields) {
      if (!currentUser) throw new Error('Not logged in');
      const profile = currentUser.profile || {};
      const fd = new FormData();
      fd.append('user_id', currentUser.id);
      fd.append('monthly_income', fields.monthly_income ?? profile.monthly_income ?? 0);
      fd.append('monthly_expense', fields.monthly_expense ?? profile.monthly_expense ?? 0);
      fd.append('gender', fields.gender ?? profile.gender ?? '');
      fd.append('work_field', fields.work_field ?? profile.work_field ?? '');
      fd.append('has_insurance', fields.has_insurance ?? profile.has_insurance ?? '');
      fd.append('emergency_fund', fields.emergency_fund ?? profile.emergency_fund ?? '');
      const res = await fetch(API + '/onboarding', { method: 'POST', body: fd });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Save failed');
      return data;
    }

    function doLogout() {
      window.finaceAuth.logout();
    }

    /* ── Security, weekly email, monthly report ── */
    async function jsonCall(path, body, method) {
      const res = await fetch(API + path, body === undefined && !method ? undefined : {
        method: method || 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body || {})
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'Something went wrong.');
      return data;
    }
    let tfaEnabled = false, recoveryCodes = [];
    async function loadExtras() {
      if (!currentUser) return;
      try {
        const st = await jsonCall('/auth/2fa');
        tfaEnabled = st.enabled;
        const badge = document.getElementById('tfa-status');
        if (badge) { badge.textContent = st.enabled ? `On · ${st.recovery_codes_left} recovery codes left` : 'Off'; badge.classList.toggle('on', st.enabled); }
        const btn = document.getElementById('tfa-btn'); if (btn) btn.textContent = st.enabled ? 'Turn off' : 'Turn on';
      } catch (_) { }
      try {
        const set = await jsonCall('/settings');
        const t = document.getElementById('weekly-toggle'); if (t) t.checked = set.weekly_summary;
      } catch (_) { }
      try {
        const m = await jsonCall('/reports/months');
        const sel = document.getElementById('report-month');
        if (sel) sel.innerHTML = (m.months.length ? '' : '<option value="">No statement months yet</option>') + m.months.map(x => `<option value="${x}">${new Date(x + '-01T00:00:00').toLocaleDateString('en-IN', { month: 'long', year: 'numeric' })}</option>`).join('');
      } catch (_) { }
    }
    /* ── Notifications, language, devices ── */
    async function loadPush() {
      const badge = document.getElementById('push-status'), btn = document.getElementById('push-btn');
      if (!badge || !window.finaceNotify) return;
      const st = await window.finaceNotify.state();
      const text = { on: 'On in this browser', off: 'Off', blocked: 'Blocked in browser settings', unsupported: "This browser can't receive them",
        'needs-install': 'Add to Home Screen first', 'not-configured': 'Not set up on the server yet' }[st] || st;
      badge.textContent = text; badge.classList.toggle('on', st === 'on');
      btn.textContent = st === 'on' ? 'Turn off' : 'Turn on';
      btn.disabled = !['on', 'off'].includes(st);
    }
    async function togglePush() {
      const btn = document.getElementById('push-btn'); btn.disabled = true;
      try {
        if ((await window.finaceNotify.state()) === 'on') { await window.finaceNotify.disable(); showToast('🔕', 'Notifications off.'); }
        else { await window.finaceNotify.enable(); showToast('🔔', 'On. A test notification is on its way.'); }
      } catch (e) { showToast('⚠️', e.message); }
      loadPush();
    }
    async function loadPrefs() {
      try {
        const p = await jsonCall('/prefs');
        const box = document.getElementById('pf-lang'); if (!box) return;
        box.innerHTML = Object.entries(p.languages).map(([code, name]) => `<button type="button" class="${code === p.language ? 'on' : ''}" data-lang="${code}">${esc(name)}</button>`).join('');
        box.querySelectorAll('[data-lang]').forEach(b => b.onclick = () => window.finaceI18n.set(b.dataset.lang));
        document.getElementById('pf-upi').value = p.upi_id || '';
        try { if ((localStorage.getItem('finace_lang') || 'en') !== p.language) window.finaceI18n.set(p.language); } catch (_) { }
      } catch (_) { }
    }
    async function savePrefs() {
      try { await jsonCall('/prefs', { upi_id: document.getElementById('pf-upi').value }, 'PUT'); showToast('✅', 'UPI ID saved.'); }
      catch (e) { showToast('⚠️', e.message); }
    }
    /* ── Passkeys ── */
    async function loadPasskeys() {
      const list = document.getElementById('pf-pk-list'), btn = document.getElementById('pf-pk-btn');
      if (!list) return;
      const can = window.finacePasskey.supported();
      btn.hidden = !can;
      try {
        const d = await window.finacePasskey.list();
        const when = iso => new Date(iso + 'Z').toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' });
        list.innerHTML = d.passkeys.map(p => `<div class="pf-dev"><div>${esc(p.name)}<small>${p.last_used ? 'Last used ' + when(p.last_used) : 'Added ' + when(p.created) + ', not used yet'}</small></div>
          <button class="data-btn" type="button" data-passkey="${p.id}">Remove</button></div>`).join('') ||
          (can ? '<p>None yet.</p>' : '<p>This browser or address can\'t use passkeys.</p>');
        list.querySelectorAll('[data-passkey]').forEach(b => b.onclick = async () => {
          if (!confirm('Remove this passkey? You can still sign in with your password.')) return;
          try { await window.finacePasskey.remove(b.dataset.passkey); showToast('👆', 'Passkey removed.'); }
          catch (e) { showToast('⚠️', e.message); }
          loadPasskeys(); loadCheckup();
        });
      } catch (_) { list.innerHTML = "<p>Can't load passkeys right now.</p>"; }
    }
    async function addPasskey() {
      const btn = document.getElementById('pf-pk-btn'); btn.disabled = true;
      try { await window.finacePasskey.add(''); showToast('👆', 'Saved. Next time, choose "Sign in with a passkey".'); }
      catch (e) { if (!e.cancelled) showToast('⚠️', e.message); }
      btn.disabled = false;
      loadPasskeys();
    }
    /* ── Vibration and the phone's amounts ── */
    function loadHaptics() {
      const box = document.getElementById('haptics-toggle'), h = window.finaceHaptics;
      if (!box) return;
      if (!h) { setTimeout(loadHaptics, 300); return; } // its script may still be loading
      box.checked = h.on();
      document.getElementById('haptics-note').hidden = h.canVibrate;
    }
    function saveHaptics(on) { if (window.finaceHaptics) window.finaceHaptics.set(on); }
    async function loadPhoneAmounts() {
      try { document.getElementById('amounts-toggle').checked = (await jsonCall('/phone/amounts')).on; } catch (_) { }
    }
    async function savePhoneAmounts(on) {
      try { await jsonCall('/phone/amounts', { on }, 'PUT'); showToast('📱', on ? 'The phone app shows amounts.' : 'The phone app hides amounts.'); }
      catch (e) { showToast('⚠️', e.message); loadPhoneAmounts(); }
    }

    const EVENT_NAMES = { login_passkey: 'Signed in with a passkey', passkey_added: 'Passkey added', passkey_removed: 'Passkey removed', login: 'Signed in', login_google: 'Signed in with Google', login_2fa: 'Signed in with a 2FA code', signup: 'Account created',
      password_reset: 'Password reset', password_changed: 'Password changed', email_changed: 'Email changed', '2fa_on': 'Two-factor turned on',
      '2fa_off': 'Two-factor turned off', signed_out_others: 'Signed out other devices', session_revoked: 'Signed out a device',
      session_reuse: 'Blocked a copied sign-in', login_failed: 'Wrong password tried', failed_login_alert: 'Emailed you about wrong passwords', '2fa_failed': 'Wrong two-step code', failed_2fa_alert: 'Emailed you about wrong two-step codes', new_device: 'New device signed in',
      upi_changed: 'UPI ID changed', data_export: 'Data downloaded' };
    async function loadCheckup() {
      const list = document.getElementById('pf-check-list'); if (!list) return;
      try {
        const c = await jsonCall('/auth/security-checkup');
        const score = document.getElementById('pf-check-score');
        score.textContent = `${c.score}/${c.total}`;
        score.className = 'pf-check-score ' + (c.score === c.total ? 'good' : c.score >= c.total - 1 ? 'ok' : 'low');
        const action = { '2fa': ['Turn on', 'openTwoFactor()'], recovery: ['Set up', 'openTwoFactor()'], devices: ['Review', "document.getElementById('pf-dev-title').scrollIntoView({behavior:'smooth'})"] };
        list.innerHTML = c.items.map(i => `<li class="${i.ok ? 'ok' : 'todo'}"><span class="pf-check-ic" aria-hidden="true">${i.ok ? '✓' : '!'}</span>
          <div><b>${esc(i.title)}</b><small>${esc(i.text)}</small></div>
          ${!i.ok && action[i.id] ? `<button class="data-btn" type="button" data-act="${esc(i.id)}">${esc(action[i.id][0])}</button>` : ''}</li>`).join('');
        list.querySelectorAll('[data-act]').forEach(b => b.addEventListener('click', () => {
          if (b.dataset.act === 'devices') document.getElementById('pf-dev-title').scrollIntoView({ behavior: 'smooth' }); else openTwoFactor();
        }));
        const pw = document.getElementById('pw-btn');
        if (pw) pw.hidden = !!(currentUser && currentUser.auth_provider === 'google');
      } catch (_) { list.innerHTML = '<li class="todo"><div><small>Can\'t load the checkup right now.</small></div></li>'; }
    }
    async function changePassword() {
      try {
        await window.finaceSecurity.dialog({
          title: 'Change password',
          text: 'Use at least 8 characters that you don\'t use anywhere else. Other devices will be signed out.',
          fields: [
            { name: 'current', label: 'Current password', type: 'password', autocomplete: 'current-password' },
            { name: 'next', label: 'New password', type: 'password', autocomplete: 'new-password' },
            { name: 'again', label: 'New password again', type: 'password', autocomplete: 'new-password' }
          ],
          submitLabel: 'Change password',
          onSubmit: (v) => {
            if (!v.current || !v.next) return Promise.reject(new Error('Fill in both passwords.'));
            if (v.next.length < 8) return Promise.reject(new Error('The new password needs at least 8 characters.'));
            if (v.next !== v.again) return Promise.reject(new Error("The new passwords don't match."));
            return jsonCall('/auth/change-password', { current_password: v.current, new_password: v.next });
          }
        });
        showToast('🔑', 'Password changed. Other devices were signed out.');
        loadDevices(); loadCheckup();
      } catch (_) { }
    }
    async function loadDevices() {
      const list = document.getElementById('pf-dev-list'); if (!list) return;
      try {
        const d = await jsonCall('/auth/sessions');
        const when = iso => iso ? new Date(iso).toLocaleString('en-IN', { day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit' }) : '';
        list.innerHTML = d.sessions.map(x => `<div class="pf-dev"><div>${esc(x.device)}${x.current ? ' <span class="pf-status on">This device</span>' : ''}<small>Active ${when(x.last_active)} · signed in ${when(x.started)}</small></div>
          ${x.current ? '' : `<button class="data-btn" type="button" data-revoke="${esc(x.id)}">Sign out</button>`}</div>`).join('') || '<p>No other devices.</p>';
        list.querySelectorAll('[data-revoke]').forEach(b => b.onclick = async () => { await jsonCall('/auth/sessions/' + encodeURIComponent(b.dataset.revoke) + '/revoke', {}); showToast('📱', 'That device is signed out.'); loadDevices(); });
        document.getElementById('pf-events').innerHTML = d.events.length ? '<b>Recent security activity</b><br>' + d.events.map(e => `${esc(EVENT_NAMES[e.event] || e.event)} · ${when(e.at)}`).join('<br>') : '';
      } catch (_) { list.innerHTML = "<p>Can't load devices right now.</p>"; }
    }
    async function loadPhones() {
      const list = document.getElementById('pf-phone-list'); if (!list) return;
      try {
        const d = await jsonCall('/phone/devices');
        const when = iso => iso ? new Date(iso).toLocaleString('en-IN', { day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit' }) : 'not yet';
        list.innerHTML = d.devices.map(x => `<div class="pf-dev"><div>${esc(x.name)}<small>Last sent ${when(x.last_seen_at)} · linked ${when(x.linked_at)}</small></div>
          <button class="data-btn" type="button" data-unlink="${x.id}">Remove</button></div>`).join('') || '<p>No phone linked yet.</p>';
        list.querySelectorAll('[data-unlink]').forEach(b => b.onclick = async () => {
          if (!confirm('Remove this phone? It stops adding payments until you link it again.')) return;
          await jsonCall('/phone/devices/' + encodeURIComponent(b.dataset.unlink), undefined, 'DELETE');
          showToast('📱', 'Phone removed.'); loadPhones();
        });
      } catch (_) { list.innerHTML = "<p>Can't load linked phones right now.</p>"; }
    }
    let phoneCodeTimer = null;
    async function makePhoneCode() {
      const btn = document.getElementById('pf-phone-btn'), box = document.getElementById('pf-phone-code');
      btn.disabled = true;
      try {
        const d = await jsonCall('/phone/link-code', {});
        let left = d.expires_in;
        box.hidden = false;
        box.innerHTML = `<p>On the phone you want to connect, open Finace → Profile → Phone app → <b>Connect this phone using a code</b>, then enter this code:</p>
          <div class="pf-code" aria-label="Link code">${esc(d.code)}</div><small id="pf-phone-left"></small>`;
        clearInterval(phoneCodeTimer);
        const tick = () => {
          const el = document.getElementById('pf-phone-left');
          if (left <= 0) { clearInterval(phoneCodeTimer); box.hidden = true; loadPhones(); return; }
          if (el) el.textContent = `Works once, for the next ${Math.ceil(left / 60)} minute${left > 60 ? 's' : ''}.`;
          left -= 1;
          if (left % 15 === 0) loadPhones();
        };
        tick(); phoneCodeTimer = setInterval(tick, 1000);
      } catch (e) { showToast('⚠️', e.message); }
      finally { btn.disabled = false; }
    }
    async function signOutOthers() {
      if (!confirm('Sign out every other device? You stay signed in here.')) return;
      try { const r = await jsonCall('/auth/sessions/revoke-others', {}); showToast('📱', r.note || 'Done.'); loadDevices(); } catch (e) { showToast('⚠️', e.message); }
    }

    function tfaError(msg) { const e = document.getElementById('tfa-err'); e.textContent = msg || ''; e.style.display = msg ? 'block' : 'none'; }
    function showTfaStep(id) { ['tfa-setup', 'tfa-done', 'tfa-off'].forEach(x => document.getElementById(x).hidden = x !== id); }
    async function openTwoFactor() {
      tfaError('');
      document.getElementById('tfa-modal').classList.add('open');
      if (tfaEnabled) {
        const google = currentUser && currentUser.auth_provider === 'google';
        document.getElementById('tfa-pass-field').style.display = google ? 'none' : '';
        document.getElementById('tfa-pass-note').style.display = google ? 'none' : '';
        showTfaStep('tfa-off');
        return;
      }
      showTfaStep('tfa-setup');
      document.getElementById('tfa-qr').innerHTML = '<div style="padding:60px;color:#555">Loading…</div>';
      try {
        const d = await jsonCall('/auth/2fa/setup', {});
        document.getElementById('tfa-qr').innerHTML = d.qr_svg || '';
        document.getElementById('tfa-secret').textContent = d.secret;
        document.getElementById('tfa-open').href = d.otpauth_uri || '#';
        document.getElementById('tfa-copy').onclick = () => {
          const key = d.secret.replace(/\s+/g, '');
          navigator.clipboard.writeText(key).then(() => showToast('📋', 'Setup key copied. Paste it in your authenticator app.'),
            () => prompt('Copy this setup key:', key));
        };
        setTimeout(() => document.getElementById('tfa-code').focus(), 60);
      } catch (e) { tfaError(e.message); }
    }
    function closeTwoFactor() { document.getElementById('tfa-modal').classList.remove('open'); loadExtras(); }
    async function enableTwoFactor() {
      tfaError('');
      try {
        const d = await jsonCall('/auth/2fa/enable', { code: document.getElementById('tfa-code').value.trim() });
        recoveryCodes = d.recovery_codes;
        document.getElementById('tfa-codes').innerHTML = recoveryCodes.map(c => `<code>${esc(c)}</code>`).join('');
        showTfaStep('tfa-done');
        if (window.finaceUI && window.finaceUI.celebrate) window.finaceUI.celebrate('Your account is extra safe now');
      } catch (e) { tfaError(e.message); }
    }
    function copyRecoveryCodes() {
      const text = 'Finace recovery codes (each works once):\n' + recoveryCodes.join('\n');
      navigator.clipboard.writeText(text).then(() => showToast('📋', 'Recovery codes copied.'), () => prompt('Copy your recovery codes:', recoveryCodes.join(' ')));
    }
    async function disableTwoFactor() {
      tfaError('');
      try {
        await jsonCall('/auth/2fa/disable', { code: document.getElementById('tfa-off-code').value.trim(), password: document.getElementById('tfa-pass').value });
        closeTwoFactor(); showToast('🔓', 'Two-factor sign-in is off.');
      } catch (e) { tfaError(e.message); }
    }
    async function saveWeekly(on) {
      try { await jsonCall('/settings', { weekly_summary: on }, 'PUT'); showToast(on ? '✉️' : '🔕', on ? "You'll get your money email every Monday." : 'Weekly email turned off.'); }
      catch (e) { showToast('⚠️', e.message); document.getElementById('weekly-toggle').checked = !on; }
    }
    async function sendWeeklyPreview() {
      const btn = document.getElementById('weekly-preview'); btn.disabled = true; btn.textContent = 'Sending…';
      try { await jsonCall('/reports/weekly/preview', {}); showToast('✉️', 'Preview sent. Check your inbox.'); }
      catch (e) { showToast('⚠️', e.message); }
      finally { btn.disabled = false; btn.textContent = 'Send me a preview now'; }
    }
    async function downloadReport() {
      const btn = document.getElementById('report-btn'); btn.disabled = true;
      try {
        const month = document.getElementById('report-month').value;
        const res = await fetch(API + '/reports/monthly.pdf' + (month ? '?month=' + encodeURIComponent(month) : ''));
        if (!res.ok) { const d = await res.json().catch(() => ({})); throw new Error(d.detail || 'Could not make the report.'); }
        const blob = await res.blob();
        const a = document.createElement('a');
        a.href = URL.createObjectURL(blob);
        a.download = 'finace-report-' + (month || 'latest') + '.pdf';
        document.body.appendChild(a); a.click(); a.remove();
        setTimeout(() => URL.revokeObjectURL(a.href), 1500);
        showToast('📄', 'Your report is downloading.');
      } catch (e) { showToast('⚠️', e.message); }
      finally { btn.disabled = false; }
    }
    document.getElementById('tfa-modal')?.addEventListener('click', e => { if (e.target.id === 'tfa-modal') closeTwoFactor(); });

    /* ── Your data: export and delete ── */
    async function downloadMyData() {
      const btn = document.getElementById('export-btn');
      if (btn) btn.disabled = true;
      try {
        const res = await fetch(API + '/account/export');
        if (!res.ok) {
          const data = await res.json().catch(() => ({}));
          throw new Error(data.detail || 'Could not prepare your data.');
        }
        const blob = await res.blob();
        const a = document.createElement('a');
        a.href = URL.createObjectURL(blob);
        a.download = 'finace-my-data-' + new Date().toISOString().slice(0, 10) + '.json';
        document.body.appendChild(a); a.click(); a.remove();
        setTimeout(() => URL.revokeObjectURL(a.href), 1000);
        showToast('✅', 'Your data download has started.');
      } catch (err) {
        showToast('⚠️', err.message);
      } finally {
        if (btn) btn.disabled = false;
      }
    }

    function openDeleteModal() {
      document.getElementById('delete-err').textContent = '';
      document.getElementById('delete-err').style.display = 'none';
      document.getElementById('delete-password').value = '';
      document.getElementById('delete-confirm').value = '';
      const google = currentUser && currentUser.auth_provider === 'google';
      document.getElementById('delete-pass-field').style.display = google ? 'none' : '';
      document.getElementById('delete-modal').classList.add('open');
      setTimeout(() => document.getElementById(google ? 'delete-confirm' : 'delete-password').focus(), 50);
    }
    function closeDeleteModal() { document.getElementById('delete-modal').classList.remove('open'); }

    async function deleteAccount() {
      const err = document.getElementById('delete-err');
      const confirmText = document.getElementById('delete-confirm').value.trim();
      const password = document.getElementById('delete-password').value;
      const show = msg => { err.textContent = msg; err.style.display = 'block'; };
      if (confirmText.toUpperCase() !== 'DELETE') { show('Type DELETE to confirm.'); return; }
      const btn = document.getElementById('delete-submit');
      btn.disabled = true; btn.textContent = 'Deleting…';
      try {
        const res = await fetch(API + '/account/delete', {
          method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ password, confirm: confirmText })
        });
        const data = await res.json().catch(() => ({}));
        if (!res.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'Could not delete your account.');
        // Remove everything this browser kept for the account, then leave.
        try {
          const id = currentUser && currentUser.id;
          Object.keys(localStorage).forEach(k => { if (id != null && (k.endsWith('_' + id) || k === 'chat_active_' + id)) localStorage.removeItem(k); });
        } catch (_) { }
        window.finaceAuth.clearUser();
        window.location.replace('auth.html');
      } catch (e) {
        show(e.message);
        btn.disabled = false; btn.textContent = 'Delete my account';
      }
    }
    document.addEventListener('keydown', e => { if (e.key === 'Escape') closeDeleteModal(); });
    document.getElementById('delete-modal')?.addEventListener('click', e => { if (e.target.id === 'delete-modal') closeDeleteModal(); });

    // The settings cards are part of the rendered profile; fill them after each render.
    const renderProfileBase = renderProfile;
    renderProfile = function () { renderProfileBase.apply(this, arguments); loadExtras(); loadPush(); loadPrefs(); loadDevices(); loadPhones(); loadCheckup(); loadPasskeys(); loadHaptics(); loadPhoneAmounts(); };
    document.addEventListener('DOMContentLoaded', loadUser);

// What the page's data-on-* attributes may call.
FinaceActions.expose({
  addPasskey, saveHaptics, savePhoneAmounts, cancelEdit, changePassword, closeDeleteModal, closeLoginModal, closeOtpModal, closeRegisterModal,
  closeTwoFactor, copyRecoveryCodes, deleteAccount, disableTwoFactor, doLogin, doLogout, doRegister,
  downloadMyData, downloadReport, enableTwoFactor, makePhoneCode, openDeleteModal, openTwoFactor,
  resendOtp, saveContactProfessional, saveFinancial, savePrefs, saveSafety, saveWeekly,
  sendWeeklyPreview, signOutOthers, startEdit, switchToLogin, switchToRegister, togglePush,
  verifyOtp
});

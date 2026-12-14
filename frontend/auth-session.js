/**
 * auth-session.js — session, API and small UI helpers shared by every page.
 *
 *  - window.FINACE_API_BASE: one place for the backend URL. Override it by
 *    setting window.FINACE_API_BASE before this script, or with
 *    localStorage.finace_api_base. Production (non-local) hosts default to
 *    "<same origin>/api" so a reverse proxy can serve both.
 *  - Sessions live in httpOnly cookies set by the API (a 30-minute access
 *    cookie plus a refresh cookie). Every API request is sent with
 *    credentials and an X-Requested-With header (the API's CSRF check). When
 *    the API answers 401 the session is refreshed once and the request is
 *    retried; if that fails the user is sent to sign in with a message.
 *    Accounts signed in by older versions still carry a bearer token in
 *    localStorage; it keeps working until it expires.
 *  - finaceAuth.userKey(): per-user localStorage keys, so one person's data
 *    never shows up for the next person on a shared device.
 *  - finaceSecurity: "confirm it's you" and bot-check prompts. The API asks
 *    for them with a 403 + X-Reauth-Required / X-Human-Check-Required header;
 *    the fetch wrapper shows the prompt and retries the request once.
 *  - finaceUI.escapeHtml / finaceUI.showGuestBanner.
 */
(function () {
  'use strict';
  var nativeFetch = window.fetch.bind(window);
  var LOCAL_HOSTS = ['localhost', '127.0.0.1', '[::1]', ''];

  /* ── API base ─────────────────────────────────────────── */
  function resolveApiBase() {
    var configured = '';
    try {
      configured = window.FINACE_API_BASE || '';
      // A stored override is only honoured on a developer's own machine, so a
      // one-off script injection can't quietly point the live site at another server.
      if (!configured && LOCAL_HOSTS.indexOf(location.hostname) !== -1) configured = localStorage.getItem('finace_api_base') || '';
    } catch (_) {}
    configured = String(configured).trim();
    if (configured) return configured.replace(/\/+$/, '');
    if (LOCAL_HOSTS.indexOf(location.hostname) === -1) return location.origin + '/api';
    // Same host name as the page, so the session cookies count as same-site.
    var host = location.hostname || '127.0.0.1';
    return 'http://' + (host.indexOf(':') !== -1 && host.charAt(0) !== '[' ? '[' + host + ']' : host) + ':8000';
  }

  var API_BASE = resolveApiBase();
  window.FINACE_API_BASE = API_BASE;
  var apiUrl = null;
  try { apiUrl = new URL(API_BASE, location.href); } catch (_) {}

  function isApiRequest(url) {
    if (apiUrl && url.origin === apiUrl.origin && url.pathname.indexOf(apiUrl.pathname.replace(/\/$/, '')) === 0) return true;
    return LOCAL_HOSTS.indexOf(url.hostname) !== -1 && url.port === '8000';
  }

  /* ── Session storage ──────────────────────────────────── */
  function getUser() {
    try {
      var stored = localStorage.getItem('ft_user');
      if (stored) return JSON.parse(stored);
      var legacyStored = sessionStorage.getItem('ft_user');
      if (!legacyStored) return null;
      var user = JSON.parse(legacyStored);
      if (user) {
        localStorage.setItem('ft_user', JSON.stringify(user));
        sessionStorage.removeItem('ft_user');
      }
      return user;
    } catch (_) {
      return null;
    }
  }

  function setUser(user) {
    localStorage.setItem('ft_user', JSON.stringify(user));
    sessionStorage.removeItem('ft_user');
    activeUserId = user && user.id != null ? user.id : null;
  }

  function userKey(base, user) {
    var u = user === undefined ? getUser() : user;
    return u && u.id != null ? base + '_' + u.id : base + '_guest';
  }

  // Keys that belong to whoever is signed in. Older versions stored goals and
  // budget limits without a user id, so the next person on the same browser
  // saw them. Move those into the signed-in user's own keys once.
  var SCOPED_KEYS = ['finace_goals', 'finace_budget_limits'];
  function migrateLegacyKeys(user) {
    if (!user || user.id == null) return;
    SCOPED_KEYS.forEach(function (base) {
      try {
        var legacy = localStorage.getItem(base);
        if (legacy === null) return;
        var scoped = base + '_' + user.id;
        if (localStorage.getItem(scoped) === null) localStorage.setItem(scoped, legacy);
        localStorage.removeItem(base);
      } catch (_) {}
    });
  }

  function clearUser() {
    try {
      localStorage.removeItem('ft_user');
      sessionStorage.removeItem('ft_user');
    } catch (_) {}
  }

  function clearSession() {
    migrateLegacyKeys(getUser());
    clearUser();
    var local = ['ft_ob', 'ft_P', 'finace_notif_count', 'finace_last_month_key'];
    var session = ['ft_ob', 'ft_P', 'ai_suggestion_shown', 'chat_history_guest'];
    try {
      local.forEach(function (key) { localStorage.removeItem(key); });
      session.forEach(function (key) { sessionStorage.removeItem(key); });
    } catch (_) {}
  }

  var loggingOut = false;
  function logout() {
    if (loggingOut) return;
    loggingOut = true;
    var done = function () {
      clearSession();
      window.location.replace('auth.html');
    };
    // Revoke the refresh cookie on the server; never let a slow API block sign-out.
    var timer = setTimeout(done, 2500);
    nativeFetch(API_BASE + '/auth/logout', {
      method: 'POST',
      credentials: 'include',
      keepalive: true,
      headers: { 'X-Requested-With': 'fetch' }
    }).catch(function () {}).then(function () { clearTimeout(timer); done(); });
  }

  /* ── Expiry ───────────────────────────────────────────── */
  function tokenExpiry(token) {
    try {
      var payload = JSON.parse(atob(String(token).split('.')[1].replace(/-/g, '+').replace(/_/g, '/')));
      return typeof payload.exp === 'number' ? payload.exp * 1000 : null;
    } catch (_) {
      return null;
    }
  }

  var expiredHandled = false;
  function onAuthPage() { return /(^|\/)auth\.html$/i.test(location.pathname); }

  function handleExpiredSession() {
    if (expiredHandled) return;
    expiredHandled = true;
    clearSession();
    if (!onAuthPage()) window.location.replace('auth.html?expired=1');
  }

  // An expired bearer token from an older version: forget it and let the
  // cookie session (if any) take over on the next request.
  function dropLegacyToken() {
    var u = getUser();
    if (!u || !u.token) return;
    delete u.token;
    try { localStorage.setItem('ft_user', JSON.stringify(u)); } catch (_) {}
  }

  var initialUser = getUser();
  var activeUserId = initialUser && initialUser.id != null ? initialUser.id : null;
  migrateLegacyKeys(initialUser);
  if (initialUser && initialUser.token) {
    var expiresAt = tokenExpiry(initialUser.token);
    if (expiresAt !== null) {
      var remaining = expiresAt - Date.now();
      if (remaining <= 0) dropLegacyToken();
      else if (remaining < 2147483647) setTimeout(dropLegacyToken, remaining);
    }
  }

  /* ── Cross-tab session changes ───────────────────────── */
  function revalidatePageSession() {
    var user = getUser();
    var userId = user && user.id != null ? user.id : null;
    if (activeUserId != null && String(userId) !== String(activeUserId)) {
      window.location.replace('auth.html');
      return;
    }
    if (userId != null) activeUserId = userId;
  }

  window.addEventListener('storage', function (event) {
    if (event.key !== 'ft_user') return;
    if (event.newValue === null) {
      try { sessionStorage.removeItem('ft_user'); } catch (_) {}
      if (activeUserId != null) window.location.replace('auth.html');
      return;
    }
    revalidatePageSession();
  });
  window.addEventListener('pageshow', function (event) {
    if (event.persisted) revalidatePageSession();
  });

  /* ── Authenticated fetch ─────────────────────────────── */
  var NO_REFRESH = /\/(login|register|verify-otp|resend-otp|forgot-password|verify-forgot-otp|reset-password|auth\/refresh|auth\/logout|auth\/google|auth\/config)$/;
  var refreshing = null;

  // Tabs share the session cookies, so only one tab renews at a time; a tab
  // that waited sees the renewal already happened and just retries its request.
  var RENEWED_KEY = 'finace_session_renewed';

  function renewedAt() {
    try { return Number(localStorage.getItem(RENEWED_KEY)) || 0; } catch (_) { return 0; }
  }

  function renewOnce(askedAt) {
    if (renewedAt() > askedAt) return Promise.resolve(true);
    return nativeFetch(API_BASE + '/auth/refresh', {
      method: 'POST',
      credentials: 'include',
      headers: { 'X-Requested-With': 'fetch' }
    }).then(function (response) {
      if (response.ok) { try { localStorage.setItem(RENEWED_KEY, String(Date.now())); } catch (_) {} }
      return response.ok;
    }, function () { return false; });
  }

  function refreshSession() {
    if (!refreshing) {
      var askedAt = Date.now();
      var renew = function () { return renewOnce(askedAt); };
      refreshing = (navigator.locks && navigator.locks.request
        ? navigator.locks.request('finace-session', renew).catch(renew)
        : renew()
      ).then(function (ok) {
        setTimeout(function () { refreshing = null; }, 0);
        return ok;
      });
    }
    return refreshing;
  }

  function buildInit(input, init, user) {
    var headers = new Headers(input instanceof Request ? input.headers : undefined);
    new Headers(init && init.headers).forEach(function (value, key) { headers.set(key, value); });
    if (!headers.has('X-Requested-With')) headers.set('X-Requested-With', 'fetch');
    if (user && user.token && !headers.has('Authorization')) headers.set('Authorization', 'Bearer ' + user.token);
    return Object.assign({}, init, { headers: headers, credentials: 'include' });
  }

  // A double click must not save the same thing twice: while a change is being
  // sent, and for a moment after it succeeds, an identical one gets its answer.
  var sending = new Map();
  var REPEAT_MS = 600;

  function shareRepeats(url, init, send) {
    var method = String((init && init.method) || 'GET').toUpperCase();
    var body = init && init.body;
    if (method === 'GET' || method === 'HEAD' || /\/chat(\/|$)/.test(url.pathname) || (body != null && typeof body !== 'string')) return send();
    var key = method + ' ' + url.href + ' ' + (body || '');
    if (sending.has(key)) return sending.get(key).then(function (response) { return response.clone(); });
    sending.forEach(function (done, other) { if (done.finished) sending.delete(other); });
    var answer = send();
    sending.set(key, answer);
    answer.then(function (response) {
      answer.finished = true;
      if (!response.ok) sending.delete(key);
      else setTimeout(function () { if (sending.get(key) === answer) sending.delete(key); }, REPEAT_MS);
    }, function () { sending.delete(key); });
    return answer.then(function (response) { return response.clone(); });
  }

  window.fetch = function (input, init) {
    var requestUrl;
    try {
      requestUrl = new URL(typeof input === 'string' ? input : input.url, window.location.href);
    } catch (_) {
      return nativeFetch(input, init);
    }
    if (!isApiRequest(requestUrl)) return nativeFetch(input, init);
    return shareRepeats(requestUrl, init, function () { return apiFetch(requestUrl, input, init); });
  };

  function apiFetch(requestUrl, input, init) {
    var user = getUser();
    var replayable = !(input instanceof Request);
    return nativeFetch(input, buildInit(input, init, user)).then(function (response) {
      if (response.status === 403) return handleSecurityPrompt(response, input, init, replayable);
      if (response.status !== 401 || !user || NO_REFRESH.test(requestUrl.pathname)) return response;
      if (user.token) dropLegacyToken();
      return refreshSession().then(function (ok) {
        if (!ok) { handleExpiredSession(); return response; }
        if (!replayable) return response;
        return nativeFetch(input, buildInit(input, init, getUser())).then(function (retry) {
          if (retry.status === 401) handleExpiredSession();
          return retry;
        });
      });
    });
  }

  /* ── Security prompts ────────────────────────────────────
   * The API answers 403 with:
   *  - X-Reauth-Required: a sensitive action (export, email/UPI change,
   *    2FA changes, deleting the account) needs "confirm it's you". We ask
   *    for the password, or email a code (Google accounts), then retry.
   *  - X-Human-Check-Required: guest chat needs the quick bot check.
   */
  var securityConfig = null;
  function loadSecurityConfig() {
    if (!securityConfig) {
      securityConfig = nativeFetch(API_BASE + '/auth/config', { credentials: 'include' })
        .then(function (r) { return r.ok ? r.json() : {}; })
        .catch(function () { return {}; });
    }
    return securityConfig;
  }

  function injectSecurityStyles() {
    if (document.getElementById('fs-styles')) return;
    var style = document.createElement('style');
    style.id = 'fs-styles';
    style.textContent =
      '.fs-overlay{position:fixed;inset:0;z-index:10000;display:flex;align-items:center;justify-content:center;padding:18px;background:rgba(5,7,10,.62);backdrop-filter:blur(6px)}' +
      '.fs-card{width:min(420px,100%);background:var(--theme-surface,#11151C);color:var(--theme-text,#F2F4F7);border:1px solid var(--theme-border,#2A313D);border-radius:18px;padding:22px;box-shadow:0 24px 60px rgba(0,0,0,.5);font-family:inherit}' +
      '.fs-card h3{margin:0 0 6px;font-size:1.08rem}.fs-card p{margin:0 0 14px;color:var(--theme-secondary,#C2C9D4);font-size:.86rem;line-height:1.5}' +
      '.fs-field{display:block;margin:0 0 12px;font-size:.8rem;color:var(--theme-secondary,#C2C9D4)}' +
      '.fs-field input{display:block;width:100%;box-sizing:border-box;margin-top:6px;padding:11px 12px;border-radius:10px;border:1px solid var(--theme-border,#2A313D);background:var(--theme-field,#0D1015);color:inherit;font:inherit;font-size:.95rem}' +
      '.fs-field input:focus{outline:2px solid var(--theme-focus,#C9D1DC);outline-offset:1px}' +
      '.fs-err{display:none;margin:0 0 12px;padding:9px 11px;border-radius:10px;background:rgba(239,68,68,.12);color:#fca5a5;font-size:.82rem}' +
      '.fs-actions{display:flex;gap:10px;justify-content:flex-end;margin-top:4px}' +
      '.fs-btn{border:1px solid var(--theme-border,#2A313D);background:transparent;color:inherit;border-radius:10px;padding:9px 16px;font:inherit;font-size:.86rem;cursor:pointer}' +
      '.fs-btn.primary{background:var(--theme-accent,#D3D9E2);color:var(--theme-on-accent,#0B0E13);border-color:transparent;font-weight:600}' +
      '.fs-btn:disabled{opacity:.6;cursor:default}.fs-link{background:none;border:0;padding:0;color:var(--theme-accent,#D3D9E2);text-decoration:underline;font:inherit;font-size:.8rem;cursor:pointer}' +
      '.fs-widget{display:flex;justify-content:center;min-height:70px;margin:0 0 12px}';
    document.head.appendChild(style);
  }

  /**
   * A small modal. options: { title, text, fields:[{name,label,type,autocomplete,inputmode}],
   * submitLabel, extra:{label,onClick}, onSubmit(values) -> Promise, mount(el) }.
   * Resolves with onSubmit's result, rejects when cancelled.
   */
  function securityDialog(options) {
    injectSecurityStyles();
    return new Promise(function (resolve, reject) {
      var overlay = document.createElement('div');
      overlay.className = 'fs-overlay';
      overlay.setAttribute('role', 'dialog');
      overlay.setAttribute('aria-modal', 'true');
      var card = document.createElement('form');
      card.className = 'fs-card';
      card.noValidate = true;
      var title = document.createElement('h3');
      title.textContent = options.title || 'Confirm it’s you';
      overlay.setAttribute('aria-label', title.textContent);
      var text = document.createElement('p');
      text.textContent = options.text || '';
      var err = document.createElement('div');
      err.className = 'fs-err';
      err.setAttribute('role', 'alert');
      card.appendChild(title);
      if (options.text) card.appendChild(text);
      card.appendChild(err);
      var inputs = {};
      (options.fields || []).forEach(function (f) {
        var label = document.createElement('label');
        label.className = 'fs-field';
        label.textContent = f.label;
        var input = document.createElement('input');
        input.type = f.type || 'text';
        input.name = f.name;
        if (f.autocomplete) input.autocomplete = f.autocomplete;
        if (f.inputmode) input.inputMode = f.inputmode;
        if (f.maxlength) input.maxLength = f.maxlength;
        label.appendChild(input);
        card.appendChild(label);
        inputs[f.name] = input;
      });
      var slot = document.createElement('div');
      card.appendChild(slot);
      var actions = document.createElement('div');
      actions.className = 'fs-actions';
      if (options.extra) {
        var extra = document.createElement('button');
        extra.type = 'button';
        extra.className = 'fs-link';
        extra.style.marginRight = 'auto';
        extra.textContent = options.extra.label;
        extra.addEventListener('click', function () { options.extra.onClick(api); });
        actions.appendChild(extra);
      }
      var cancel = document.createElement('button');
      cancel.type = 'button';
      cancel.className = 'fs-btn';
      cancel.textContent = 'Cancel';
      var submit = document.createElement('button');
      submit.type = 'submit';
      submit.className = 'fs-btn primary';
      submit.textContent = options.submitLabel || 'Continue';
      if (options.hideSubmit) submit.hidden = true;
      actions.appendChild(cancel);
      actions.appendChild(submit);
      card.appendChild(actions);
      overlay.appendChild(card);
      document.body.appendChild(overlay);

      var done = false;
      function close() { done = true; overlay.remove(); document.removeEventListener('keydown', onKey); }
      function onKey(e) { if (e.key === 'Escape') { close(); reject(new Error('cancelled')); } }
      var api = {
        error: function (message) { err.textContent = message || ''; err.style.display = message ? 'block' : 'none'; },
        text: function (message) { text.textContent = message; if (!text.parentNode) card.insertBefore(text, err); },
        finish: function (value) { if (!done) { close(); resolve(value); } },
        slot: slot,
        inputs: inputs
      };
      document.addEventListener('keydown', onKey);
      cancel.addEventListener('click', function () { close(); reject(new Error('cancelled')); });
      card.addEventListener('submit', function (e) {
        e.preventDefault();
        var values = {};
        Object.keys(inputs).forEach(function (k) { values[k] = inputs[k].value; });
        api.error('');
        submit.disabled = true;
        Promise.resolve(options.onSubmit ? options.onSubmit(values, api) : values).then(function (result) {
          api.finish(result);
        }, function (e2) {
          submit.disabled = false;
          api.error(e2 && e2.message ? e2.message : 'Something went wrong.');
        });
      });
      if (options.mount) options.mount(api);
      var first = card.querySelector('input');
      setTimeout(function () { if (first) first.focus(); else submit.focus(); }, 30);
    });
  }

  function postJson(path, body) {
    return nativeFetch(API_BASE + path, {
      method: 'POST', credentials: 'include',
      headers: { 'Content-Type': 'application/json', 'X-Requested-With': 'fetch' },
      body: JSON.stringify(body || {})
    }).then(function (res) {
      return res.json().catch(function () { return {}; }).then(function (data) {
        if (!res.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'Something went wrong.');
        return data;
      });
    });
  }

  var confirming = null;
  /** Ask for the password (or an emailed code) and open a 10-minute "confirmed" window. */
  function confirmIdentity(reason) {
    if (confirming) return confirming;
    confirming = nativeFetch(API_BASE + '/auth/reauth', { credentials: 'include', headers: { 'X-Requested-With': 'fetch' } })
      .then(function (r) { return r.ok ? r.json() : { method: 'password' }; }, function () { return { method: 'password' }; })
      .then(function (status) {
        var useCode = status.method === 'code';
        function sendCode(api) {
          return postJson('/auth/reauth/code').then(function () {
            api.text('We emailed you a 6-digit code. Enter it to continue.');
          }, function (e) { api.error(e.message); });
        }
        return securityDialog({
          title: 'Confirm it’s you',
          text: (reason || 'This is a sensitive change, so please confirm it’s you.') +
            (useCode ? ' We’ll email you a code.' : ''),
          fields: useCode
            ? [{ name: 'code', label: 'Code from your email', autocomplete: 'one-time-code', inputmode: 'numeric', maxlength: 6 }]
            : [{ name: 'password', label: 'Your password', type: 'password', autocomplete: 'current-password' }],
          submitLabel: 'Confirm',
          extra: useCode ? { label: 'Send a new code', onClick: sendCode } : {
            label: 'Email me a code instead',
            onClick: function (api) {
              var field = api.inputs.password.parentNode;
              field.firstChild.textContent = 'Code from your email';
              api.inputs.password.type = 'text';
              api.inputs.password.value = '';
              api.inputs.password.autocomplete = 'one-time-code';
              api.inputs.password.inputMode = 'numeric';
              api.inputs.password.dataset.code = '1';
              sendCode(api);
            }
          },
          mount: function (api) { if (useCode) sendCode(api); },
          onSubmit: function (values, api) {
            var asCode = useCode || (api.inputs.password && api.inputs.password.dataset.code);
            var value = (values.code || values.password || '').trim();
            if (!value) return Promise.reject(new Error(asCode ? 'Enter the code from your email.' : 'Enter your password.'));
            return postJson('/auth/reauth', asCode ? { code: value } : { password: values.password });
          }
        });
      })
      .then(function (r) { confirming = null; return r; }, function (e) { confirming = null; throw e; });
    return confirming;
  }

  var turnstileScript = null;
  function loadTurnstile() {
    if (!turnstileScript) {
      turnstileScript = new Promise(function (resolve, reject) {
        var s = document.createElement('script');
        s.src = 'https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit';
        s.async = true;
        s.onload = function () { resolve(window.turnstile); };
        s.onerror = function () { turnstileScript = null; reject(new Error('The check could not load. Check your connection.')); };
        document.head.appendChild(s);
      });
    }
    return turnstileScript;
  }

  /** Resolve with a Cloudflare Turnstile token, or '' when the bot check is off. */
  function humanToken(reason) {
    return loadSecurityConfig().then(function (cfg) {
      if (!cfg || !cfg.turnstile_site_key) return '';
      return loadTurnstile().then(function (turnstile) {
        return securityDialog({
          title: 'Quick check',
          text: reason || 'Please confirm you’re a person. This keeps bots out of Finace.',
          hideSubmit: true,
          mount: function (api) {
            api.slot.className = 'fs-widget';
            turnstile.render(api.slot, {
              sitekey: cfg.turnstile_site_key,
              theme: document.documentElement.getAttribute('data-theme') === 'light' ? 'light' : 'dark',
              callback: function (token) { api.finish(token); },
              'error-callback': function () { api.error('The check failed. Please try again.'); }
            });
          }
        });
      });
    });
  }

  function proveHuman() {
    return humanToken('Please confirm you’re a person to chat as a guest.').then(function (token) {
      if (!token) return null;
      return postJson('/auth/human', { token: token });
    });
  }

  /** Look at a 403 and, if it's a security prompt, ask the user and retry once. */
  function handleSecurityPrompt(response, input, init, replayable) {
    if (response.status !== 403 || !replayable) return response;
    var retry = function () { return nativeFetch(input, buildInit(input, init, getUser())); };
    if (response.headers.get('X-Reauth-Required')) {
      return confirmIdentity().then(retry, function () { return response; });
    }
    if (response.headers.get('X-Human-Check-Required')) {
      return proveHuman().then(retry, function () { return response; });
    }
    return response;
  }

  window.finaceSecurity = {
    confirmIdentity: confirmIdentity,
    humanToken: humanToken,
    dialog: securityDialog,
    config: loadSecurityConfig
  };

  /** Confirm the cookie session is still valid (used by the sign-in page). */
  function checkSession() {
    return window.fetch(API_BASE + '/auth/me').then(function (response) {
      if (!response.ok) return null;
      return response.json();
    }).catch(function () { return null; });
  }

  window.finaceAuth = {
    getUser: getUser,
    setUser: setUser,
    clearUser: clearUser,
    logout: logout,
    userKey: userKey,
    refresh: refreshSession,
    checkSession: checkSession,
    apiBase: API_BASE
  };

  /* ── UI helpers ──────────────────────────────────────── */
  function escapeHtml(value) {
    return String(value == null ? '' : value).replace(/[&<>"']/g, function (ch) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[ch];
    });
  }

  /** One consistent "you're browsing as a guest" banner for every page. */
  function showGuestBanner(message, options) {
    if (document.getElementById('guest-banner')) return null;
    var opts = options || {};
    var mount = document.querySelector(opts.mount || '.main') || document.body;
    var banner = document.createElement('div');
    banner.id = 'guest-banner';
    banner.className = 'finace-guest-banner';
    banner.setAttribute('role', 'status');

    var icon = document.createElement('span');
    icon.className = 'finace-guest-banner__icon';
    icon.setAttribute('aria-hidden', 'true');
    icon.innerHTML = '<svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><circle cx="10" cy="7" r="3.2"/><path d="M3.8 17c.9-3 3.3-4.6 6.2-4.6s5.3 1.6 6.2 4.6"/></svg>';

    var text = document.createElement('span');
    text.className = 'finace-guest-banner__text';
    text.textContent = message;

    var cta = document.createElement('a');
    cta.className = 'finace-guest-banner__cta';
    cta.href = 'auth.html';
    cta.textContent = opts.cta || 'Sign in';

    var close = document.createElement('button');
    close.type = 'button';
    close.className = 'finace-guest-banner__close';
    close.setAttribute('aria-label', 'Dismiss');
    close.innerHTML = '<svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" aria-hidden="true"><path d="M5.5 5.5l9 9M14.5 5.5l-9 9"/></svg>';
    close.addEventListener('click', function () { banner.remove(); });

    banner.append(icon, text, cta, close);
    mount.prepend(banner);
    return banner;
  }

  window.finaceUI = { escapeHtml: escapeHtml, showGuestBanner: showGuestBanner };
})();

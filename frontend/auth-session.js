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
 *  - finaceUI.escapeHtml / finaceUI.showGuestBanner.
 */
(function () {
  'use strict';
  var nativeFetch = window.fetch.bind(window);
  var LOCAL_HOSTS = ['localhost', '127.0.0.1', '[::1]', ''];

  /* ── API base ─────────────────────────────────────────── */
  function resolveApiBase() {
    var configured = '';
    try { configured = window.FINACE_API_BASE || localStorage.getItem('finace_api_base') || ''; } catch (_) {}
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

  function refreshSession() {
    if (!refreshing) {
      refreshing = nativeFetch(API_BASE + '/auth/refresh', {
        method: 'POST',
        credentials: 'include',
        headers: { 'X-Requested-With': 'fetch' }
      }).then(function (response) {
        return response.ok;
      }, function () { return false; }).then(function (ok) {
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

  window.fetch = function (input, init) {
    var requestUrl;
    try {
      requestUrl = new URL(typeof input === 'string' ? input : input.url, window.location.href);
    } catch (_) {
      return nativeFetch(input, init);
    }
    if (!isApiRequest(requestUrl)) return nativeFetch(input, init);

    var user = getUser();
    var replayable = !(input instanceof Request);
    return nativeFetch(input, buildInit(input, init, user)).then(function (response) {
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

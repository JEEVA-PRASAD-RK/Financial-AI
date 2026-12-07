/**
 * layout.js — the shared app shell, so every page shows the same sidebar.
 *
 *  - Builds the sidebar menu from one list (add a page here once, it shows
 *    up everywhere) and marks the current page.
 *  - Fills the sidebar user card (avatar, name, email, Logout) for whoever is
 *    signed in, using the shared .sb-* classes, whatever ids a page uses.
 *  - Registers the service worker so Finace can be installed as an app.
 *
 * Load after auth-session.js. Pages may still run their own sidebar code;
 * this only sets the same values.
 */
(function () {
  'use strict';

  var ICONS = {
    home: '<path d="m3 8 7-5 7 5v8a1 1 0 0 1-1 1h-4v-5H8v5H4a1 1 0 0 1-1-1z"/>',
    dashboard: '<rect x="3" y="3" width="5" height="5" rx="1"/><rect x="12" y="3" width="5" height="5" rx="1"/><rect x="3" y="12" width="5" height="5" rx="1"/><rect x="12" y="12" width="5" height="5" rx="1"/>',
    transactions: '<path d="M4 6h12M4 10h12M4 14h7"/><path d="m14 13 2 2 2-2"/><path d="M16 9v6"/>',
    investments: '<path d="M3 15.5 7.2 11l3 2.5L17 6"/><path d="M12.5 6H17v4.5"/>',
    suggestions: '<path d="m10 2 1.7 5.3L17 9l-5.3 1.7L10 16l-1.7-5.3L3 9l5.3-1.7z"/><path d="m16 13 .8 2.2L19 16l-2.2.8L16 19l-.8-2.2L13 16l2.2-.8z"/>',
    networth: '<path d="M10 3v13M5 5h10M6 5l-3 6h6zM14 5l-3 6h6zM7 17h6"/>',
    notifications: '<path d="M5 8a5 5 0 0 1 10 0c0 6 2 6 2 7H3c0-1 2-1 2-7M8 17a2 2 0 0 0 4 0"/>',
    challenges: '<path d="M10 2.5c.6 2.6 3.5 4 3.5 7.4A3.5 3.5 0 0 1 10 13.4a3.5 3.5 0 0 1-3.5-3.5c0-1.3.6-2.3 1.4-3.1.2 1.3.9 2 1.7 2.2C9 7 9.2 4.6 10 2.5z"/><path d="M6 15.5h8M7.5 18h5"/>',
    tools: '<path d="M12.5 3.5a3.5 3.5 0 0 0-4.6 4.4L3.4 12.4a1.6 1.6 0 0 0 2.2 2.2l4.5-4.5a3.5 3.5 0 0 0 4.4-4.6l-2.1 2.1-1.8-.4-.4-1.8z"/>',
    team: '<path d="M3 16V9M8 16V4M13 16v-5M17 16V7"/>',
    household: '<circle cx="7.5" cy="7" r="2.6"/><circle cx="13.5" cy="7.8" r="2.1"/><path d="M2.8 16c.6-2.8 2.4-4.2 4.7-4.2s4.1 1.4 4.7 4.2M12 12.2c2.3-.3 4.4.9 5.2 3.8"/>',
    chat: '<path d="M4 4.5A2.5 2.5 0 0 1 6.5 2h7A2.5 2.5 0 0 1 16 4.5v6a2.5 2.5 0 0 1-2.5 2.5H9l-4 3v-3.5a2.5 2.5 0 0 1-1-2z"/><path d="M7 6.5h6M7 9.5h4"/>'
  };

  var NAV = [
    { href: 'Home.html', label: 'Home', icon: 'home' },
    { href: 'dashboard.html', label: 'Dashboard', icon: 'dashboard' },
    { href: 'transactions.html', label: 'Transactions', icon: 'transactions' },
    { href: 'investment.html', label: 'Investments', icon: 'investments', also: ['investment-detail.html'] },
    { href: 'suggestions.html', label: 'Suggestions', icon: 'suggestions' },
    { href: 'networth.html', label: 'Net Worth', icon: 'networth' },
    { href: 'challenges.html', label: 'Challenges', icon: 'challenges', also: ['wrapped.html'] },
    { href: 'household.html', label: 'Household', icon: 'household' },
    { href: 'tools.html', label: 'Tools', icon: 'tools', also: ['tax.html', 'cards.html', 'split.html', 'calculators.html'] },
    { href: 'Notifications.html', label: 'Notifications', icon: 'notifications' },
    { href: 'index.html', label: 'AI Chatbot', icon: 'chat' }
  ];

  function currentPage() {
    var name = location.pathname.split('/').pop() || 'index.html';
    return name.toLowerCase();
  }

  function renderNav() {
    var nav = document.querySelector('.sidebar .sb-nav');
    if (!nav || nav.hasAttribute('data-static')) return;
    var page = currentPage();
    var html = '<div class="sb-section">Menu</div>';
    NAV.forEach(function (item) {
      var pages = [item.href].concat(item.also || []).map(function (p) { return p.toLowerCase(); });
      var active = pages.indexOf(page) !== -1;
      html += '<a class="nav-item' + (active ? ' active' : '') + '" href="' + item.href + '"' +
        (active ? ' aria-current="page"' : '') + '>' +
        '<svg class="nav-icon" viewBox="0 0 20 20" aria-hidden="true">' + ICONS[item.icon] + '</svg>' +
        item.label + '</a>';
    });
    nav.innerHTML = html;
    var activeItem = nav.querySelector('.nav-item.active');
    // On phones the menu scrolls sideways; keep the current page in view.
    if (activeItem && nav.scrollWidth > nav.clientWidth) {
      nav.scrollLeft = Math.max(0, activeItem.offsetLeft - 12);
    }
  }

  function initialsOf(user) {
    if (user.initials) return user.initials;
    var name = user.fullName || user.name || user.email || '';
    return name.split(/\s+/).filter(Boolean).map(function (w) { return w[0]; }).join('').toUpperCase().slice(0, 2) || '?';
  }

  function renderUser() {
    var card = document.querySelector('.sidebar .sb-user');
    if (!card || !window.finaceAuth) return;
    var user = window.finaceAuth.getUser();
    var avatar = card.querySelector('.sb-av');
    var name = card.querySelector('.sb-uname');
    var email = card.querySelector('.sb-uemail');
    var logout = card.querySelector('.sb-logout');
    if (user && user.id != null) {
      if (avatar) avatar.textContent = initialsOf(user);
      if (name) name.textContent = user.fullName || user.name || 'My account';
      if (email) email.textContent = user.email || '';
      if (logout) {
        logout.style.display = '';
        logout.hidden = false;
        logout.onclick = function (event) {
          event.preventDefault();
          logout.disabled = true;
          window.finaceAuth.logout();
        };
      }
    } else {
      if (avatar) avatar.textContent = 'G';
      if (name) name.textContent = 'Guest';
      if (email) email.textContent = 'Not logged in';
      if (logout) logout.style.display = 'none';
    }
  }

  function registerServiceWorker() {
    if (!('serviceWorker' in navigator) || !window.isSecureContext) return;
    window.addEventListener('load', function () {
      navigator.serviceWorker.register('sw.js').catch(function () {});
    });
  }

  // Team members (admins) also get a link to the team dashboard.
  function addTeamLink() {
    var user = window.finaceAuth && window.finaceAuth.getUser();
    if (!user || user.id == null || !window.FINACE_API_BASE) return;
    fetch(window.FINACE_API_BASE + '/admin/me').then(function (r) { return r.ok ? r.json() : null; }).then(function (d) {
      if (!d || !d.admin || NAV.some(function (n) { return n.href === 'admin.html'; })) return;
      NAV.push({ href: 'admin.html', label: 'Team', icon: 'team' });
      renderNav();
    }).catch(function () {});
  }

  // Slide-in menu: the sidebar waits off-screen (theme-common.css) and a
  // floating ☰ button under the logo opens it. Escape, the ✕ button or a click
  // on the dimmed page closes it; keyboard focus stays inside while it's open.
  var BARS = '<svg viewBox="0 0 20 20" aria-hidden="true"><path d="M3 5h14M3 10h14M3 15h14"/></svg>';
  var CROSS = '<svg viewBox="0 0 20 20" aria-hidden="true"><path d="M5 5l10 10M15 5 5 15"/></svg>';

  function initDrawer() {
    var sidebar = document.querySelector('aside.sidebar');
    if (!sidebar || sidebar.hasAttribute('data-drawer')) return;
    sidebar.setAttribute('data-drawer', '');
    if (!sidebar.id) sidebar.id = 'finace-menu';
    sidebar.setAttribute('aria-label', 'Menu');
    sidebar.setAttribute('inert', '');
    var root = document.documentElement;
    var host = sidebar.parentNode;

    var brand = document.createElement('a');
    brand.className = 'nav-brand';
    brand.href = 'Home.html';
    brand.setAttribute('aria-label', 'Finace home');
    var logo = sidebar.querySelector('img[data-theme-logo]') || sidebar.querySelector('.sb-icon img');
    if (logo) {
      var copy = logo.cloneNode(false);
      copy.alt = '';
      brand.appendChild(copy);
    } else {
      brand.textContent = 'F';
    }

    var fab = document.createElement('button');
    fab.type = 'button';
    fab.className = 'nav-fab';
    fab.setAttribute('aria-label', 'Open menu');
    fab.setAttribute('aria-controls', sidebar.id);
    fab.setAttribute('aria-expanded', 'false');
    fab.innerHTML = BARS;

    var scrim = document.createElement('div');
    scrim.className = 'nav-scrim';
    scrim.setAttribute('aria-hidden', 'true');

    var close = document.createElement('button');
    close.type = 'button';
    close.className = 'sb-close';
    close.setAttribute('aria-label', 'Close menu');
    close.innerHTML = CROSS;
    var head = sidebar.querySelector('.sb-brand');
    if (head) head.appendChild(close);
    else sidebar.insertBefore(close, sidebar.firstChild);

    // Same parent as the sidebar, so they share its stacking order.
    host.insertBefore(scrim, sidebar);
    host.insertBefore(fab, scrim);
    host.insertBefore(brand, fab);

    function isOpen() { return root.classList.contains('nav-open'); }
    function focusables() {
      return Array.prototype.filter.call(
        sidebar.querySelectorAll('a[href], button:not([disabled]), input, select, textarea, [tabindex]:not([tabindex="-1"])'),
        function (el) { return el.offsetParent !== null || el === close; });
    }
    function open() {
      root.classList.add('nav-open');
      sidebar.removeAttribute('inert');
      fab.setAttribute('aria-expanded', 'true');
      var target = sidebar.querySelector('.nav-item.active') || focusables()[0];
      if (target) setTimeout(function () { target.focus({ preventScroll: true }); }, 30);
    }
    function shut(returnFocus) {
      if (!isOpen()) return;
      root.classList.remove('nav-open');
      sidebar.setAttribute('inert', '');
      fab.setAttribute('aria-expanded', 'false');
      if (returnFocus) fab.focus({ preventScroll: true });
    }

    fab.addEventListener('click', function () { if (isOpen()) shut(true); else open(); });
    close.addEventListener('click', function () { shut(true); });
    scrim.addEventListener('click', function () { shut(true); });
    document.addEventListener('keydown', function (event) {
      if (!isOpen()) return;
      if (event.key === 'Escape') { event.preventDefault(); shut(true); return; }
      if (event.key !== 'Tab') return;
      var items = focusables();
      if (!items.length) return;
      var first = items[0], last = items[items.length - 1];
      if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last.focus(); }
      else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus(); }
      else if (!sidebar.contains(document.activeElement)) { event.preventDefault(); first.focus(); }
    });
    // Coming back with the browser's Back button can restore the open state from cache.
    window.addEventListener('pageshow', function () { shut(false); });
  }

  function init() {
    renderNav();
    renderUser();
    initDrawer();
    addTeamLink();
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
  else init();
  registerServiceWorker();

  window.finaceLayout = { refreshUser: renderUser, nav: NAV };
})();

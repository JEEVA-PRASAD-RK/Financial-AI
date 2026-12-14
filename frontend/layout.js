/**
 * layout.js — the shared app shell, so every page shows the same sidebar.
 *
 *  - Builds the sidebar menu from one list (add a page here once, it shows
 *    up everywhere): a few rows, some of which fold open to show their pages.
 *    The current page is marked and its group starts open.
 *  - Puts the card logo at the top left. It has a dark and a light face and
 *    flips when the theme changes; opening the menu slides the Finace name
 *    out from behind it, closing the menu takes the name back in.
 *  - Fills the foot of the menu (profile, notifications, log out) for whoever
 *    is signed in, using the shared .sb-* classes, whatever ids a page uses.
 *  - Registers the service worker so Finace can be installed as an app, and
 *    shows "Install app" when the browser allows it.
 *  - Loads finace-haptics.js and finace-quick.js (Ctrl+K).
 *
 * Load after auth-session.js. Pages may still run their own sidebar code;
 * this only sets the same values.
 */
(function () {
  'use strict';

  var ICONS = {
    home: '<path d="m3 8 7-5 7 5v8a1 1 0 0 1-1 1h-4v-5H8v5H4a1 1 0 0 1-1-1z"/>',
    money: '<path d="M3 6h12a2 2 0 0 1 2 2v7a2 2 0 0 1-2 2H4a1 1 0 0 1-1-1z"/><path d="M3 6l10-3v3M13.5 11.5h.01"/>',
    grow: '<path d="M3 15.5 7.2 11l3 2.5L17 6"/><path d="M12.5 6H17v4.5"/>',
    plan: '<rect x="3" y="4" width="14" height="13" rx="2"/><path d="M3 8.5h14M7 2.5v3M13 2.5v3"/>',
    ai: '<path d="m10 2 1.7 5.3L17 9l-5.3 1.7L10 16l-1.7-5.3L3 9l5.3-1.7z"/>',
    team: '<path d="M3 16V9M8 16V4M13 16v-5M17 16V7"/>',
    bell: '<path d="M5 8a5 5 0 0 1 10 0c0 6 2 6 2 7H3c0-1 2-1 2-7M8 17a2 2 0 0 0 4 0"/>',
    logout: '<path d="M8 4H5a1 1 0 0 0-1 1v10a1 1 0 0 0 1 1h3M12.5 13.5 16 10l-3.5-3.5M16 10H8"/>',
    chevron: '<path d="m5 7.5 5 5 5-5"/>',
    install: '<path d="M10 3v9M6.5 8.5 10 12l3.5-3.5M4 16.5h12"/>',
    bars: '<path d="M3 5h14M3 10h14M3 15h14"/>',
    cross: '<path d="M5 5l10 10M15 5 5 15"/>'
  };
  function icon(name, cls) {
    return '<svg class="' + (cls || 'nav-ic') + '" viewBox="0 0 20 20" aria-hidden="true">' + ICONS[name] + '</svg>';
  }

  // A row is either a page (href) or a group of pages (items). "also" lists
  // pages that count as that entry without having their own place in the menu.
  var NAV = [
    { href: 'Home.html', label: 'Home', icon: 'home', also: ['checkin.html'] },
    { label: 'My money', icon: 'money', items: [
      { href: 'dashboard.html', label: 'Dashboard' },
      { href: 'transactions.html', label: 'Transactions' },
      { href: 'networth.html', label: 'Net worth' }
    ] },
    { label: 'Grow', icon: 'grow', items: [
      { href: 'investment.html', label: 'Investments', also: ['investment-detail.html'] },
      { href: 'suggestions.html', label: 'Suggestions' }
    ] },
    { label: 'Plan', icon: 'plan', items: [
      { href: 'challenges.html', label: 'Challenges', also: ['wrapped.html'] },
      { href: 'household.html', label: 'Household' },
      { href: 'tools.html', label: 'Tools', also: ['tax.html', 'cards.html', 'split.html', 'calculators.html'] }
    ] },
    { href: 'index.html', label: 'AI Advisor', icon: 'ai' }
  ];

  function currentPage() {
    var name = location.pathname.split('/').pop() || 'index.html';
    return name.toLowerCase();
  }

  function isCurrent(item) {
    var page = currentPage();
    return [item.href].concat(item.also || []).some(function (p) { return p.toLowerCase() === page; });
  }

  function linkHtml(item) {
    var active = isCurrent(item);
    return '<a class="nav-row' + (active ? ' active' : '') + '" href="' + item.href + '"' + (active ? ' aria-current="page"' : '') + '>' +
      (item.icon ? icon(item.icon) : '') + '<span>' + item.label + '</span></a>';
  }

  function renderNav() {
    var nav = document.querySelector('.sidebar .sb-nav');
    if (!nav || nav.hasAttribute('data-static')) return;
    nav.innerHTML = '<ul class="nav-list">' + NAV.map(function (item, i) {
      if (!item.items) return '<li>' + linkHtml(item) + '</li>';
      var open = item.items.some(isCurrent);
      return '<li><button class="nav-row nav-group" type="button" aria-expanded="' + open + '" aria-controls="nav-sub-' + i + '">' +
        icon(item.icon) + '<span>' + item.label + '</span>' + icon('chevron', 'nav-chev') + '</button>' +
        '<div class="nav-fold' + (open ? ' on' : '') + '" id="nav-sub-' + i + '"><div><ul class="nav-sub">' +
        item.items.map(function (sub) { return '<li>' + linkHtml(sub) + '</li>'; }).join('') + '</ul></div></div></li>';
    }).join('') + '</ul>';
    // One group open at a time, so the menu always fits without scrolling.
    nav.onclick = function (event) {
      var group = event.target.closest('.nav-group');
      if (!group) return;
      var opening = group.getAttribute('aria-expanded') !== 'true';
      nav.querySelectorAll('.nav-group').forEach(function (other) {
        var on = other === group && opening;
        other.setAttribute('aria-expanded', String(on));
        document.getElementById(other.getAttribute('aria-controls')).classList.toggle('on', on);
      });
    };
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
    var signedIn = !!(user && user.id != null);
    var view = card.querySelector('.sb-view');
    if (view) view.textContent = signedIn ? 'View profile' : 'Sign in';
    if (name && name.tagName === 'A') name.href = signedIn ? 'profile.html' : 'auth.html';
    if (avatar && avatar.tagName === 'A') avatar.href = signedIn ? 'profile.html' : 'auth.html';
    if (signedIn) {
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

  // The foot of the menu: profile (the whole row is the link), bell, log out.
  function initFoot() {
    var card = document.querySelector('.sidebar .sb-user');
    if (!card || card.querySelector('.sb-view')) return;
    var copy = card.querySelector('.sb-profile-copy');
    if (copy) {
      var view = document.createElement('div');
      view.className = 'sb-view';
      copy.appendChild(view);
    }
    var bell = document.createElement('a');
    bell.className = 'sb-tool sb-bell';
    bell.href = 'Notifications.html';
    bell.title = 'Notifications';
    bell.setAttribute('aria-label', 'Notifications');
    if (currentPage() === 'notifications.html') { bell.classList.add('active'); bell.setAttribute('aria-current', 'page'); }
    bell.innerHTML = icon('bell');
    var logout = card.querySelector('.sb-logout');
    if (logout) {
      logout.classList.add('sb-tool');
      logout.title = 'Log out';
      logout.setAttribute('aria-label', 'Log out');
      logout.innerHTML = icon('logout');
    }
    card.insertBefore(bell, logout);
    if (currentPage() === 'profile.html') {
      var name = card.querySelector('.sb-uname');
      if (name) name.setAttribute('aria-current', 'page');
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
  var LOGO = { dark: 'assets/brand/finace-logo-dark.png', light: 'assets/brand/finace-logo-light.png' };

  // The logo is one element that never moves: both faces are always there and
  // CSS turns it round when html[data-theme] changes.
  function makeBrand() {
    var brand = document.createElement('a');
    brand.className = 'nav-brand';
    brand.href = 'Home.html';
    brand.setAttribute('aria-label', 'Finace home');
    brand.innerHTML = '<span class="logo-tilt"><span class="logo-flip">' +
      '<img class="logo-dark" src="' + LOGO.dark + '" alt=""><img class="logo-light" src="' + LOGO.light + '" alt=""></span></span>';
    return brand;
  }
  function makeWord() {
    var word = document.createElement('div');
    word.className = 'nav-word';
    word.setAttribute('aria-hidden', 'true');
    word.innerHTML = '<div class="nav-word-name nn-display">' + 'Finace'.split('').map(function (letter, i) {
      return '<span class="nn-display" style="--n:' + i + '">' + letter + '</span>';
    }).join('') + '</div><div class="nav-word-sub">Smart Finance Assistant</div>';
    return word;
  }

  function initDrawer() {
    var sidebar = document.querySelector('aside.sidebar');
    if (!sidebar || sidebar.hasAttribute('data-drawer')) return;
    sidebar.setAttribute('data-drawer', '');
    if (!sidebar.id) sidebar.id = 'finace-menu';
    sidebar.setAttribute('aria-label', 'Menu');
    sidebar.setAttribute('inert', '');
    var root = document.documentElement;
    var host = sidebar.parentNode;

    var brand = makeBrand();
    var word = makeWord();

    var fab = document.createElement('button');
    fab.type = 'button';
    fab.className = 'nav-fab';
    fab.setAttribute('aria-label', 'Open menu');
    fab.setAttribute('aria-controls', sidebar.id);
    fab.setAttribute('aria-expanded', 'false');
    fab.innerHTML = icon('bars');

    var scrim = document.createElement('div');
    scrim.className = 'nav-scrim';
    scrim.setAttribute('aria-hidden', 'true');

    var close = document.createElement('button');
    close.type = 'button';
    close.className = 'sb-close';
    close.setAttribute('aria-label', 'Close menu');
    close.innerHTML = icon('cross');
    sidebar.insertBefore(close, sidebar.firstChild);

    // Same parent as the sidebar, so they share its stacking order.
    host.insertBefore(scrim, sidebar);
    host.insertBefore(fab, scrim);
    host.insertBefore(brand, fab);
    host.insertBefore(word, fab);

    // A small nudge of the card as it deals the name out or takes it back.
    function nudge(kind) {
      brand.classList.remove('deal', 'take');
      void brand.offsetWidth;
      brand.classList.add(kind);
    }
    // On phones the page scrolls under the logo, so it steps aside.
    // Some pages scroll inside their main column instead of the window.
    function onScroll(event) {
      var box = event && event.target && event.target !== document ? event.target : null;
      if (box && !(box.matches && box.matches('.main, main, .main-content, .content'))) return;
      root.classList.toggle('nav-scrolled', (box ? box.scrollTop : window.scrollY) > 24);
    }
    document.addEventListener('scroll', onScroll, { passive: true, capture: true });
    onScroll();
    // The header moves down when the sign-in strip appears above it.
    var header = document.querySelector('.top-nav');
    if (header && window.ResizeObserver) {
      new ResizeObserver(function () {
        root.style.setProperty('--head-y', Math.max(0, Math.round(header.getBoundingClientRect().top + window.scrollY)) + 10 + 'px');
      }).observe(header.parentElement);
    }

    function isOpen() { return root.classList.contains('nav-open'); }
    function focusables() {
      return Array.prototype.filter.call(
        sidebar.querySelectorAll('a[href], button:not([disabled]), input, select, textarea, [tabindex]:not([tabindex="-1"])'),
        function (el) { return el.getClientRects().length && getComputedStyle(el).visibility !== 'hidden'; });
    }
    function open() {
      root.classList.add('nav-open');
      sidebar.removeAttribute('inert');
      fab.setAttribute('aria-expanded', 'true');
      nudge('deal');
      var target = sidebar.querySelector('.nav-row.active') || focusables()[0];
      if (target) setTimeout(function () { target.focus({ preventScroll: true }); }, 30);
    }
    function shut(returnFocus) {
      if (!isOpen()) return;
      root.classList.remove('nav-open');
      nudge('take');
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

  // "Install app": Chrome and Edge tell us when it's possible; an iPhone never
  // does, but there it works through the Share button.
  var installEvent = null;
  var installed = matchMedia('(display-mode: standalone)').matches || navigator.standalone === true;
  var iphone = /iPhone|iPad|iPod/.test(navigator.userAgent);
  function renderInstall() {
    var nav = document.querySelector('.sidebar .sb-nav');
    var old = document.querySelector('.nav-install');
    if (old) old.remove();
    if (!nav || installed || (!installEvent && !iphone)) return;
    var row = document.createElement('button');
    row.type = 'button';
    row.className = 'nav-row nav-install';
    row.innerHTML = icon('install') + '<span>Install app</span>';
    row.addEventListener('click', function () {
      if (!installEvent) { alert('In Safari, tap the Share button, then "Add to Home Screen".'); return; }
      installEvent.prompt();
      installEvent.userChoice.then(function () { installEvent = null; renderInstall(); });
    });
    nav.insertAdjacentElement('afterend', row);
  }
  window.addEventListener('beforeinstallprompt', function (event) { event.preventDefault(); installEvent = event; renderInstall(); });
  window.addEventListener('appinstalled', function () { installed = true; renderInstall(); });

  // Helpers every page with the menu has: vibration first, quick add uses it.
  function loadShared() {
    ['finace-haptics.js', 'finace-quick.js'].forEach(function (src) {
      var script = document.createElement('script');
      script.src = src;
      script.async = false;
      document.head.appendChild(script);
    });
  }

  function init() {
    renderNav();
    renderInstall();
    loadShared();
    initFoot();
    renderUser();
    initDrawer();
    addTeamLink();
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
  else init();
  registerServiceWorker();

  window.finaceLayout = { refreshUser: renderUser, nav: NAV };
})();

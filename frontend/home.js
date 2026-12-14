/**
 * home.js — the Home page: only the highlights, one screen.
 *
 *   greeting and "safe to spend today" · daily check-in · Get started · Finace Score, spent, net worth, next bill ·
 *   streak, weekly challenge, festival · one tip
 *
 * Every card starts as "—" and fills in when its own request comes back, so
 * one slow or failed request never holds up the rest.
 */
(function () {
  'use strict';
  var API = window.FINACE_API_BASE || 'http://127.0.0.1:8000';
  var currentUser = window.finaceAuth ? window.finaceAuth.getUser() : null;
  var signedIn = !!(currentUser && currentUser.id != null);
  var $ = function (id) { return document.getElementById(id); };
  function esc(v) {
    return String(v == null ? '' : v).replace(/[&<>"']/g, function (c) { return '&#' + c.charCodeAt(0) + ';'; });
  }
  function ic(name) { return '<svg class="ico" aria-hidden="true"><use href="#' + name + '"/></svg>'; }
  function numeric(value) { if (value === null || value === undefined || value === '') return null; var n = Number(value); return Number.isFinite(n) ? n : null; }
  function inr(value) { var n = numeric(value); return n === null ? '—' : (n < 0 ? '−' : '') + '₹' + Math.round(Math.abs(n)).toLocaleString('en-IN'); }
  // Whole rupees up to a crore, then 1.25 Cr, so the figure always fits its card.
  function big(value) { var n = numeric(value); return n !== null && Math.abs(n) >= 1e7 ? (n < 0 ? '−' : '') + '₹' + (Math.abs(n) / 1e7).toFixed(2) + ' Cr' : inr(n); }
  function isoDay(d) { return d.toLocaleDateString('en-CA'); }
  function inDays(n) { return n <= 0 ? 'today' : n === 1 ? 'tomorrow' : 'in ' + n + ' days'; }
  function getJson(path) {
    return fetch(API + path).then(function (r) {
      if (!r.ok) throw new Error('Request failed (' + r.status + ') for ' + path);
      return r.json();
    });
  }
  function tryJson(path) { return getJson(path).catch(function (error) { console.warn('[Home]', error.message); return null; }); }
  function post(path, body) {
    return fetch(API + path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body || {}) })
      .then(function (r) { if (!r.ok) throw new Error('Request failed (' + r.status + ')'); return r.json(); });
  }

  // What visitors see before signing in; labelled as sample numbers.
  var SAMPLE = {
    pulse: { has_data: true, month: null, income: 85000, spent: 52340, net: 32660,
      budget: { limit: 60000, spent: 52340, pct: 87 }, festival: null,
      cards: [{ kind: 'good', title: '18% less on Food & Dining', body: '₹2,150 in the last week vs ₹2,620 the week before.' }] },
    safe: { ready: true, today: 840, per_day: 1040, spent_today: 200, left: 14560, days_left: 14, over_today: 0, limited_by: 'income', state: 'ok',
      parts: { income: 85000, income_usual: false, spent: 52340, bills: 5100, cards: 0, goals: 13000, goals_wanted: 13000, budget_left: null } },
    netWorth: 482000, netWorthNote: 'Up ₹12,400 this month',
    bill: { name: 'Netflix', amount: 649, days_left: 3 },
    score: { score: 742, band: 'Good', change: null, steps: [{ title: 'Get health cover', detail: 'One hospital bill can undo years of saving. Many families start with ₹5–10 lakh of cover.', gain: 54, actions: [{ label: 'How to choose', href: 'investment-detail.html?type=insurance' }] },
        { title: 'Put aside ₹2,900 a week', detail: 'In six months that covers 6 months of spending if money stops coming in.', gain: 48, actions: [{ label: 'Plan it', href: 'calculators.html' }] }],
      parts: { savings: { points: 135, max: 150 }, emergency: { points: 72, max: 120 }, debt: { points: 110, max: 120 }, insurance: { points: 45, max: 90 }, consistency: { points: 80, max: 120 } } }
  };

  /* ── Greeting ──────────────────────────────────────── */
  function renderGreeting() {
    var name = signedIn && [currentUser.fullName, currentUser.name, currentUser.username, currentUser.email].find(function (v) { return typeof v === 'string' && v.trim(); });
    var first = name ? name.trim().split(/[\s@]+/)[0] : '';
    if (first.length > 1 && first === first.toUpperCase()) first = first.charAt(0) + first.slice(1).toLowerCase();
    var hour = new Date().getHours();
    var hello = hour < 12 ? 'Good morning' : hour < 17 ? 'Good afternoon' : 'Good evening';
    if (window.finaceI18n) hello = window.finaceI18n.t(hello);
    $('greet').textContent = hello + (first ? ', ' + first : '');
    $('today-date').textContent = new Date().toLocaleDateString('en-IN', { weekday: 'long', day: 'numeric', month: 'long' });
  }

  /* ── The month: greeting figures, spent card, festival and tip ── */
  // The big figure is what's fine to spend today. Until Finace knows enough
  // for that, it's what is left of the month.
  var safe = null, month = null;
  function renderHello() {
    var ready = safe && safe.ready, note = signedIn ? '' : '<span class="hello-note">Sample numbers. <a href="auth.html">Sign in</a> to see yours.</span>';
    if (!ready) {
      if (month !== null) $('hello-month').innerHTML = month + note;
      return;
    }
    var after = safe.state === 'over' ? inr(-safe.left) + ' over this month'
      : safe.over_today > 0 ? inr(safe.over_today) + ' over for today'
      : inr(safe.left) + ' left for ' + (safe.days_left === 1 ? 'today' : safe.days_left + ' days');
    var open = $('safe-more').classList.contains('on');
    $('hello-month').innerHTML = '<button class="safe" id="safe" type="button" aria-expanded="' + open + '" aria-controls="safe-more">' +
      '<strong class="nn-num" data-countup>' + inr(safe.today) + '</strong><span>safe to spend today</span>' +
      '<svg class="hi chev" viewBox="0 0 20 20" aria-hidden="true"><path d="m5 7.5 5 5 5-5"/></svg></button><span class="safe-after">' + esc(after) + '</span>' + note;
    $('safe').addEventListener('click', function () {
      var on = this.getAttribute('aria-expanded') !== 'true';
      this.setAttribute('aria-expanded', String(on));
      $('safe-more').classList.toggle('on', on);
    });
    var p = safe.parts;
    $('safe-sum').innerHTML = [[p.income_usual ? 'Money in, as usual' : 'Money in', p.income], ['Spent so far', -p.spent], ['Bills still to come', -p.bills],
      ['Card bills', -p.cards], ['Kept for goals', -p.goals]].filter(function (r, i) { return i < 2 || r[1]; }).map(function (r) {
        return '<div><dt>' + r[0] + '</dt><dd>' + inr(r[1]) + '</dd></div>';
      }).join('') + '<div class="sum"><dt>Left this month</dt><dd>' + inr(safe.left) + '</dd></div>';
    $('safe-note').textContent = safe.state === 'over' ? 'Spending and bills are already more than the money coming in. Only buy what can\'t wait.'
      : (safe.limited_by === 'budgets' ? 'Your budgets have ' + inr(p.budget_left) + ' left, so they set the limit. ' : '') +
        'Spread over ' + safe.days_left + (safe.days_left === 1 ? ' day' : ' days') + ', that is ' + inr(safe.per_day) + ' a day' + (safe.spent_today ? '; you spent ' + inr(safe.spent_today) + ' today.' : '.') +
        (p.goals_wanted > p.goals ? ' Your goals need ' + inr(p.goals_wanted) + ' this month, more than fits. Give one a later date.' : '');
  }
  function loadSafe() { return tryJson('/insights/safe-to-spend').then(function (d) { if (d) { safe = d; renderHello(); } }); }

  /* ── The 10-second check-in ────────────────────────── */
  function loadCheckin() {
    return tryJson('/checkin').then(function (d) {
      var n = d && !d.done ? (d.cards || []).length : 0;
      $('checkin').hidden = !n;
      $('checkin-note').textContent = n === 1 ? '1 payment to look at' : n + ' payments to look at, about ' + Math.max(10, n * 3) + ' seconds';
    });
  }

  function renderPulse(p) {
    // Figures come from the newest month that has data, which may not be this one.
    var thisMonth = !p.month || p.month === isoDay(new Date()).slice(0, 7);
    var monthName = thisMonth ? '' : new Date(p.month + '-01T00:00:00').toLocaleDateString('en-IN', { month: 'long' });
    var when = thisMonth ? 'this month' : 'in ' + monthName;
    var net = p.net || 0;
    month = (p.has_data
      ? '<strong class="nn-num">' + inr(Math.abs(net)) + '</strong><span>' + esc((net < 0 ? 'overspent ' : 'left ') + when) + '</span>' +
        '<span class="hello-io"><span>' + inr(p.income || 0) + ' in</span><span>' + inr(p.spent || 0) + ' out</span></span>'
      : '<span>No money data yet this month</span>');
    renderHello();

    var budget = p.budget || {}, pct = numeric(budget.pct), room = (budget.limit || 0) - (budget.spent || 0);
    $('spent-label').textContent = thisMonth ? 'Spent this month' : 'Spent in ' + monthName;
    $('spent-val').textContent = big(p.spent || 0);
    $('spent-note').textContent = pct === null ? 'No budget set' : room >= 0 ? inr(room) + ' left in budget' : inr(-room) + ' over budget';
    $('spent-meter').hidden = pct === null;
    $('spent-meter').className = 'meter' + (pct >= 100 ? ' over' : pct >= 85 ? ' warn' : '');
    if (pct !== null) $('spent-meter').firstElementChild.style.width = Math.min(100, pct) + '%';

    var f = p.festival;
    $('festival').hidden = !f;
    $('deck').classList.toggle('no-festival', !f);
    if (f) {
      $('festival-title').textContent = f.festival + (f.days === 0 ? ' is today' : ' ' + inDays(f.days));
      $('festival-note').textContent = 'Save ' + inr(f.weekly) + ' a week for gifts';
    }

    // One tip. Bills and festivals have their own cards; "add a statement" is in Get started.
    var tip = p.has_data && (p.cards || []).find(function (c) { return c.kind !== 'festive' && c.icon !== '🔔'; });
    $('tip').hidden = !tip;
    if (!tip) return;
    var goal = tip.icon === '🎯', down = tip.kind === 'good';
    $('tip').className = 'hc tip ' + (tip.kind || 'info');
    $('tip-icon').setAttribute('d', down ? 'M3 6l4.2 4.5 3-2.5L17 14.5M12.5 14.5H17V10' : 'M3 14.5l4.2-4.5 3 2.5L17 6M12.5 6H17v4.5');
    $('tip-title').textContent = tip.title + '.';
    $('tip-body').textContent = tip.body;
    $('tip-link').textContent = goal ? 'Open goal' : 'See why';
    $('tip-link').href = goal ? 'dashboard.html' : 'transactions.html';
  }

  /* ── Net worth and the next bill ───────────────────── */
  function renderNetWorth(value, note) {
    $('nw-val').textContent = big(value);
    // Narrow phones have room for the amount only.
    $('nw-note').innerHTML = esc(note).replace(/ this month$/, '<span class="wide"> this month</span>');
  }
  function loadNetWorth() {
    var id = encodeURIComponent(currentUser.id);
    return Promise.all([tryJson('/networth/all?user_id=' + id), tryJson('/networth/history?user_id=' + id + '&days=62')]).then(function (res) {
      var now = res[0], points = (res[1] && res[1].points) || [];
      if (!now) { $('nw-note').textContent = 'Could not load'; return; }
      var value = numeric(now.net_worth) || 0;
      if (!numeric(now.total_assets) && !numeric(now.total_liabilities)) { renderNetWorth(0, 'Nothing added yet'); return; }
      // Compare with the last figure saved before this month began.
      var monthStart = isoDay(new Date()).slice(0, 8) + '01';
      var before = points.filter(function (p) { return p.date < monthStart; }).pop();
      var change = before ? value - before.net_worth : null;
      renderNetWorth(value, change === null ? 'Assets minus debts'
        : Math.abs(change) < 1 ? 'Same as last month'
        : (change > 0 ? 'Up ' : 'Down ') + big(Math.abs(change)) + ' this month');
    });
  }
  function renderDue(bill) {
    $('due-val').textContent = bill ? big(bill.amount) : 'None';
    $('due-note').textContent = bill ? bill.name + ', ' + inDays(bill.days_left) : 'No bills found yet';
  }
  function loadBills() {
    return tryJson('/insights/bills').then(function (d) {
      if (!d) { $('due-note').textContent = 'Could not load'; return; }
      renderDue((d.bills || []).filter(function (b) { return b.days_left >= 0; }).sort(function (a, b) { return a.days_left - b.days_left; })[0]);
    });
  }

  /* ── Finace Score ──────────────────────────────────── */
  var SCORE_NAMES = { savings: 'Savings rate', emergency: 'Emergency fund', debt: 'Debt load', insurance: 'Insurance', consistency: 'Consistency' };
  var RING = 251.33;
  // The ring and the number run off one clock, so they always arrive together.
  function playScore(score) {
    var start = null, done = false, full = Math.max(0, Math.min(1, (score - 300) / 600));
    function paint(k) {
      $('score-fill').style.strokeDashoffset = RING * (1 - full * k);
      $('score-num').textContent = Math.round(score * k);
      done = k === 1;
    }
    if (matchMedia('(prefers-reduced-motion: reduce)').matches) { paint(1); return; }
    paint(0);
    requestAnimationFrame(function step(now) {
      if (done) return;
      if (start === null) start = now + 150;
      var x = Math.min(1, Math.max(0, (now - start) / 1500));
      paint(1 - Math.pow(1 - x, 4));
      if (x < 1) requestAnimationFrame(step);
    });
    // Background tabs don't run animation frames; show the real score there anyway.
    setTimeout(function () { if (!done && document.hidden) paint(1); }, 2000);
  }
  function renderScore(sc) {
    var card = $('score'), tone = sc.score >= 700 ? 'good' : sc.score >= 580 ? 'fair' : 'low';
    card.disabled = false;
    $('deck').setAttribute('data-score', tone);
    card.setAttribute('aria-label', sc.score === null ? 'Finace Score, not enough data yet. Show details'
      : 'Finace Score ' + sc.score + ' of 900, ' + sc.band + '. Show details');
    var steps = sc.steps || [], toGain = steps.reduce(function (sum, s) { return sum + s.gain; }, 0);
    $('score-gain').textContent = toGain ? '+' + toGain + ' to gain' : '';
    $('score-parts').innerHTML = Object.keys(SCORE_NAMES).map(function (k) {
      var p = sc.parts[k];
      return '<li title="' + esc(p.detail || '') + '"><div><span>' + SCORE_NAMES[k] + '</span><span>' + p.points + '/' + p.max + '</span></div>' +
        '<span class="meter"><i style="width:' + Math.round(p.points / p.max * 100) + '%"></i></span></li>';
    }).join('');
    $('score-steps').innerHTML = (sc.score === null ? '<li><div><b>Add a bank statement</b><p>Your income and spending start the score.</p></div><div class="step-act"><a href="dashboard.html">Add one</a></div></li>' : '') +
      steps.map(function (s) {
        return '<li><div><b>' + esc(s.title) + '</b><p>' + esc(s.detail) + '</p></div><span class="step-gain">+' + s.gain + '</span><div class="step-act">' +
          s.actions.map(function (a) {
            return a.cover ? '<button type="button" data-cover="' + esc(JSON.stringify(a.cover)) + '">' + esc(a.label) + '</button>' : '<a href="' + esc(a.href) + '">' + esc(a.label) + '</a>';
          }).join('') + '</div></li>';
      }).join('');
    $('score-change').textContent = sc.change ? (sc.change > 0 ? 'Up ' : 'Down ') + Math.abs(sc.change) + ' since last month' : '';
    if (sc.score === null) $('score-num').textContent = '—'; else playScore(sc.score);
  }
  $('score').addEventListener('click', function () {
    var open = this.getAttribute('aria-expanded') !== 'true';
    this.setAttribute('aria-expanded', String(open));
    $('score-more').classList.toggle('on', open);
  });
  $('score-steps').addEventListener('click', function (event) {
    var button = event.target.closest('button[data-cover]');
    if (!button) return;
    button.disabled = true;
    post('/score/cover', JSON.parse(button.dataset.cover)).then(renderScore).catch(function () { button.disabled = false; });
  });

  /* ── Streak and weekly challenge ───────────────────── */
  function renderStreak(s) {
    var days = $('streak-days');
    days.hidden = true;
    if (!s || !s.has_data) {
      $('streak-title').textContent = 'No streak yet';
      $('streak-note').textContent = 'Add a statement to start one';
      return;
    }
    // The flame grows with the streak: 1, 7, 30 and 100 days.
    $('streak-flame').className = 'mini-ic flame f' + (s.status === 'cooling' || !s.current ? 0 : s.current < 7 ? 1 : s.current < 30 ? 2 : s.current < 100 ? 3 : 4);
    $('streak-title').textContent = s.current > 0 ? s.current + '-day streak' : 'No streak yet';
    // "28 Oct to 30 Nov" without a statement: those days are skipped, not won.
    $('streak-note').textContent = s.lag_days > 1 ? 'As of ' + window.finaceEngage.dayLabel(s.as_of) + ', add newer data'
      : s.status === 'frozen' ? 'A streak freeze saved it'
      : 'Stay under ' + inr(s.allowance) + ' a day';
    var last = (s.days || []).slice(-7);
    if (!last.length) return;
    days.hidden = false;
    days.setAttribute('role', 'img');
    days.setAttribute('aria-label', last.filter(function (d) { return d.state === 'under' || d.state === 'frozen'; }).length + ' of the last ' + last.length + ' days inside budget');
    days.innerHTML = last.map(function (d) { return '<i class="' + esc(d.state) + '"></i>'; }).join('');
  }
  function renderChallenge(ch) {
    var active = ((ch && ch.active) || [])[0], invite = ((ch && ch.invites) || [])[0], pick = ((ch && ch.suggestions) || [])[0];
    var title = $('challenge-title'), note = $('challenge-note'), act = $('challenge-act');
    var open = '<a class="h-plain" href="challenges.html">Open</a>';
    if (invite) {
      title.textContent = invite.title; note.textContent = 'Your household invited you'; act.innerHTML = open;
    } else if (active) {
      var end = new Date(active.end_date + 'T00:00:00');
      title.textContent = active.title;
      note.textContent = active.note + (end >= new Date(new Date().toDateString()) ? ', ends ' + end.toLocaleDateString('en-IN', { weekday: 'long' }) : '');
      act.innerHTML = open;
    } else if (pick) {
      title.textContent = pick.title;
      note.textContent = "This week's challenge";
      act.innerHTML = '<button class="h-btn" type="button">Accept</button>';
      act.firstChild.addEventListener('click', function () {
        this.disabled = true;
        post('/challenges', { template: pick.template })
          .then(function (next) { renderChallenge(next); if (window.finaceUI && window.finaceUI.celebrate) window.finaceUI.celebrate('Challenge accepted!'); })
          .catch(function () { location.href = 'challenges.html'; });
      });
    } else {
      title.textContent = 'Weekly challenge'; note.textContent = 'Pick one to save a little more'; act.innerHTML = open;
    }
  }
  function loadEngage() {
    return Promise.all([tryJson('/streak'), tryJson('/challenges')]).then(function (res) {
      renderStreak(res[0]); renderChallenge(res[1]);
      if (res[0] && res[1] && window.finaceEngage) window.finaceEngage.celebrateNew(res[0], res[1]);
    });
  }

  /* ── Get started: one line with the next step ──────── */
  function hideKey() { return window.finaceAuth.userKey('finace_firstrun_hidden'); }
  function renderFirstRun(st) {
    var hidden = false;
    try { hidden = localStorage.getItem(hideKey()) === '1'; } catch (_) {}
    var steps = [
      { done: st.data, next: 'add your money data', action: '<a class="h-btn" href="transactions.html">Add mine</a><button class="h-plain" type="button" id="fr-demo">Try sample data</button>' },
      { done: st.budgets, next: 'set a budget', action: '<a class="h-btn" href="dashboard.html">Set a budget</a>' },
      { done: st.challenge, next: 'take a challenge', action: '<a class="h-btn" href="challenges.html">See challenges</a>' },
      { done: st.notify, next: 'turn on notifications', action: '<button class="h-btn" type="button" id="fr-notify">Turn on</button>' }
    ];
    var done = steps.filter(function (s) { return s.done; }).length;
    var next = steps.find(function (s) { return !s.done; });
    $('firstrun').hidden = hidden || !next;
    if (hidden || !next) return;
    $('firstrun-segs').innerHTML = steps.map(function (s, i) { return '<i class="' + (i < done ? 'on' : '') + '"></i>'; }).join('');
    $('firstrun-segs').setAttribute('aria-label', done + ' of ' + steps.length + ' steps done');
    $('firstrun-next').textContent = 'Next: ' + next.next;
    $('firstrun-act').innerHTML = next.action;
    var demo = $('fr-demo'), notify = $('fr-notify');
    if (demo) demo.onclick = function () {
      demo.disabled = true; demo.textContent = 'Loading…';
      post('/demo/load').then(function () { location.reload(); }).catch(function () { demo.disabled = false; demo.textContent = 'Try again'; });
    };
    if (notify) notify.onclick = function () {
      window.finaceNotify.enable().then(loadFirstRun).catch(function (err) { alert(err.message); });
    };
  }
  function loadFirstRun() {
    return Promise.all([tryJson('/demo'), tryJson('/budget-status'), tryJson('/challenges'),
      window.finaceNotify ? window.finaceNotify.state() : 'unsupported']).then(function (res) {
      var demo = res[0] || {}, budgets = res[1] || {}, ch = res[2] || {};
      $('demo-banner').hidden = !demo.demo;
      renderFirstRun({
        data: !!(demo.has_real_data || demo.demo),
        budgets: !!(budgets.budgets && budgets.budgets.length),
        challenge: !!((ch.active && ch.active.length) || (ch.history && ch.history.length)),
        notify: res[3] === 'on' || res[3] === 'unsupported' || res[3] === 'not-configured'
      });
    });
  }

  /* ── Notifications popover ─────────────────────────── */
  var NOTIFICATION_STORAGE_KEY = 'finace_notifs';
  function readStoredNotifications() {
    try { var records = JSON.parse(localStorage.getItem(NOTIFICATION_STORAGE_KEY) || '[]'); return Array.isArray(records) ? records : []; }
    catch (error) { console.warn('[Home] Notifications could not be read.', error); return []; }
  }
  function isCurrentUsersNotification(n) { return String(n.userId || '') === String(currentUser && currentUser.id || ''); }
  function relativeNotificationTime(value) {
    var t = Date.parse(value || ''); if (!Number.isFinite(t)) return 'Recently';
    var minutes = Math.max(0, Math.floor((Date.now() - t) / 60000));
    if (minutes < 1) return 'Just now';
    if (minutes < 60) return minutes + ' min ago';
    var hours = Math.floor(minutes / 60); if (hours < 24) return hours + ' hr' + (hours === 1 ? '' : 's') + ' ago';
    var days = Math.floor(hours / 24); return days + ' day' + (days === 1 ? '' : 's') + ' ago';
  }
  function notificationDescription(n) {
    if (n.type === 'nw_update') return n.label || 'Your net worth was updated.';
    if (n.type === 'budget_alert') return (n.category || 'A category') + ' is at ' + Math.round(numeric(n.pct) || 0) + '% of its budget (' + inr(numeric(n.amount) || 0) + ' of ' + inr(numeric(n.limit) || 0) + ').';
    var amount = numeric(n.amount), formatted = amount === null ? '' : (' · ' + inr(amount));
    var event = n.status === 'paid' ? 'marked complete' : n.entryType === 'liability' ? 'due' : 'scheduled';
    return (n.name || n.category || 'Financial reminder') + ' — ' + (n.label || 'reminder') + ' ' + event + formatted + '.';
  }
  function isLoanReminder(n) { return n.entryType === 'liability' && /(?:emi|loan|mortgage|card)/i.test([n.category, n.name, n.label].join(' ')); }
  function isNotYetSelected(n) { return n.status === 'snoozed' || n.status === 'warned' || (Number(n.snoozeCount) > 0 && n.status !== 'paid'); }
  function unreadCount(records) { return records.filter(function (n) { return isCurrentUsersNotification(n) && !n.isRead && n.status !== 'paid' && n.status !== 'dismissed'; }).length; }

  function refreshNotificationPopover() {
    var records = readStoredNotifications().filter(isCurrentUsersNotification);
    var visible = records.filter(function (n) { return n.status !== 'dismissed'; }).sort(function (a, b) { return (Date.parse(b.createdAt) || 0) - (Date.parse(a.createdAt) || 0); });
    var unread = unreadCount(records);
    var badge = $('notif-badge');
    badge.hidden = unread === 0;
    badge.textContent = unread > 99 ? '99+' : String(unread);
    $('notif-trigger').setAttribute('aria-label', unread ? 'Alerts, ' + unread + ' unread' : 'Alerts');
    $('notif-new').textContent = unread + ' new';

    var list = $('notif-pop-list');
    list.replaceChildren();
    if (!visible.length) {
      var empty = document.createElement('li');
      empty.className = 'notif-pop-empty';
      empty.textContent = currentUser ? 'No alerts right now.' : 'Sign in to see your alerts.';
      list.appendChild(empty);
      return;
    }
    visible.slice(0, 20).forEach(function (n) {
      var item = document.createElement('li');
      var card = document.createElement('article');
      card.className = 'notif-pop-item' + (!n.isRead ? ' unread' : '');
      var link = document.createElement('a');
      link.className = 'notif-pop-link';
      link.href = 'Notifications.html';
      var icon = document.createElement('span');
      icon.className = 'notif-pop-icon';
      icon.innerHTML = ic(n.type === 'nw_update' ? 'scale' : n.entryType === 'liability' ? 'bank' : 'coin');
      var copy = document.createElement('span');
      copy.className = 'notif-pop-copy';
      var message = document.createElement('span');
      message.className = 'notif-pop-message';
      message.textContent = notificationDescription(n);
      var meta = document.createElement('span');
      meta.className = 'notif-pop-meta';
      var category = document.createElement('span');
      category.textContent = n.category || (n.type === 'nw_update' ? 'Net worth update' : 'Reminder');
      var time = document.createElement('span');
      time.textContent = relativeNotificationTime(n.createdAt);
      meta.append(category, time);
      copy.append(message, meta);
      link.append(icon, copy);
      if (!n.isRead) { var dot = document.createElement('span'); dot.className = 'notif-unread-dot'; dot.setAttribute('aria-hidden', 'true'); link.appendChild(dot); }
      link.addEventListener('click', function (event) { event.preventDefault(); markNotificationRead(n.id); location.href = link.href; });
      card.appendChild(link);
      if (isLoanReminder(n)) {
        var actions = document.createElement('div');
        actions.className = 'notif-pop-actions';
        var paid = document.createElement('button');
        paid.type = 'button'; paid.className = 'notif-action';
        paid.setAttribute('aria-pressed', String(n.status === 'paid'));
        paid.disabled = n.status === 'paid';
        paid.textContent = '✓ Paid';
        paid.addEventListener('click', function (e) { handlePopoverReminderAction(n.id, 'paid', e); });
        var notYet = document.createElement('button');
        notYet.type = 'button'; notYet.className = 'notif-action';
        notYet.setAttribute('aria-pressed', String(isNotYetSelected(n)));
        notYet.disabled = n.status === 'paid';
        notYet.textContent = 'Not yet';
        notYet.addEventListener('click', function (e) { handlePopoverReminderAction(n.id, 'not-yet', e); });
        actions.append(paid, notYet);
        card.appendChild(actions);
        var feedback = document.createElement('span');
        feedback.className = 'notif-action-feedback'; feedback.setAttribute('role', 'status'); feedback.hidden = true;
        card.appendChild(feedback);
      }
      item.appendChild(card);
      list.appendChild(item);
    });
  }
  function persistNotificationRecords(records) {
    try { localStorage.setItem(NOTIFICATION_STORAGE_KEY, JSON.stringify(records)); }
    catch (error) { console.warn('[Home] Notification changes could not be saved.', error); return false; }
    try { localStorage.setItem('finace_notif_count', String(unreadCount(records))); } catch (_) {}
    refreshNotificationPopover();
    return true;
  }
  function markNotificationRead(id) {
    var records = readStoredNotifications();
    var index = records.findIndex(function (n) { return isCurrentUsersNotification(n) && String(n.id) === String(id); });
    if (index < 0) return false;
    records[index] = Object.assign({}, records[index], { isRead: true, updatedAt: new Date().toISOString() });
    return persistNotificationRecords(records);
  }
  async function handlePopoverReminderAction(id, action, event) {
    event.preventDefault(); event.stopPropagation();
    var card = event.currentTarget.closest('.notif-pop-item');
    var feedback = card && card.querySelector('.notif-action-feedback');
    var buttons = card ? card.querySelectorAll('.notif-action') : [];
    Array.prototype.forEach.call(buttons, function (b) { b.disabled = true; });
    if (feedback) { feedback.hidden = true; feedback.textContent = ''; }
    try {
      if (!window.FinaceNotificationActions) throw new Error('Reminder actions are unavailable.');
      var records = readStoredNotifications();
      var index = records.findIndex(function (n) { return isCurrentUsersNotification(n) && String(n.id) === String(id); });
      if (index < 0) throw new Error('This reminder could not be found.');
      var updated = action === 'paid'
        ? (await window.FinaceNotificationActions.markPaid(records[index], { apiBase: API, userId: currentUser && currentUser.id, allowLocalOnly: !(currentUser && currentUser.id) })).notification
        : window.FinaceNotificationActions.markNotYet(records[index]).notification;
      records[index] = updated;
      if (!persistNotificationRecords(records)) throw new Error('The reminder status could not be saved in this browser.');
      if (action === 'paid' && signedIn) loadNetWorth();
    } catch (error) {
      if (feedback) { feedback.textContent = error.message || 'Reminder status could not be updated.'; feedback.hidden = false; }
      Array.prototype.forEach.call(buttons, function (b) { b.disabled = false; });
    }
  }
  function setPopoverOpen(open, restoreFocus) {
    $('notif-popover').hidden = !open;
    $('notif-trigger').setAttribute('aria-expanded', String(open));
    if (restoreFocus) $('notif-trigger').focus();
  }
  $('notif-trigger').addEventListener('click', function () {
    var open = $('notif-popover').hidden;
    if (open) refreshNotificationPopover();
    setPopoverOpen(open);
  });
  $('notif-mark-all').addEventListener('click', function () {
    persistNotificationRecords(readStoredNotifications().map(function (n) {
      return isCurrentUsersNotification(n) ? Object.assign({}, n, { isRead: true, updatedAt: new Date().toISOString() }) : n;
    }));
  });
  document.addEventListener('pointerdown', function (event) {
    if (!$('notif-popover').hidden && !$('notif-control').contains(event.target)) setPopoverOpen(false);
  });
  document.addEventListener('keydown', function (event) {
    if (event.key === 'Escape' && !$('notif-popover').hidden) { event.stopPropagation(); setPopoverOpen(false, true); }
  });
  window.addEventListener('storage', function (event) {
    if (event.key === NOTIFICATION_STORAGE_KEY || event.key === 'finace_notif_count') refreshNotificationPopover();
  });

  // Pull the account's reminders and budget alerts so the bell is right on any device.
  function syncNotificationsFromAccount() {
    if (!currentUser || currentUser.id == null) return;
    fetch(API + '/notifications').then(function (res) { return res.ok ? res.json() : null; }).then(function (data) {
      if (!data || !Array.isArray(data.records)) return;
      var server = data.records.filter(function (n) { return n && n.id; });
      var ids = {};
      server.forEach(function (n) { ids[n.id] = true; });
      var all = readStoredNotifications();
      var others = all.filter(function (n) { return !isCurrentUsersNotification(n); });
      // Reminders come from the server: one it no longer has belongs to a deleted loan or a past month.
      var localOnly = all.filter(function (n) { return isCurrentUsersNotification(n) && n.type === 'nw_update' && !ids[n.id]; });
      try { localStorage.setItem(NOTIFICATION_STORAGE_KEY, JSON.stringify(others.concat(server, localOnly))); } catch (_) {}
      refreshNotificationPopover();
      if (window.finaceQuick) window.finaceQuick.badge();
    }).catch(function () {});
  }

  /* ── Gold and silver rates ─────────────────────────── */
  function loadRates() {
    return tryJson('/metal-rates').then(function (data) {
      var rates = (data && data.rates) || [], note = '';
      var g = rates.find(function (r) { return r.metal === 'Gold' && r.karat === '22KT'; });
      var s = rates.find(function (r) { return r.metal === 'Silver'; });
      var gold = g ? g.price : null, silver = s ? s.price : null;
      if (gold || silver) {
        try { if (gold) localStorage.setItem('lastGoldRate', gold); if (silver) localStorage.setItem('lastSilverRate', silver); } catch (_) {}
        note = !data.date || data.date === isoDay(new Date()) ? 'Today' : new Date(data.date + 'T00:00:00').toLocaleDateString('en-IN', { day: 'numeric', month: 'short' });
      } else {
        try { gold = localStorage.getItem('lastGoldRate'); silver = localStorage.getItem('lastSilverRate'); } catch (_) {}
        note = gold || silver ? 'Last saved' : 'Unavailable';
      }
      $('gold-rate-value').textContent = gold ? inr(gold) + '/g' : '—';
      $('silver-rate-value').textContent = silver ? inr(silver) + '/g' : '—';
      $('rates-updated').textContent = note;
    });
  }

  /* ── Start ─────────────────────────────────────────── */
  renderGreeting();
  refreshNotificationPopover();
  loadRates();
  if (signedIn) {
    syncNotificationsFromAccount();
    var loadPulse = function () { return tryJson('/insights/pulse').then(function (p) { if (p) renderPulse(p); else $('spent-note').textContent = 'Could not load'; }); };
    loadPulse();
    loadSafe();
    loadCheckin();
    window.addEventListener('finace:saved', function () { loadPulse(); loadSafe(); });
    loadNetWorth();
    loadBills();
    tryJson('/score').then(function (sc) { if (sc) renderScore(sc); });
  } else {
    safe = SAMPLE.safe;
    renderPulse(SAMPLE.pulse);
    renderNetWorth(SAMPLE.netWorth, SAMPLE.netWorthNote);
    renderDue(SAMPLE.bill);
    renderScore(SAMPLE.score);
    renderStreak(null);
    renderChallenge(null);
    if (window.finaceUI) window.finaceUI.showGuestBanner('Sign in to see your own numbers, alerts and saved tips here.');
  }
  // These use scripts that load after this one (finace-engage.js, finace-notify.js).
  document.addEventListener('DOMContentLoaded', function () {
    if (!signedIn) return;
    loadEngage();
    loadFirstRun();
    $('firstrun-hide').onclick = function () {
      try { localStorage.setItem(hideKey(), '1'); } catch (_) {}
      $('firstrun').hidden = true;
    };
    $('demo-remove').onclick = function () {
      var button = this;
      button.disabled = true;
      post('/demo/clear').then(function () { location.reload(); }).catch(function () { button.disabled = false; });
    };
  });
})();

/**
 * finace-motion.js — small moments of delight, shared by every app page.
 *
 *  - Cards rise in one after another on load.
 *  - Money figures (.sum-val, [data-countup]) count up whenever a page sets
 *    them, so a page only writes the final text as it always did.
 *  - finaceUI.celebrate(message): confetti + a short cheer (goal reached).
 *  - finaceUI.category(cat) / categoryTile(cat): one icon + colour per
 *    spending category, used everywhere.
 *  - finaceUI.emptyState(kind, title, html): friendly illustrated empty state.
 *
 * Everything respects "reduce motion".
 */
(function () {
  'use strict';
  var reduce = window.matchMedia && matchMedia('(prefers-reduced-motion: reduce)').matches;
  var ui = window.finaceUI = window.finaceUI || {};
  var esc = ui.escapeHtml || function (v) {
    return String(v == null ? '' : v).replace(/[&<>"']/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]; });
  };

  /* ── Categories: icon + hue ─────────────────────────────── */
  var CATS = {
    'Food & Dining': ['🍜', '#E0915A'], 'Transport': ['🚕', '#5AA9E6'], 'Fuel & Energy': ['⛽', '#E5B454'],
    'Entertainment': ['🎬', '#B07CF0'], 'Housing': ['🏠', '#6C9BD8'], 'Rent & Utilities': ['🏡', '#4FB59A'],
    'Shopping': ['🛍️', '#E46F9C'], 'Health': ['💊', '#58C08A'], 'Healthcare': ['💊', '#58C08A'],
    'Loan / EMI': ['🏦', '#E36B73'], 'Salary / Income': ['💰', '#4CC38A'], 'Income / Receipts': ['💵', '#4CC38A'],
    'Interest Income': ['📈', '#4CC38A'], 'UPI Payment': ['📲', '#7E8CF0'], 'Cash / ATM': ['🏧', '#A39484'],
    'Mobile & Internet': ['📡', '#4BA8C9'], 'Investment': ['📊', '#8F8CFF'], 'Insurance': ['🛡️', '#6EA5D9'],
    'Education': ['🎓', '#D9A84E'], 'Bank Transfer': ['🔁', '#8A9AB5'], 'Tax / Government': ['🏛️', '#9C8FB8'],
    'Refund / Cashback': ['🎁', '#57C2B0'], 'Others': ['📦', '#8590A0']
  };
  function category(cat) {
    var hit = CATS[cat];
    if (!hit) {
      var key = Object.keys(CATS).find(function (k) { return String(cat || '').toLowerCase().indexOf(k.split(/[ /&]/)[0].toLowerCase()) === 0; });
      hit = key ? CATS[key] : CATS.Others;
    }
    return { icon: hit[0], hue: hit[1] };
  }
  function categoryTile(cat, size) {
    var c = category(cat);
    return '<span class="fa-cat" style="--fa-hue:' + c.hue + (size ? ';--fa-size:' + size + 'px' : '') + '" aria-hidden="true">' + c.icon + '</span>';
  }

  /* ── Empty-state illustrations (inline SVG, theme-aware) ── */
  var ART = {
    statement: '<rect class="fa-art-line" x="30" y="10" width="52" height="66" rx="6"/><path class="fa-art-line" d="M40 26h32M40 36h24M40 46h28"/><g class="fa-art-float"><circle class="fa-art-fill" cx="82" cy="62" r="14"/><path class="fa-art-line" d="M82 56v12M76 62h12" style="stroke:var(--accent)"/></g>',
    chart: '<path class="fa-art-line" d="M14 72h86M14 72V14"/><rect class="fa-art-fill" x="26" y="48" width="10" height="24" rx="3"/><rect class="fa-art-fill" x="44" y="36" width="10" height="36" rx="3"/><rect class="fa-art-fill" x="62" y="42" width="10" height="30" rx="3"/><g class="fa-art-float"><rect class="fa-art-fill" x="80" y="22" width="10" height="50" rx="3"/><circle class="fa-art-dot" cx="85" cy="14" r="3"/></g>',
    search: '<g class="fa-art-float"><circle class="fa-art-fill" cx="50" cy="38" r="20"/><path class="fa-art-line" d="M64 52l16 16" style="stroke-width:3"/></g><path class="fa-art-line" d="M42 38h16"/>',
    bell: '<g class="fa-art-float"><path class="fa-art-fill" d="M56 14c-11 0-18 8-18 19 0 14-6 16-6 21h48c0-5-6-7-6-21 0-11-7-19-18-19z"/><path class="fa-art-line" d="M50 62a6 6 0 0 0 12 0"/></g><path class="fa-art-line" d="M24 26l-6-4M88 26l6-4M22 40h-7M90 40h7"/>',
    goal: '<circle class="fa-art-line" cx="56" cy="42" r="28"/><circle class="fa-art-fill" cx="56" cy="42" r="17"/><circle class="fa-art-dot" cx="56" cy="42" r="5"/><g class="fa-art-float"><path class="fa-art-line" d="M56 42l26-24M76 14l6 4-2 6"/></g>',
    house: '<path class="fa-art-line" d="M20 40l36-26 36 26"/><rect class="fa-art-fill" x="30" y="38" width="52" height="36" rx="4"/><g class="fa-art-float"><circle class="fa-art-dot" cx="46" cy="54" r="4"/><circle class="fa-art-dot" cx="56" cy="50" r="4"/><circle class="fa-art-dot" cx="66" cy="54" r="4"/></g>',
    chat: '<g class="fa-art-float"><rect class="fa-art-fill" x="20" y="14" width="56" height="36" rx="10"/><path class="fa-art-line" d="M30 50l-4 12 14-12" style="stroke:var(--accent)"/></g><rect class="fa-art-line" x="50" y="38" width="44" height="28" rx="9"/>',
    bills: '<rect class="fa-art-line" x="22" y="16" width="44" height="56" rx="6"/><path class="fa-art-line" d="M32 30h24M32 40h18"/><g class="fa-art-float"><circle class="fa-art-fill" cx="74" cy="50" r="16"/><path class="fa-art-line" d="M74 42v9l6 4" style="stroke:var(--accent)"/></g>'
  };
  function emptyState(kind, title, html) {
    return '<div class="fa-empty"><svg viewBox="0 0 112 84" aria-hidden="true">' + (ART[kind] || ART.chart) + '</svg>' +
      (title ? '<strong>' + esc(title) + '</strong>' : '') + (html ? '<div>' + html + '</div>' : '') + '</div>';
  }

  /* ── Count-up for money figures ─────────────────────────── */
  var NUM = /-?\d[\d,]*(?:\.\d+)?/;
  function animateText(el, finalText) {
    var match = finalText.match(NUM);
    if (!match || reduce) { el.__faLast = match ? parseFloat(match[0].replace(/,/g, '')) : el.__faLast; return; }
    var target = parseFloat(match[0].replace(/,/g, ''));
    var from = typeof el.__faLast === 'number' ? el.__faLast : 0;
    el.__faLast = target;
    if (!isFinite(target) || Math.abs(target - from) < 1e-9) return;
    var decimals = (match[0].split('.')[1] || '').length;
    var grouped = match[0].indexOf(',') !== -1 || Math.abs(target) >= 1000;
    var before = finalText.slice(0, match.index), after = finalText.slice(match.index + match[0].length);
    var start = performance.now(), duration = Math.min(1100, 520 + Math.log10(Math.abs(target - from) + 1) * 90);
    el.classList.add('fa-counting');
    var run = el.__faRun = (el.__faRun || 0) + 1;
    function frame(now) {
      if (run !== el.__faRun) return; // a newer value took over
      var t = Math.min(1, (now - start) / duration);
      var eased = 1 - Math.pow(1 - t, 3);
      var value = from + (target - from) * eased;
      var text = grouped
        ? value.toLocaleString('en-IN', { minimumFractionDigits: decimals, maximumFractionDigits: decimals })
        : value.toFixed(decimals);
      el.__faFrameText = t < 1 ? before + text + after : finalText;
      el.textContent = el.__faFrameText;
      if (t < 1) requestAnimationFrame(frame);
      else el.classList.remove('fa-counting');
    }
    requestAnimationFrame(frame);
  }
  function watchCounters(root) {
    (root || document).querySelectorAll('.sum-val, [data-countup]').forEach(function (el) {
      if (el.__faWatched) return;
      el.__faWatched = true;
      var initial = el.textContent.trim();
      if (NUM.test(initial) && initial !== '—') animateText(el, initial);
      el.__faText = initial;
      new MutationObserver(function () {
        var text = el.textContent.trim();
        if (text === el.__faFrameText || text === el.__faText) return; // our own frames
        el.__faText = text;
        animateText(el, text);
      }).observe(el, { childList: true, characterData: true, subtree: true });
    });
  }

  /* ── Staggered entrance ─────────────────────────────────── */
  function rise() {
    if (reduce) return;
    var items = document.querySelectorAll('.content .sum-card, .content .card, .content .hc, .content .hello, .content .pulse-hero, .content .smart-card, .chat-prompt');
    Array.prototype.slice.call(items, 0, 16).forEach(function (el, i) {
      el.style.setProperty('--fa-i', i);
      el.classList.add('fa-rise');
      el.addEventListener('animationend', function () { el.classList.remove('fa-rise'); }, { once: true });
    });
  }

  /* ── Celebration ────────────────────────────────────────── */
  function celebrate(message) {
    if (window.finaceHaptics) window.finaceHaptics.double();
    if (message) {
      var cheer = document.createElement('div');
      cheer.className = 'fa-cheer';
      cheer.setAttribute('role', 'status');
      cheer.innerHTML = '<b aria-hidden="true">🎉</b><span></span>';
      cheer.querySelector('span').textContent = message;
      document.body.appendChild(cheer);
      setTimeout(function () { cheer.remove(); }, 3700);
    }
    if (reduce) return;
    var canvas = document.createElement('canvas');
    canvas.className = 'fa-confetti';
    document.body.appendChild(canvas);
    var ctx = canvas.getContext('2d');
    var dpr = Math.min(2, window.devicePixelRatio || 1);
    canvas.width = innerWidth * dpr; canvas.height = innerHeight * dpr;
    ctx.scale(dpr, dpr);
    var colors = ['#8F8CFF', '#A9A6FF', '#E9B65C', '#5FC49A', '#E46F9C', '#5AA9E6'];
    var pieces = [];
    for (var i = 0; i < 150; i++) {
      pieces.push({
        x: innerWidth / 2 + (Math.random() - .5) * 120, y: innerHeight * .32,
        vx: (Math.random() - .5) * 13, vy: -Math.random() * 13 - 4,
        w: 5 + Math.random() * 6, h: 8 + Math.random() * 8, r: Math.random() * 6, vr: (Math.random() - .5) * .35,
        c: colors[i % colors.length]
      });
    }
    var started = performance.now();
    (function tick(now) {
      var elapsed = now - started;
      ctx.clearRect(0, 0, innerWidth, innerHeight);
      pieces.forEach(function (p) {
        p.vy += .32; p.vx *= .992; p.x += p.vx; p.y += p.vy; p.r += p.vr;
        ctx.save(); ctx.translate(p.x, p.y); ctx.rotate(p.r);
        ctx.globalAlpha = Math.max(0, 1 - elapsed / 2600);
        ctx.fillStyle = p.c; ctx.fillRect(-p.w / 2, -p.h / 2, p.w, p.h * Math.abs(Math.cos(p.r)));
        ctx.restore();
      });
      if (elapsed < 2700) requestAnimationFrame(tick); else canvas.remove();
    })(started);
  }

  /** Celebrate each reached goal once per browser (key: goal name). */
  function celebrateGoals(goals) {
    var key = window.finaceAuth ? window.finaceAuth.userKey('finace_celebrated') : 'finace_celebrated_guest';
    var done = {};
    try { done = JSON.parse(localStorage.getItem(key) || '{}'); } catch (_) {}
    var fresh = (goals || []).filter(function (g) { return g && g.name && g.target > 0 && g.saved >= g.target && !done[g.name]; });
    if (!fresh.length) return;
    fresh.forEach(function (g) { done[g.name] = Date.now(); });
    try { localStorage.setItem(key, JSON.stringify(done)); } catch (_) {}
    celebrate(fresh.length === 1 ? 'Goal reached: ' + fresh[0].name + '!' : fresh.length + ' goals reached!');
  }

  ui.category = category;
  ui.categoryTile = categoryTile;
  ui.emptyState = emptyState;
  ui.celebrate = celebrate;
  ui.celebrateGoals = celebrateGoals;
  ui.watchCounters = watchCounters;

  function init() { rise(); watchCounters(); }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
  else init();
})();

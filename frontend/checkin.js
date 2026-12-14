/**
 * checkin.js — the daily 10-second check-in: one payment at a time.
 *
 *   swipe right, → or "Yes"    keep Finace's guess
 *   swipe left, ← or "Skip"    leave it for now
 *   tap a category             put it there; Finace remembers it for that shop
 */
(function () {
  'use strict';
  const API = window.FINACE_API_BASE;
  const root = document.getElementById('page-content');
  const buzz = () => window.finaceHaptics || { tap() {}, double() {} };
  const inr = n => '₹' + Math.round(Math.abs(Number(n) || 0)).toLocaleString('en-IN');
  let ui, esc, cards = [], choices = [], at = 0, sorted = 0, busy = false;

  async function api(path, body) {
    const res = await fetch(API + path, body ? { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) } : undefined);
    const out = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(typeof out.detail === 'string' ? out.detail : 'Something went wrong. Please try again.');
    return out;
  }

  function show() {
    const c = cards[at];
    if (!c) { finish(); return; }
    const day = new Date(c.date + 'T00:00:00').toLocaleDateString('en-IN', { weekday: 'long', day: 'numeric', month: 'short' });
    root.innerHTML = `<div class="ck">
      <div class="ck-dots" role="img" aria-label="Payment ${at + 1} of ${cards.length}">${cards.map((_, i) => `<i class="${i <= at ? 'on' : ''}"></i>`).join('')}</div>
      <div class="ck-stage"><article class="ck-card" id="ck-card" tabindex="-1">
        ${ui.categoryTile(c.sure ? c.category : 'Others', 56)}
        <div class="ck-amt">${inr(c.amount)}</div>
        <div class="ck-name">${esc(c.desc)}</div>
        <div class="ck-sub">${c.count > 1 ? c.count + ' payments, last on ' : ''}${esc(day)}</div>
        <div class="ck-ask">${c.sure ? `<span>Is this</span> <b>${esc(c.category)}</b>?` : 'What was this for?'}</div>
      </article></div>
      <div class="ck-foot"><button type="button" id="ck-skip">Skip</button>${c.sure ? '<button type="button" class="main-act" id="ck-yes">Yes</button>' : ''}</div>
      <div class="ck-chips" id="ck-chips">${choices.map(x => `<button type="button" data-cat="${esc(x)}" class="${c.sure && x === c.category ? 'on' : ''}">${ui.category(x).icon} ${esc(x)}</button>`).join('')}</div>
      <p class="ck-hint" id="ck-hint" role="status">${c.sure ? 'Swipe right for yes, left to skip.' : 'Tap what fits. Swipe left to skip.'}</p></div>`;
    document.getElementById('ck-card').focus({ preventScroll: true });
    drag(document.getElementById('ck-card'));
  }

  function leave(way) {
    const card = document.getElementById('ck-card');
    if (!card || matchMedia('(prefers-reduced-motion: reduce)').matches) return Promise.resolve();
    card.classList.add('back');
    card.style.transform = way === 'up' ? 'translateY(-60px) scale(.94)' : `translateX(${way === 'right' ? 130 : -130}%) rotate(${way === 'right' ? 12 : -12}deg)`;
    card.style.opacity = '0';
    return new Promise(done => setTimeout(done, 190));
  }
  async function next(way) {
    if (busy) return;
    busy = true;
    buzz().tap();
    await leave(way);
    at++; busy = false;
    show();
  }
  async function put(category) {
    if (busy) return;
    const c = cards[at];
    if (c.sure && category === c.category) { sorted++; next('right'); return; }
    busy = true;
    try {
      await api('/transactions/category', { description: c.desc, category, apply_to_similar: true });
      sorted++; busy = false;
      next('up');
    } catch (err) {
      busy = false;
      document.getElementById('ck-hint').textContent = err.message === 'Failed to fetch' ? "Can't reach Finace. Check your connection." : err.message;
    }
  }
  const yes = () => { const c = cards[at]; if (c && c.sure) put(c.category); };
  const skip = () => { if (cards[at]) next('left'); };

  function drag(card) {
    let startX = null, dx = 0;
    card.addEventListener('pointerdown', e => { if (busy) return; startX = e.clientX; dx = 0; card.classList.remove('back'); card.setPointerCapture(e.pointerId); });
    card.addEventListener('pointermove', e => {
      if (startX === null) return;
      dx = e.clientX - startX;
      if (dx > 0 && !cards[at].sure) dx = dx / 4; // no guess to say yes to
      card.style.transform = `translateX(${dx}px) rotate(${dx / 26}deg)`;
    });
    const up = () => {
      if (startX === null) return;
      startX = null;
      const limit = Math.min(110, card.offsetWidth * .28);
      if (dx > limit && cards[at].sure) yes();
      else if (dx < -limit) skip();
      else { card.classList.add('back'); card.style.transform = ''; }
    };
    card.addEventListener('pointerup', up);
    card.addEventListener('pointercancel', () => { dx = 0; up(); });
  }

  async function finish() {
    try { await api('/checkin/done', {}); } catch (_) { /* it simply shows again later today */ }
    const safe = await api('/insights/safe-to-spend').catch(() => null);
    root.innerHTML = `<div class="card ck"><div class="ck-end">
      <h2 tabindex="-1" id="ck-end">${sorted ? 'All done for today' : 'Done. Nothing changed'}</h2>
      <p>${sorted ? (sorted === 1 ? '1 payment checked.' : sorted + ' payments checked.') + ' Finace remembers these shops next time.' : 'Skipped payments stay as they are. You can change them on Transactions.'}</p>
      ${safe && safe.ready && safe.today > 0 ? `<p><b>${inr(safe.today)}</b> <span>safe to spend today</span></p>` : ''}
      </div><div class="ck-foot" style="padding:0 22px 22px"><a class="main-act" href="Home.html">Back to Home</a></div></div>`;
    document.getElementById('ck-end').focus({ preventScroll: true });
    if (sorted && ui.celebrate) ui.celebrate('Check-in done!');
  }

  root.addEventListener('click', e => {
    const b = e.target.closest('button');
    if (!b) return;
    if (b.dataset.cat) put(b.dataset.cat);
    else if (b.id === 'ck-yes') yes();
    else if (b.id === 'ck-skip') skip();
  });
  document.addEventListener('keydown', e => {
    if (e.target.closest('input, select, textarea, dialog, .sidebar') || !document.getElementById('ck-card')) return;
    if (e.key === 'ArrowRight') { e.preventDefault(); yes(); }
    else if (e.key === 'ArrowLeft') { e.preventDefault(); skip(); }
  });

  document.addEventListener('DOMContentLoaded', async () => {
    ui = window.finaceUI; esc = ui.escapeHtml;
    const user = window.finaceAuth.getUser();
    if (!user || user.id == null) {
      ui.showGuestBanner('You are browsing as a guest. Sign in to use this.');
      root.innerHTML = '<div class="card">' + ui.emptyState('bills', 'Daily check-in', '<a href="auth.html">Sign in</a> to sort your new payments in 10 seconds a day.') + '</div>';
      return;
    }
    try {
      const d = await api('/checkin');
      cards = d.cards || []; choices = d.choices || [];
      if (!cards.length) root.innerHTML = '<div class="card">' + ui.emptyState('bills', d.done ? 'Done for today' : 'Nothing new to sort', d.done ? 'Come back tomorrow.' : 'New payments show up here the day they arrive.') + '</div>';
      else show();
    } catch (err) {
      root.innerHTML = '<div class="card">' + ui.emptyState('chart', "Can't load this page", esc(err.message)) + '</div>';
    }
  });
})();

/* The script of tools.html. */
(function () {
  'use strict';
  const API = window.FINACE_API_BASE;
  const $ = id => document.getElementById(id);
  let ui, esc;
  const inr = n => (Number(n) < 0 ? '−' : '') + '₹' + Math.round(Math.abs(Number(n) || 0)).toLocaleString('en-IN');
  function toast(icon, text) {
    $('toast-icon').textContent = icon; $('toast-text').textContent = text;
    $('toast').classList.add('show'); clearTimeout(toast.t); toast.t = setTimeout(() => $('toast').classList.remove('show'), 2800);
  }
  async function api(path, method, body) {
    const res = await fetch(API + path, method ? { method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body || {}) } : undefined);
    const out = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(typeof out.detail === 'string' ? out.detail : (Array.isArray(out.detail) && out.detail[0] && out.detail[0].msg) || 'Something went wrong.');
    return out;
  }
  function guest(kind, title, text) {
    ui.showGuestBanner('You are browsing as a guest. Sign in to use this.');
    $('page-content').innerHTML = '<div class="card">' + ui.emptyState(kind, title, text) + '</div>';
  }
  function guestView() { ui.showGuestBanner('Sign in to use the money tools with your own numbers.'); }
  async function start() {
    api('/tax').then(t => { $('st-tax').innerHTML = `<span class="pg-chip accent">${t.result.better === 'new' ? 'New' : 'Old'} regime saves ${inr(t.result.saving)}</span>`; }).catch(() => {});
    api('/cards').then(c => {
      const due = c.cards.filter(x => !x.paid && x.current_due > 0);
      $('st-cards').innerHTML = c.cards.length ? (due.length ? `<span class="pg-chip ${due[0].days_left <= 3 ? 'bad' : 'warn'}">${esc(due[0].name)} ${due[0].days_left < 0 ? 'is overdue' : due[0].days_left === 0 ? 'due today' : due[0].days_left === 1 ? 'due tomorrow' : 'due in ' + due[0].days_left + ' days'}</span>` : '<span class="pg-chip good">All paid</span>') : '<span class="pg-chip">Add your first card</span>';
    }).catch(() => {});
    api('/splits').then(s => { $('st-split').innerHTML = s.owed_to_you ? `<span class="pg-chip warn">${inr(s.owed_to_you)} owed to you</span>` : '<span class="pg-chip">Nothing pending</span>'; }).catch(() => {});
    api('/score').then(s => { $('st-score').innerHTML = `<span class="pg-chip accent">${s.score === null ? '' : s.score + ' · '}${esc(s.band)}</span>`; }).catch(() => {});
  }
  document.addEventListener('DOMContentLoaded', () => {
    ui = window.finaceUI; esc = ui.escapeHtml;
    const user = window.finaceAuth.getUser();
    if (!user || user.id == null) { guestView(); return; }
    start(user).catch(err => { $('page-content').innerHTML = '<div class="card">' + ui.emptyState('chart', "Can't load this page", esc(err.message)) + '</div>'; });
  });
})();

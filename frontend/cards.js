/* The script of cards.html. */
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
  let cards = [], editing = null;
  function guestView() { guest('bills', 'Credit card tracker', '<a href="auth.html">Sign in</a> to track due dates and avoid late fees.'); }
  function cardHTML(c) {
    const due = new Date(c.due_date + 'T00:00:00').toLocaleDateString('en-IN', { day: 'numeric', month: 'short' });
    const chip = c.paid ? `<span class="pg-chip good">Paid${c.paid_detected ? ' (found in your transactions)' : ''}</span>`
      : c.current_due <= 0 ? '<span class="pg-chip">No bill this cycle</span>'
      : `<span class="pg-chip ${c.days_left <= 3 ? 'bad' : c.days_left <= 7 ? 'warn' : 'accent'}">${c.days_left < 0 ? 'Overdue' : c.days_left === 0 ? 'Due today' : c.days_left === 1 ? 'Due tomorrow' : 'Due in ' + c.days_left + ' days'} · ${due}</span>`;
    const util = c.utilisation;
    return `<article class="card cc-card">
      <div class="cc-top"><div><div class="cc-name">${esc(c.name)}</div><div class="cc-num">${c.last4 ? '•••• ' + esc(c.last4) : ''}</div></div>${chip}</div>
      <div><div class="pg-note">Bill this cycle</div><div class="cc-due">${inr(c.current_due)}</div><div class="pg-note">Minimum ${inr(c.min_due)} · statement on the ${c.statement_day}${['th','st','nd','rd'][(c.statement_day % 10 < 4 && Math.floor(c.statement_day / 10) !== 1) ? c.statement_day % 10 : 0]}</div></div>
      ${util !== null ? `<div><div class="pg-row" style="justify-content:space-between"><span class="pg-note">Limit used</span><span class="pg-note">${util}%</span></div><div class="pg-track"><div class="pg-fill${util > 50 ? ' bad' : util > 30 ? ' warn' : ''}" style="width:${Math.min(100, util)}%"></div></div>${util > 30 ? '<div class="pg-note">Keeping it under 30% helps your CIBIL score.</div>' : ''}</div>` : ''}
      ${!c.paid && c.interest_if_min > 0 ? `<div class="cc-warn">Paying only the minimum would cost about <b>${inr(c.interest_if_min)}</b> in interest next month, and new purchases lose the interest-free period. Pay ${inr(c.current_due)} in full if you can.</div>` : ''}
      <div class="pg-row">${!c.paid && c.current_due > 0 ? `<button class="upload-btn" data-paid="${c.id}">I've paid it</button>` : ''}<button class="edit-btn" data-edit="${c.id}">Update bill</button><button class="edit-btn" data-del="${c.id}">Remove</button></div>
    </article>`;
  }
  function render() {
    const unpaid = cards.filter(c => !c.paid && c.current_due > 0);
    const total = unpaid.reduce((s, c) => s + c.current_due, 0);
    $('page-content').innerHTML = `
      <div class="card pg-hero"><div><div class="pg-sub">To pay across your cards</div><div class="pg-big">${inr(total)}</div>
        <div class="pg-note">${unpaid.length ? `Next: ${esc(unpaid[0].name)} ${unpaid[0].days_left <= 0 ? (unpaid[0].days_left < 0 ? 'is overdue' : 'is due today') : unpaid[0].days_left === 1 ? 'tomorrow' : 'in ' + unpaid[0].days_left + ' days'}. You'll get a reminder 3 days and 1 day before.` : cards.length ? 'Nothing due right now.' : 'Add a card to get due-date reminders.'}</div></div>
        <button class="upload-btn" type="button" id="cc-add">+ Add card</button></div>
      <div class="pg-grid">${cards.map(cardHTML).join('') || '<div class="card">' + ui.emptyState('bills', 'No cards yet', 'Add a card with its statement and due dates. Finace never asks for the full card number.') + '</div>'}</div>`;
    $('cc-add').onclick = () => openForm(null);
  }
  function openForm(card) {
    editing = card;
    const c = card || { name: '', last4: '', statement_day: 5, due_day: 25, card_limit: '', current_due: '', min_due: '' };
    $('cc-title').textContent = card ? 'Update ' + card.name : 'Add a credit card';
    ['name', 'last4', 'statement_day', 'due_day', 'card_limit', 'current_due', 'min_due'].forEach(k => { $('cc-' + k).value = c[k] === 0 ? '' : c[k]; });
    $('cc-msg').textContent = '';
    $('cc-modal').classList.add('open');
  }
  async function save() {
    const body = { name: $('cc-name').value.trim(), last4: $('cc-last4').value.trim(), statement_day: Number($('cc-statement_day').value),
      due_day: Number($('cc-due_day').value), card_limit: Number($('cc-card_limit').value) || 0, current_due: Number($('cc-current_due').value) || 0, min_due: Number($('cc-min_due').value) || 0 };
    try {
      cards = (await api(editing ? '/cards/' + editing.id : '/cards', editing ? 'PUT' : 'POST', body)).cards;
      $('cc-modal').classList.remove('open'); render(); toast('💳', 'Saved.');
    } catch (err) { $('cc-msg').textContent = err.message; }
  }
  async function start() {
    cards = (await api('/cards')).cards; render();
    $('cc-save').onclick = save;
    $('cc-modal').addEventListener('click', e => { if (e.target.id === 'cc-modal' || e.target.closest('[data-close]')) $('cc-modal').classList.remove('open'); });
    $('page-content').addEventListener('click', async e => {
      const b = e.target.closest('button'); if (!b) return;
      if (b.dataset.paid) { cards = (await api('/cards/' + b.dataset.paid + '/paid', 'POST')).cards; render(); ui.celebrate('Bill paid on time!'); }
      else if (b.dataset.edit) openForm(cards.find(c => String(c.id) === b.dataset.edit));
      else if (b.dataset.del && confirm('Remove this card?')) { cards = (await api('/cards/' + b.dataset.del, 'DELETE')).cards; render(); }
    });
  }
  document.addEventListener('DOMContentLoaded', () => {
    ui = window.finaceUI; esc = ui.escapeHtml;
    const user = window.finaceAuth.getUser();
    if (!user || user.id == null) { guestView(); return; }
    start(user).catch(err => { $('page-content').innerHTML = '<div class="card">' + ui.emptyState('chart', "Can't load this page", esc(err.message)) + '</div>'; });
  });
})();

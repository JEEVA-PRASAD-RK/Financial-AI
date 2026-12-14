/* The script of split.html. */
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
  let data;
  function guestView() { guest('house', 'Split a bill', '<a href="auth.html">Sign in</a> to split bills and send UPI payment links.'); }
  function upiLink(amount, note) {
    const p = new URLSearchParams({ pa: data.upi_id, pn: data.payee_name || 'Finace user', am: Number(amount).toFixed(2), cu: 'INR', tn: note.slice(0, 40) });
    return 'upi://pay?' + p.toString();
  }
  function personRow(name, amount, me) {
    return `<div class="sp-person"><input class="pg-input sp-name" value="${esc(name)}" ${me ? 'readonly data-me="1"' : ''} placeholder="Friend's name" aria-label="${me ? 'You' : "Friend's name"}" maxlength="60" />
      <input class="pg-input sp-amt" type="number" min="0" step="0.01" value="${amount || ''}" placeholder="₹" aria-label="Share in rupees" />
      ${me ? '<span></span>' : '<button class="sp-del" type="button" title="Remove" aria-label="Remove this person">✕</button>'}</div>`;
  }
  function render() {
    $('page-content').innerHTML = `
      <div class="card pg-hero"><div><div class="pg-sub">Friends owe you</div><div class="pg-big">${inr(data.owed_to_you)}</div></div>
        <div style="min-width:240px"><label class="pg-note" for="sp-upi">Your UPI ID (friends pay you here)</label>
          <div class="pg-row"><input class="pg-input" id="sp-upi" value="${esc(data.upi_id || '')}" placeholder="yourname@okicici" style="flex:1" /><button class="edit-btn" id="sp-upi-save" type="button">Save</button></div></div></div>
      <div class="pg-section">New split</div>
      <form class="card" id="sp-form">
        <div class="pg-form"><div><label for="sp-title">What for?</label><input class="pg-input" id="sp-title" maxlength="80" placeholder="e.g. Friday dinner" required /></div>
          <div><label for="sp-total">Total (₹)</label><input class="pg-input" id="sp-total" type="number" min="1" step="0.01" required /></div></div>
        <div class="pg-section" style="margin-top:14px">People</div>
        <div class="sp-people" id="sp-people">${personRow('Me', '', true)}${personRow('', '')}</div>
        <div class="pg-row" style="margin-top:10px"><button class="edit-btn" type="button" id="sp-add">+ Person</button><button class="edit-btn" type="button" id="sp-equal">Split equally</button>
          <button class="upload-btn" type="submit">Save split</button><span class="pg-note" id="sp-msg" style="color:var(--red)"></span></div>
      </form>
      <div class="pg-section">Your splits</div>
      <div class="pg-grid">${data.splits.map(s => `<article class="card"><div class="pg-row" style="justify-content:space-between"><h3>${esc(s.title)}</h3><button class="sp-del" data-del-split="${s.id}" title="Delete" aria-label="Delete this split">🗑</button></div>
        <div class="pg-note">${inr(s.total)} · ${s.settled ? 'everyone has paid' : inr(s.outstanding) + ' still to come'}</div>
        <div>${s.shares.map(x => x.is_me ? '' : `<div class="sp-share${x.settled ? ' settled' : ''}"><span class="who">${esc(x.name)} · ${inr(x.amount)}</span>
          <span class="pg-row">${x.settled ? '<span class="pg-chip good">Paid</span>' : `<button class="edit-btn sp-mini" data-remind="${x.id}" data-split="${s.id}">Ask to pay</button>`}
          <button class="edit-btn sp-mini" data-settle="${x.id}">${x.settled ? 'Undo' : 'Mark paid'}</button></span></div>`).join('')}</div></article>`).join('') || '<div class="card">' + ui.emptyState('house', 'No splits yet', 'Add one above. Your friends get a UPI link to pay you back.') + '</div>'}</div>`;
    wire();
  }
  function wire() {
    $('sp-upi-save').onclick = async () => {
      try { const p = await api('/prefs', 'PUT', { upi_id: $('sp-upi').value }); data.upi_id = p.upi_id; toast('✅', 'UPI ID saved.'); } catch (err) { toast('⚠️', err.message); }
    };
    $('sp-add').onclick = () => $('sp-people').insertAdjacentHTML('beforeend', personRow('', ''));
    $('sp-equal').onclick = () => {
      const rows = [...document.querySelectorAll('.sp-person')]; const total = Number($('sp-total').value) || 0;
      if (!total) { toast('⚠️', 'Enter the total first.'); return; }
      const each = Math.floor(total / rows.length * 100) / 100;
      rows.forEach((r, i) => { r.querySelector('.sp-amt').value = i === 0 ? (total - each * (rows.length - 1)).toFixed(2) : each.toFixed(2); });
    };
    $('sp-people').onclick = e => { if (e.target.closest('.sp-del')) e.target.closest('.sp-person').remove(); };
    $('sp-form').onsubmit = async e => {
      e.preventDefault();
      const shares = [...document.querySelectorAll('.sp-person')].map(r => ({ name: r.querySelector('.sp-name').value.trim(), amount: Number(r.querySelector('.sp-amt').value) || 0, is_me: !!r.querySelector('[data-me]') })).filter(s => s.name);
      try { data = await api('/splits', 'POST', { title: $('sp-title').value.trim(), total: Number($('sp-total').value), shares }); render(); toast('🍕', 'Split saved.'); }
      catch (err) { $('sp-msg').textContent = err.message; }
    };
    $('page-content').querySelectorAll('[data-settle]').forEach(b => b.onclick = async () => { data = await api('/splits/shares/' + b.dataset.settle + '/settle', 'POST'); render(); });
    $('page-content').querySelectorAll('[data-del-split]').forEach(b => b.onclick = async () => { if (confirm('Delete this split?')) { data = await api('/splits/' + b.dataset.delSplit, 'DELETE'); render(); } });
    $('page-content').querySelectorAll('[data-remind]').forEach(b => b.onclick = () => {
      const split = data.splits.find(s => String(s.id) === b.dataset.split); const share = split.shares.find(x => String(x.id) === b.dataset.remind);
      if (!data.upi_id) { toast('⚠️', 'Add your UPI ID at the top first.'); $('sp-upi').focus(); return; }
      const link = upiLink(share.amount, split.title);
      const text = `Hi ${share.name}, your share for "${split.title}" is ${inr(share.amount)}. Pay me by UPI: ${data.upi_id} or tap ${link}`;
      if (navigator.share) navigator.share({ title: split.title, text }).catch(() => {});
      else window.open('https://wa.me/?text=' + encodeURIComponent(text), '_blank', 'noopener');
    });
  }
  async function start() { data = await api('/splits'); render(); }
  document.addEventListener('DOMContentLoaded', () => {
    ui = window.finaceUI; esc = ui.escapeHtml;
    const user = window.finaceAuth.getUser();
    if (!user || user.id == null) { guestView(); return; }
    start(user).catch(err => { $('page-content').innerHTML = '<div class="card">' + ui.emptyState('chart', "Can't load this page", esc(err.message)) + '</div>'; });
  });
})();

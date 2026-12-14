/* The script of transactions.html. */
(function () {
  'use strict';
  const API = window.FINACE_API_BASE;
  const esc = window.finaceUI.escapeHtml;
  const PER_PAGE = 25;
  const MONTHS = ['jan','feb','mar','apr','may','jun','jul','aug','sep','oct','nov','dec'];
  const CAT_COLORS = {
    "Food & Dining": "#B8926E", "Transport": "#8AA0B6", "Entertainment": "#A399B8", "Housing": "#8696AB",
    "Shopping": "#B08796", "Health": "#6FB08F", "Loan / EMI": "#C47780", "Salary / Income": "#6FB08F",
    "Others": "#8590A0", "UPI Payment": "#8D9BB6", "Cash / ATM": "#979089", "Mobile & Internet": "#7F9DB0",
    "Rent & Utilities": "#6A9F88"
  };
  try { Object.assign(CAT_COLORS, JSON.parse(localStorage.getItem('finace_cat_colors') || '{}')); } catch (_) {}

  const state = { txns: [], type: 'all', search: '', month: '', cat: '', page: 1, year: new Date().getFullYear(), editing: null };
  const $ = id => document.getElementById(id);
  const fmt = n => '₹' + (n && Math.abs(n) < 1 ? Math.abs(n).toFixed(2) : Math.round(Math.abs(n)).toLocaleString('en-IN'));

  function toast(icon, text) {
    $('toast-icon').textContent = icon; $('toast-text').textContent = text;
    const el = $('toast'); el.classList.add('show');
    clearTimeout(toast.t); toast.t = setTimeout(() => el.classList.remove('show'), 2600);
  }

  function normalise(t) {
    const num = v => (v === undefined || v === null || v === '' || v === '-') ? 0 : parseFloat(String(v).replace(/[₹,\s]/g, '')) || 0;
    let amount;
    if (typeof t.amount === 'number' && !isNaN(t.amount)) amount = t.amount;
    else { const d = num(t.debit), c = num(t.credit); amount = c > 0 ? c : d > 0 ? -d : num(t.amount || t.raw_amount); }
    let type = String(t.type || t.txn_type || '').toLowerCase();
    if (type !== 'credit' && type !== 'debit') type = amount > 0 ? 'credit' : 'debit';
    amount = type === 'credit' ? Math.abs(amount) : -Math.abs(amount);
    return { date: String(t.date || ''), desc: String(t.desc || t.description || t.narration || t.particulars || ''), amount, type, cat: t.cat || t.category || 'Others',
             source: t.source || 'statement', id: t.id || null };
  }

  // "01 Apr", "01/04/2026", "2026-04-01", "01-Apr-26" → { key: "2026-04", label: "Apr 2026" }
  function monthOf(raw) {
    const s = String(raw || '').trim().toLowerCase();
    let y = null, m = null, hit;
    if ((hit = s.match(/^(\d{4})[-/.](\d{1,2})[-/.]\d{1,2}/))) { y = +hit[1]; m = +hit[2]; }
    else if ((hit = s.match(/^\d{1,2}[-/.](\d{1,2})[-/.](\d{2,4})/))) { m = +hit[1]; y = +hit[2]; }
    else if ((hit = s.match(/([a-z]{3})[a-z]*[\s\-/.,]*(\d{2,4})?/))) { const i = MONTHS.indexOf(hit[1]); if (i !== -1) { m = i + 1; y = hit[2] ? +hit[2] : null; } }
    if (!m || m > 12) return null;
    if (y === null) y = state.year;
    if (y < 100) y += 2000;
    const label = MONTHS[m - 1].charAt(0).toUpperCase() + MONTHS[m - 1].slice(1) + ' ' + y;
    return { key: y + '-' + String(m).padStart(2, '0'), label };
  }

  function filtered() {
    const q = state.search;
    return state.txns.filter(t =>
      (state.type === 'all' || t.type === state.type) &&
      (!state.month || t.month === state.month) &&
      (!state.cat || t.cat === state.cat) &&
      (!q || t.desc.toLowerCase().includes(q) || t.cat.toLowerCase().includes(q) || t.date.toLowerCase().includes(q)));
  }

  function fillSelect(select, values, allLabel, keep) {
    select.innerHTML = '<option value="">' + allLabel + '</option>' +
      values.map(v => '<option value="' + esc(v.value) + '">' + esc(v.label) + '</option>').join('');
    if (keep && values.some(v => v.value === keep)) select.value = keep;
  }

  function categories() {
    return [...new Set([...Object.keys(CAT_COLORS), ...state.txns.map(t => t.cat)])].sort((a, b) => a.localeCompare(b));
  }

  function refreshFilters() {
    const months = new Map();
    state.txns.forEach(t => { if (t.month && !months.has(t.month)) months.set(t.month, t.monthLabel); });
    fillSelect($('txp-month'), [...months].sort((a, b) => b[0].localeCompare(a[0])).map(([value, label]) => ({ value, label })), 'All months', state.month);
    const used = [...new Set(state.txns.map(t => t.cat))].sort((a, b) => a.localeCompare(b));
    fillSelect($('txp-cat'), used.map(c => ({ value: c, label: c })), 'All categories', state.cat);
    state.month = $('txp-month').value; state.cat = $('txp-cat').value;
  }

  function render() {
    const rows = filtered();
    const pages = Math.max(1, Math.ceil(rows.length / PER_PAGE));
    state.page = Math.min(state.page, pages);
    const slice = rows.slice((state.page - 1) * PER_PAGE, state.page * PER_PAGE);
    const totalIn = rows.filter(t => t.amount > 0).reduce((s, t) => s + t.amount, 0);
    const totalOut = rows.filter(t => t.amount < 0).reduce((s, t) => s - t.amount, 0);
    $('txp-count').textContent = rows.length.toLocaleString('en-IN');
    $('txp-in').textContent = fmt(totalIn);
    $('txp-out').textContent = fmt(totalOut);
    $('txp-net').textContent = (totalIn - totalOut < 0 ? '−' : '') + fmt(totalIn - totalOut);
    $('txp-tag').textContent = state.txns.length + ' total';
    $('txp-export').disabled = !rows.length;

    const body = $('txp-body');
    if (!state.txns.length) return;
    if (!slice.length) {
      body.innerHTML = window.finaceUI && window.finaceUI.emptyState ? window.finaceUI.emptyState('search', 'Nothing matches', 'Try another month, category or search word.') : '<div class="empty-state">🔍 No transactions match your filters.</div>';
    } else {
      body.innerHTML = '<div class="tx-table-header"><div class="tx-th">Date</div><div class="tx-th">Details</div><div class="tx-th">Type</div><div class="tx-th" style="text-align:right">Amount</div></div>' +
        slice.map(t => {
          const credit = t.amount > 0;
          return '<div class="tx-table-row"><div class="tx-td-date">' + esc(t.date) + '</div>' +
            '<div class="tx-td-desc">' + (window.finaceUI && window.finaceUI.categoryTile ? window.finaceUI.categoryTile(t.cat, 32) : '') + '<div class="txp-desc-text"><div class="tx-td-desc-main" title="' + esc(t.desc) + '">' + esc(t.desc || '—') +
            '</div><div class="txp-under"><button class="txp-cat-btn" type="button" data-edit="' + t.index + '" title="Change category" aria-label="Category ' + esc(t.cat) + ', change">' +
            esc(t.cat) +
            '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" aria-hidden="true"><path d="M10.5 2.5l3 3L6 13H3v-3z"/></svg></button>' +
            (t.source !== 'statement' ? '<span class="txp-src">' + esc(SOURCE_LABELS[t.source] || t.source) + '</span>' : '') +
            (t.id ? '<button class="txp-del" type="button" data-del="' + t.id + '" title="Delete this entry" aria-label="Delete ' + esc(t.desc || 'this entry') + '">✕</button>' : '') + '</div></div></div>' +
            '<div><span class="tx-td-type ' + (credit ? 'type-credit' : 'type-debit') + '">' + (credit ? 'Credit' : 'Debit') + '</span></div>' +
            '<div class="tx-td-amount" style="color:' + (credit ? 'var(--green)' : 'var(--red)') + '">' + (credit ? '+' : '−') + fmt(t.amount) + '</div></div>';
        }).join('');
    }
    $('txp-chips').innerHTML = '<span class="txp-chip in">+' + fmt(totalIn) + '</span><span class="txp-chip out">−' + fmt(totalOut) + '</span><span>Page ' + state.page + ' of ' + pages + '</span>';
    const pg = $('txp-pages');
    if (pages <= 1) { pg.innerHTML = ''; return; }
    let html = '<button class="pg-btn" type="button" data-page="' + (state.page - 1) + '"' + (state.page === 1 ? ' disabled' : '') + ' aria-label="Previous page">‹</button>';
    for (let i = Math.max(1, state.page - 2); i <= Math.min(pages, state.page + 2); i++) {
      html += '<button class="pg-btn' + (i === state.page ? ' active' : '') + '" type="button" data-page="' + i + '"' + (i === state.page ? ' aria-current="page"' : '') + '>' + i + '</button>';
    }
    html += '<button class="pg-btn" type="button" data-page="' + (state.page + 1) + '"' + (state.page === pages ? ' disabled' : '') + ' aria-label="Next page">›</button>';
    pg.innerHTML = html;
  }

  function setTransactions(list) {
    state.txns = list.map((raw, index) => {
      const t = normalise(raw);
      const m = monthOf(t.date);
      return Object.assign(t, { index, month: m ? m.key : '', monthLabel: m ? m.label : '' });
    });
    refreshFilters();
    render();
  }

  function emptyState(html, kind, title) {
    const art = window.finaceUI && window.finaceUI.emptyState;
    $('txp-body').innerHTML = art ? art(kind || 'statement', title || '', html) : '<div class="empty-state">' + html + '</div>';
    ['txp-count', 'txp-in', 'txp-out', 'txp-net'].forEach(id => { $(id).textContent = '—'; });
    $('txp-export').disabled = true;
  }

  const SOURCE_LABELS = { phone_sms: 'phone · sms', phone_alert: 'phone · app', receipt: 'receipt', manual: 'cash', email: 'e-mail' };

  async function loadAccounts() {
    const box = $('txp-accounts');
    try {
      const r = await fetch(API + '/import/accounts');
      const list = r.ok ? ((await r.json()).accounts || []) : [];
      box.hidden = !list.length;
      box.innerHTML = list.map(a => `<div class="txp-acct"><b>${esc(a.bank)} ${esc(a.account || '')}</b>
        <small>${a.transactions} from SMS and the phone app</small>
        ${a.balance != null ? `<div class="txp-bal">${fmt(a.balance)}</div><small>Balance on ${esc(a.balance_date || '')}</small>` : '<small><br>No balance in the messages yet</small>'}</div>`).join('');
    } catch (_) { box.hidden = true; }
  }

  async function load() {
    const user = window.finaceAuth.getUser();
    if (!user || user.id == null) {
      window.finaceUI.showGuestBanner('You are browsing as a guest. Sign in to see and organise your transactions.');
      emptyState('<a href="auth.html">Sign in</a> and add a bank statement on the <a href="dashboard.html">Dashboard</a> to see your transactions here.', 'statement', 'Your transactions live here');
      return;
    }
    try {
      const res = await fetch(API + '/transactions/all');
      if (!res.ok) throw new Error();
      const list = (await res.json()).transactions || [];
      if (!list.length) {
        emptyState('Add a statement on the <a href="dashboard.html">Dashboard</a>, paste a bank SMS, or add a cash expense above. Everything shows up here, ready to search and sort.', 'statement', 'Nothing here yet');
        ['txp-count', 'txp-in', 'txp-out', 'txp-net'].forEach(id => { $(id).textContent = '—'; });
        return;
      }
      state.year = new Date().getFullYear();
      setTransactions(list);
      loadAccounts();
    } catch (_) {
      emptyState("Can't load transactions right now. Check your connection and try again.");
    }
  }

  /* ── Category editing ── */
  const modal = $('txp-cat-modal');
  function openEditor(index) {
    const t = state.txns[index];
    if (!t) return;
    state.editing = t;
    $('txp-cat-desc').textContent = t.desc || '(no description)';
    fillSelect($('txp-cat-select'), categories().map(c => ({ value: c, label: c })), 'Choose…', t.cat);
    $('txp-cat-new').value = '';
    $('txp-cat-similar').checked = true;
    modal.classList.add('open');
    setTimeout(() => $('txp-cat-select').focus(), 30);
  }
  function closeEditor() { modal.classList.remove('open'); state.editing = null; }

  async function saveCategory() {
    const t = state.editing;
    if (!t) return;
    const category = ($('txp-cat-new').value.trim() || $('txp-cat-select').value).slice(0, 60);
    if (!category) { toast('⚠️', 'Pick a category first.'); return; }
    const similar = $('txp-cat-similar').checked;
    const btn = $('txp-cat-save');
    btn.disabled = true;
    try {
      const res = await fetch(API + '/transactions/category', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ description: t.desc || t.date || 'transaction', category, apply_to_similar: similar })
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'Could not save the category.');
      closeEditor();
      toast('✅', data.updated > 1 ? 'Updated ' + data.updated + ' transactions.' : 'Category updated.');
      await load();
    } catch (err) {
      toast('⚠️', err.message || 'Could not save the category.');
    } finally {
      btn.disabled = false;
    }
  }

  /* ── CSV ── */
  function csvCell(value) {
    let s = String(value == null ? '' : value);
    if (/^[=+\-@\t\r]/.test(s)) s = "'" + s; // stop spreadsheet formulas
    return /[",\n\r]/.test(s) ? '"' + s.replace(/"/g, '""') + '"' : s;
  }
  function exportCsv() {
    const rows = filtered();
    if (!rows.length) return;
    const lines = [['Date', 'Description', 'Category', 'Type', 'Amount (INR)'].join(',')].concat(
      rows.map(t => [t.date, t.desc, t.cat, t.type === 'credit' ? 'Credit' : 'Debit', t.amount.toFixed(2)].map(csvCell).join(',')));
    const blob = new Blob(['﻿' + lines.join('\r\n')], { type: 'text/csv;charset=utf-8' });
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = 'finace-transactions' + (state.month ? '-' + state.month : '') + '.csv';
    document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  }

  /* ── Events ── */
  let searchTimer;
  $('txp-search').addEventListener('input', e => {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(() => { state.search = e.target.value.trim().toLowerCase(); state.page = 1; render(); }, 120);
  });
  document.querySelectorAll('.txp-filters [data-type]').forEach(btn => btn.addEventListener('click', () => {
    document.querySelectorAll('.txp-filters [data-type]').forEach(b => b.classList.toggle('active', b === btn));
    state.type = btn.dataset.type; state.page = 1; render();
  }));
  $('txp-month').addEventListener('change', e => { state.month = e.target.value; state.page = 1; render(); });
  $('txp-cat').addEventListener('change', e => { state.cat = e.target.value; state.page = 1; render(); });
  $('txp-body').addEventListener('click', e => { const b = e.target.closest('[data-edit]'); if (b) openEditor(+b.dataset.edit); });
  $('txp-pages').addEventListener('click', e => {
    const b = e.target.closest('[data-page]'); if (!b || b.disabled) return;
    state.page = +b.dataset.page; render(); $('txp-body').scrollIntoView({ block: 'nearest' });
  });
  $('txp-export').addEventListener('click', exportCsv);
  $('txp-cat-save').addEventListener('click', saveCategory);
  modal.addEventListener('click', e => { if (e.target === modal || e.target.closest('[data-close]')) closeEditor(); });
  document.addEventListener('keydown', e => { if (e.key === 'Escape' && modal.classList.contains('open')) closeEditor(); });

  /* ── Add: SMS, receipt, cash, auto-import ── */
  const CATS = ['Food & Dining', 'Transport', 'Shopping', 'Health', 'Entertainment', 'Rent & Utilities', 'Mobile & Internet', 'Education', 'Others'];
  const openModal = id => $(id).classList.add('open');
  const closeModals = () => document.querySelectorAll('.budget-edit-modal.open').forEach(m => m.classList.remove('open'));
  document.querySelectorAll('.budget-edit-modal').forEach(m => m.addEventListener('click', e => { if (e.target === m || e.target.closest('[data-close]')) m.classList.remove('open'); }));
  const needUser = () => { if (window.finaceAuth.getUser()) return true; toast('🔒', 'Sign in to add transactions.'); return false; };
  async function postJSON(path, body) {
    const r = await fetch(API + path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
    const d = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(typeof d.detail === 'string' ? d.detail : 'Something went wrong.');
    return d;
  }

  let smsTimer;
  $('txp-add-sms').addEventListener('click', () => { if (!needUser()) return; $('txp-sms-text').value = ''; $('txp-sms-preview').innerHTML = ''; $('txp-sms-save').disabled = true; openModal('txp-sms-modal'); setTimeout(() => $('txp-sms-text').focus(), 50); });
  $('txp-sms-text').addEventListener('input', () => {
    clearTimeout(smsTimer);
    smsTimer = setTimeout(async () => {
      const text = $('txp-sms-text').value.trim();
      if (text.length < 15) { $('txp-sms-preview').innerHTML = ''; $('txp-sms-save').disabled = true; return; }
      try {
        const d = await postJSON('/import/sms', { text, preview: true });
        $('txp-sms-preview').innerHTML = d.count ? d.transactions.map(t => `<div class="txp-prow"><span>${esc(t.description)} <small>${esc(t.date)} · ${esc(t.category)}</small></span><b style="color:${t.amount > 0 ? 'var(--green)' : 'var(--red)'}">${t.amount > 0 ? '+' : '−'}${fmt(t.amount)}</b></div>`).join('')
          : '<div class="txp-log">No debits or credits found yet. OTPs, reminders and declined payments are skipped.</div>';
        $('txp-sms-save').disabled = !d.count;
        $('txp-sms-save').textContent = d.count ? `Add ${d.count} transaction${d.count > 1 ? 's' : ''}` : 'Add transactions';
      } catch (err) { $('txp-sms-preview').innerHTML = '<div class="txp-log">' + esc(err.message) + '</div>'; }
    }, 300);
  });
  $('txp-sms-save').addEventListener('click', async () => {
    try {
      const d = await postJSON('/import/sms', { text: $('txp-sms-text').value });
      closeModals(); toast('✅', d.added ? `Added ${d.added}` + (d.skipped ? `, ${d.skipped} were already here.` : '.') : 'All of those were already here.');
      load();
    } catch (err) { toast('⚠️', err.message); }
  });

  function openCash(prefill, fromReceipt) {
    const pick = prefill.category || 'Food & Dining';
    $('txp-cash-cat').innerHTML = (CATS.includes(pick) ? CATS : [pick, ...CATS]).map(c => `<option${c === pick ? ' selected' : ''}>${esc(c)}</option>`).join('');
    $('txp-cash-modal').dataset.kind = prefill.kind === 'credit' ? 'credit' : 'debit';
    $('txp-cash-desc').value = prefill.merchant || '';
    $('txp-cash-amt').value = prefill.amount || '';
    $('txp-cash-date').value = prefill.date || new Date().toISOString().slice(0, 10);
    $('txp-cash-date').max = new Date().toISOString().slice(0, 10);
    $('txp-cash-title').textContent = fromReceipt ? '🧾 Check the receipt' : prefill.kind === 'credit' ? '💚 Add money in' : prefill.quick ? '💵 Check and save' : '💵 Add a cash expense';
    $('txp-cash-sub').textContent = fromReceipt ? 'Finace read this from your photo. Fix anything that looks wrong, then save.' : prefill.quick ? 'Finace read this from what you typed. Fix anything that looks wrong, then save.' : 'For spending that never shows in your bank: chai, auto fares, the vegetable market.';
    $('txp-cash-modal').dataset.source = fromReceipt ? 'receipt' : 'manual';
    openModal('txp-cash-modal');
  }
  $('txp-quick').addEventListener('submit', async e => {
    e.preventDefault();
    if (!needUser()) return;
    const text = $('txp-quick-text').value.trim();
    if (text.length < 3) { $('txp-quick-text').focus(); return; }
    try {
      const d = await postJSON('/transactions/quick', { text });
      $('txp-photo').hidden = true;
      openCash({ merchant: d.description, amount: d.amount, date: d.date, category: d.category, kind: d.kind, quick: true }, false);
      $('txp-quick-text').value = '';
    } catch (err) { toast('⚠️', err.message); }
  });
  $('txp-add-cash').addEventListener('click', () => { if (!needUser()) return; $('txp-photo').hidden = true; openCash({}, false); });
  $('txp-add-receipt').addEventListener('click', () => { if (!needUser()) return; $('txp-photo-input').click(); });
  $('txp-photo-input').addEventListener('change', e => {
    const file = e.target.files[0];
    e.target.value = '';
    if (file) scanReceipt(file);
  });
  async function scanReceipt(file) {
    const img = $('txp-photo'); img.src = URL.createObjectURL(file); img.hidden = false;
    toast('🔍', 'Reading your receipt…');
    const fd = new FormData(); fd.append('file', file);
    try {
      const r = await fetch(API + '/receipts/scan', { method: 'POST', body: fd });
      const d = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(typeof d.detail === 'string' ? d.detail : 'Could not read that receipt.');
      openCash(d, true);
    } catch (err) { toast('⚠️', err.message); openCash({}, true); }
  }
  $('txp-cash-save').addEventListener('click', async () => {
    const amount = parseFloat($('txp-cash-amt').value);
    const description = $('txp-cash-desc').value.trim();
    if (!description || !(amount > 0)) { toast('⚠️', 'Add what it was and the amount.'); return; }
    try {
      const saved = await postJSON('/transactions/manual', { date: $('txp-cash-date').value, description, amount, kind: $('txp-cash-modal').dataset.kind || 'debit', category: $('txp-cash-cat').value, source: $('txp-cash-modal').dataset.source || 'manual' });
      closeModals();
      const left = saved.left, over = left && left.left < 0;
      toast(over ? '⚠️' : '✅', !left ? 'Saved.' : over ? `Saved. ${left.category} is ${fmt(left.left)} over its budget.` : `Saved. ${fmt(left.left)} left for ${left.category} this month.`);
      if (window.finaceHaptics) window.finaceHaptics[left && left.pct >= 100 ? 'long' : 'tap']($('toast'));
      load();
    } catch (err) { toast('⚠️', err.message); }
  });

  $('txp-auto').addEventListener('click', async () => {
    if (!needUser()) return;
    openModal('txp-auto-modal');
    const body = $('txp-auto-body');
    try {
      const r = await fetch(API + '/import/address'); const d = await r.json();
      if (!d.configured) {
        body.innerHTML = 'Auto-import isn\'t switched on for this Finace server yet. Until then, paste bank SMS or upload statements on the Dashboard.';
        return;
      }
      const log = (d.log || []).map(l => `<div>${l.status === 'ok' ? '✅' : l.status === 'error' ? '⚠️' : '•'} ${esc(l.detail || '')} <small>${esc((l.created_at || '').slice(0, 10))}</small></div>`).join('');
      body.innerHTML = `<p>Forward bank e-mails to your private address. Statements (PDF or CSV) and transaction-alert e-mails are added automatically.</p>
        <div class="txp-addr" id="txp-addr">${esc(d.address)}</div>
        <div class="ch-actions" style="margin-top:8px"><button class="edit-btn" type="button" id="txp-addr-copy">Copy address</button><button class="edit-btn" type="button" id="txp-addr-new">Make a new address</button></div>
        <ol class="txp-steps"><li>In Gmail or Outlook, add a forwarding rule for e-mails from your bank (for example <i>alerts@hdfcbank.net</i>) to this address.</li>
        <li>Ask your bank for e-statements by e-mail. Password-protected PDFs can't be read: upload those on the Dashboard instead.</li>
        <li>Keep this address private. Anyone who knows it could add transactions to your account; make a new one if it leaks.</li></ol>
        ${log ? '<div class="txp-log"><b>Recent imports</b>' + log + '</div>' : ''}`;
      $('txp-addr-copy').onclick = () => navigator.clipboard.writeText(d.address).then(() => toast('📋', 'Address copied.'));
      $('txp-addr-new').onclick = async () => { if (confirm('Make a new address? The old one stops working.')) { await postJSON('/import/address/regenerate', {}); $('txp-auto').click(); } };
    } catch (_) { body.textContent = "Can't load your import address right now."; }
  });

  $('txp-body').addEventListener('click', async e => {
    const del = e.target.closest('[data-del]');
    if (!del) return;
    e.stopPropagation();
    if (!confirm('Delete this entry?')) return;
    await fetch(API + '/transactions/manual/' + encodeURIComponent(del.dataset.del), { method: 'DELETE' });
    toast('🗑', 'Deleted.'); load();
  }, true);

  // Shared from another app (the service worker kept it): a receipt photo, or a bank SMS.
  async function takeShared() {
    const kind = new URLSearchParams(location.search).get('shared');
    if (!kind || !('caches' in window)) return;
    history.replaceState(null, '', 'transactions.html');
    const cache = await caches.open('finace-shared'), hit = await cache.match(kind === 'text' ? 'shared-text' : 'shared-file');
    if (!hit) return;
    await Promise.all([cache.delete('shared-text'), cache.delete('shared-file')]);
    if (!needUser()) return;
    if (kind === 'text') {
      $('txp-add-sms').click();
      $('txp-sms-text').value = (await hit.text()).slice(0, 20000);
      $('txp-sms-text').dispatchEvent(new Event('input'));
    } else scanReceipt(new File([await hit.blob()], decodeURIComponent(hit.headers.get('X-File-Name') || 'receipt.jpg'), { type: hit.headers.get('Content-Type') || 'image/jpeg' }));
  }
  takeShared().catch(err => console.warn('Shared item:', err.message));
  window.addEventListener('finace:saved', load);

  load();
})();

/* The script of household.html. */
(function () {
  'use strict';
  const API = window.FINACE_API_BASE;
  const esc = window.finaceUI.escapeHtml;
  const $ = id => document.getElementById(id);
  const inr = n => '₹' + Math.round(Math.abs(Number(n) || 0)).toLocaleString('en-IN');
  const CATEGORIES = ['Food & Dining', 'Rent & Utilities', 'Shopping', 'Transport', 'Entertainment', 'Health', 'Mobile & Internet', 'Loan / EMI', 'Education', 'Others'];
  let state = null;

  function toast(icon, text) {
    $('toast-icon').textContent = icon; $('toast-text').textContent = text;
    $('toast').classList.add('show');
    clearTimeout(toast.t); toast.t = setTimeout(() => $('toast').classList.remove('show'), 2600);
  }

  async function api(path, options) {
    const res = await fetch(API + path, options);
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'Something went wrong. Please try again.');
    return data;
  }
  const post = (path, body) => api(path, { method: body === undefined ? 'POST' : 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body || {}) });

  function art() {
    return '<svg viewBox="0 0 112 84" aria-hidden="true"><path class="fa-art-line" d="M20 40l36-26 36 26"/><rect class="fa-art-fill" x="30" y="38" width="52" height="36" rx="4"/><g class="fa-art-float"><circle class="fa-art-dot" cx="46" cy="54" r="4"/><circle class="fa-art-dot" cx="56" cy="50" r="4"/><circle class="fa-art-dot" cx="66" cy="54" r="4"/></g></svg>';
  }

  function renderStart(guest) {
    $('hh-content').innerHTML = `
      <div class="hh-start">
        <div class="card hh-intro">${art()}<div><h2>Budget together, without sharing passwords</h2>
          <p>Make a household with your partner, family or flatmates. Set shared limits for rent, groceries or trips, and see how everyone's spending adds up. Members see each other's totals only, never transactions.</p></div></div>
        ${guest ? `<div class="card" style="grid-column:1/-1">${window.finaceUI.emptyState('house', 'Sign in to start a household', '<a href="auth.html">Sign in</a> or create a free account, then invite people with a code.')}</div>` : `
        <form class="card hh-form" id="hh-create">
          <div class="card-title">Start a household</div>
          <label for="hh-name">Household name</label>
          <input class="tx-search" id="hh-name" maxlength="60" placeholder="e.g. The Sharma home" required />
          <button class="upload-btn" type="submit">Create household</button>
          <div class="hh-msg" id="hh-create-msg"></div>
        </form>
        <form class="card hh-form" id="hh-join">
          <div class="card-title">Join with a code</div>
          <label for="hh-code">Invite code</label>
          <input class="tx-search hh-code-input" id="hh-code" maxlength="12" placeholder="ABCD2345" autocomplete="off" required />
          <button class="upload-btn" type="submit">Join household</button>
          <div class="hh-msg" id="hh-join-msg"></div>
        </form>`}
      </div>`;
    if (guest) return;
    $('hh-create').addEventListener('submit', async e => {
      e.preventDefault();
      try { state = (await post('/household', { name: $('hh-name').value.trim() })).household; render(); window.finaceUI.celebrate('Household created!'); }
      catch (err) { $('hh-create-msg').textContent = err.message; }
    });
    $('hh-join').addEventListener('submit', async e => {
      e.preventDefault();
      try { state = (await post('/household/join', { code: $('hh-code').value.trim() })).household; render(); window.finaceUI.celebrate('Welcome to ' + state.name + '!'); }
      catch (err) { $('hh-join-msg').textContent = err.message; }
    });
    const params = new URLSearchParams(location.search);
    if (params.get('code')) $('hh-code').value = params.get('code').toUpperCase().slice(0, 12);
  }

  function inviteLink() {
    return location.origin + location.pathname.replace(/[^/]*$/, '') + 'household.html?code=' + encodeURIComponent(state.invite_code);
  }

  function render() {
    if (!state) { renderStart(false); return; }
    const h = state;
    const pct = h.total_limit ? Math.round((h.budgeted_spent || 0) / h.total_limit * 100) : null;
    const rows = h.budgets.length ? h.budgets.map(b => {
      const p = b.pct;
      const cls = p === null ? '' : p >= 100 ? ' over' : p >= 85 ? ' warn' : '';
      return `<div class="hh-row">${window.finaceUI.categoryTile(b.category, 36)}
        <div><div class="hh-row-name">${esc(b.category)}</div>${b.limit ? `<div class="hh-track"><div class="hh-fill${cls}" style="width:${Math.min(100, p || 0)}%"></div></div>` : ''}</div>
        <div class="hh-amt">${inr(b.spent)}<small>${b.limit ? 'of ' + inr(b.limit) + ' · ' + p + '%' : 'no limit set'}</small></div></div>`;
    }).join('') : window.finaceUI.emptyState('house', 'No shared spending yet', 'When members add bank statements, their category totals add up here. Set shared limits to track them.');
    $('hh-content').innerHTML = `
      <div class="hh-stack">
        <div class="card">
          <div class="hh-hero">
            <div><div class="hh-name">🏡 ${esc(h.name)}</div><div class="hh-sub">${h.members.length} member${h.members.length === 1 ? '' : 's'} · ${inr(h.total_spent)} spent together${pct !== null ? ` · ${pct}% of shared budgets` : ''}</div></div>
            <div class="hh-invite">${h.is_owner ? `<span class="hh-code" aria-label="Invite code">${esc(h.invite_code)}</span>
              <button class="edit-btn" type="button" id="hh-share">Invite</button>`  : '<small>Ask the owner to invite others</small>'}
              ${h.is_owner ? '<button class="edit-btn" type="button" id="hh-regen" title="Make a new code; the old one stops working">New code</button>' : ''}</div>
          </div>
        </div>
        <div class="card">
          <div class="card-head"><div class="card-title">Members</div></div>
          <div class="hh-members">${h.members.map(m => `<div class="hh-member"><span class="hh-av">${esc((m.name || '?').charAt(0).toUpperCase())}</span><div><b>${esc(m.name)}${m.is_you ? ' (you)' : ''}</b><small>${m.role === 'owner' ? 'Owner · ' : ''}${inr(m.spent)} ${h.month ? 'in ' + monthName(h.month) : 'this month'}</small></div>${m.id ? `<button class="goal-del-btn hh-remove" type="button" data-remove="${m.id}" aria-label="Remove ${esc(m.name)}">✕</button>` : ''}</div>`).join('')}</div>
        </div>
        <div class="card">
          <div class="card-head"><div class="card-title">Shared budgets</div>
            <div class="hh-actions"><span class="card-tag tag-slate">${h.total_limit ? inr(h.total_limit) + ' a month' : 'Not set'}</span><button class="edit-btn" type="button" id="hh-edit">Edit</button></div></div>
          <div class="card-body">${rows}</div>
        </div>
        <div class="hh-actions"><button class="edit-btn hh-leave" type="button" id="hh-leave">Leave household</button></div>
      </div>`;
    if ($('hh-share')) $('hh-share').addEventListener('click', share);
    if ($('hh-regen')) $('hh-regen').addEventListener('click', async () => {
      if (!confirm('Make a new invite code? The current one will stop working.')) return;
      try { state = (await post('/household/invite/regenerate')).household; render(); toast('🔑', 'New invite code ready.'); } catch (err) { toast('⚠️', err.message); }
    });
    document.querySelectorAll('[data-remove]').forEach(btn => btn.addEventListener('click', async () => {
        const who = (h.members.find(m => String(m.id) === btn.dataset.remove) || {}).name || 'this person';
        if (!confirm('Remove ' + who + ' from ' + h.name + '? The invite code will change too.')) return;
        try { state = (await api('/household/members/' + btn.dataset.remove, { method: 'DELETE' })).household; render(); toast('👋', who + ' was removed.'); } catch (err) { toast('⚠️', err.message); }
      }));
      $('hh-edit').addEventListener('click', openBudgets);
    $('hh-leave').addEventListener('click', async () => {
      if (!confirm('Leave ' + h.name + '? ' + (h.members.length === 1 ? 'You are the last member, so the household will be removed.' : 'You can join again with a code.'))) return;
      try { await post('/household/leave'); state = null; render(); toast('👋', 'You left the household.'); } catch (err) { toast('⚠️', err.message); }
    });
  }

  function monthName(key) {
    const [y, m] = String(key).split('-');
    return new Date(+y, +m - 1, 1).toLocaleDateString('en-IN', { month: 'long', year: 'numeric' });
  }

  async function share() {
    const text = `Join our household "${state.name}" on Finace to budget together. Invite code: ${state.invite_code}`;
    const url = inviteLink();
    if (navigator.share) {
      try { await navigator.share({ title: 'Finace household', text, url }); return; } catch (_) { return; }
    }
    try { await navigator.clipboard.writeText(text + '\n' + url); toast('📋', 'Invite copied. Paste it in WhatsApp or email.'); }
    catch (_) { prompt('Copy this invite:', text + ' ' + url); }
  }

  /* ── Budgets editor ── */
  function budgetRow(cat, amount) {
    const opts = [...new Set([cat, ...CATEGORIES].filter(Boolean))].map(c => `<option${c === cat ? ' selected' : ''}>${esc(c)}</option>`).join('');
    return `<div class="hh-budget-row"><select class="be-input">${opts}</select><input class="be-input" type="number" min="0" step="100" placeholder="₹ limit" value="${amount || ''}" /><button class="goal-del-btn" type="button" aria-label="Remove">🗑️</button></div>`;
  }
  function openBudgets() {
    const set = state.budgets.filter(b => b.limit);
    $('hh-budget-fields').innerHTML = (set.length ? set : [{ category: 'Rent & Utilities', limit: '' }, { category: 'Food & Dining', limit: '' }]).map(b => budgetRow(b.category, b.limit)).join('');
    $('hh-budget-msg').textContent = '';
    $('hh-budget-modal').classList.add('open');
  }
  $('hh-add-budget').addEventListener('click', () => {
    const used = [...document.querySelectorAll('#hh-budget-fields select')].map(s => s.value);
    $('hh-budget-fields').insertAdjacentHTML('beforeend', budgetRow(CATEGORIES.find(c => !used.includes(c)) || 'Others', ''));
  });
  $('hh-budget-fields').addEventListener('click', e => { if (e.target.closest('.goal-del-btn')) e.target.closest('.hh-budget-row').remove(); });
  $('hh-budget-save').addEventListener('click', async () => {
    const budgets = [...document.querySelectorAll('.hh-budget-row')].map(r => ({ category: r.querySelector('select').value, amount: Number(r.querySelector('input').value) || 0 }))
      .filter(b => b.amount > 0);
    try {
      state = (await api('/household/budgets', { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ budgets }) })).household;
      $('hh-budget-modal').classList.remove('open'); render(); toast('✅', 'Shared budgets saved.');
    } catch (err) { $('hh-budget-msg').textContent = err.message; }
  });
  $('hh-budget-modal').addEventListener('click', e => { if (e.target.id === 'hh-budget-modal' || e.target.closest('[data-close]')) $('hh-budget-modal').classList.remove('open'); });
  document.addEventListener('keydown', e => { if (e.key === 'Escape') $('hh-budget-modal').classList.remove('open'); });

  async function load() {
    const user = window.finaceAuth.getUser();
    if (!user || user.id == null) {
      window.finaceUI.showGuestBanner('You are browsing as a guest. Sign in to budget together with your household.');
      renderStart(true);
      return;
    }
    try { state = (await api('/household')).household; render(); }
    catch (err) { $('hh-content').innerHTML = '<div class="card">' + window.finaceUI.emptyState('house', "Can't load your household", esc(err.message)) + '</div>'; }
  }
  if (window.finaceUI.emptyState) load(); else document.addEventListener('DOMContentLoaded', load);
})();

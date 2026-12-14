/* The script of tax.html. */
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
  const FIELDS = [['gross_income', 'Salary / gross income for the year'], ['other_income', 'Other income (interest, rent, freelance)'],
    ['hra_exemption', 'HRA exemption (from your payslip)'], ['home_loan_interest', 'Home loan interest paid (sec 24b)'],
    ['extra_80c', 'Other 80C not in your bank (EPF, school fees)'], ['extra_nps', 'Other NPS contributions'],
    ['extra_80d', 'Other health insurance (self & family)'], ['parents_80d', "Parents' health insurance"]];
  function guestView() { guest('chart', 'Tax helper', '<a href="auth.html">Sign in</a> to compare the old and new tax regimes with your own numbers.'); }
  function capRow(label, value, cap) {
    const pct = Math.min(100, Math.round(value / cap * 100));
    return `<div class="tx-cap"><div class="tx-cap-top"><span>${label}</span><span>${inr(value)} of ${inr(cap)}</span></div><div class="pg-track"><div class="pg-fill${pct >= 100 ? '' : ''}" style="width:${pct}%"></div></div></div>`;
  }
  // From tax year 2026-27 the sections have new numbers; people still know the old ones.
  function section(key, shown) {
    const now = (data.sections || {})[key];
    return esc(shown || key) + (now ? ' (now section ' + esc(now) + ')' : '');
  }
  function render() {
    const r = data.result, inp = data.inputs, adv = data.advance_tax;
    const fyStart = parseInt(data.fy.slice(0, 4), 10);
    const fyOptions = [fyStart - 1, fyStart, fyStart + 1].filter(y => y <= new Date().getFullYear()).map(y => `${y}-${String(y + 1).slice(2)}`);
    $('page-content').innerHTML = `
      <div class="card">
        <div class="pg-hero">
          <div><div class="pg-sub">${data.new_act ? 'Tax year' : 'Financial year'} <select class="pg-input" id="tx-fy" aria-label="Tax year" style="width:auto;display:inline-block;padding:4px 8px">${fyOptions.map(f => `<option${f === data.fy ? ' selected' : ''}>${f}</option>`).join('')}</select></div>
            <div class="pg-big">${r.better === 'new' ? 'New' : 'Old'} regime saves you ${inr(r.saving)}</div>
            <div class="pg-note">Estimated with ${r.rules_year} rules${data.rules_source ? ' (' + esc(data.rules_source) + ')' : ''} for someone under 60. Check the latest Budget before you file.</div></div>
        </div>
        <div class="tx-compare">
          <div class="tx-regime${r.better === 'old' ? ' win' : ''}"><small>Old regime</small><b>${inr(r.old.total)}</b><small>Taxable ${inr(r.old.taxable)}${r.old.rebate ? ' · rebate ' + inr(r.old.rebate) : ''}</small></div>
          <div class="tx-regime${r.better === 'new' ? ' win' : ''}"><small>New regime</small><b>${inr(r.new.total)}</b><small>Taxable ${inr(r.new.taxable)}${r.new.rebate ? ' · rebate ' + inr(r.new.rebate) : ''}</small></div>
        </div>
        ${r.tips.length ? '<div class="pg-section">What to do</div><ul class="tx-tips">' + r.tips.map(t => `<li>${esc(t)}</li>`).join('') + '</ul>' : ''}
      </div>
      <div class="pg-section">Your numbers</div>
      <form class="card" id="tx-form">
        <div class="pg-form">${FIELDS.map(([k, l]) => `<div><label for="f-${k}">${l}</label><input class="pg-input" id="f-${k}" type="number" min="0" step="1000" value="${Math.round(inp[k] || 0) || ''}" inputmode="numeric" /></div>`).join('')}</div>
        <div class="pg-row" style="margin-top:12px"><label class="tx-switch"><input type="checkbox" id="f-salaried" ${inp.salaried !== false ? 'checked' : ''}/> I get a salary (standard deduction)</label>
          <button class="upload-btn" type="submit">Recalculate</button>${inp.prefilled ? '<span class="pg-note">Salary was filled in from your profile. Check it.</span>' : ''}</div>
      </form>
      <div class="pg-section">Deductions found in your transactions</div>
      <div class="card">
        ${capRow(section('80C') + ' (ELSS, PPF, LIC, tuition…)', r.deductions['80C'], 150000)}
        ${capRow(section('80CCD1B', '80CCD(1B)') + ' NPS', r.deductions['80CCD1B'], 50000)}
        ${capRow(section('80D') + ' health insurance', r.deductions['80D'], 25000)}
        <div class="pg-list">${data.items.length ? data.items.map(i => `<div class="pg-li"><span>${esc(i.desc)} <small>${esc(i.date)} · ${esc(i.section)}</small></span><b>${inr(i.amount)}</b></div>`).join('') : '<div class="pg-note">Nothing found yet this year. Payments to ELSS funds, PPF, LIC, NPS or health insurers show up here automatically.</div>'}</div>
        <p class="pg-note">Deductions count only in the old regime (except the standard deduction).${data.new_act ? ' The Income-tax Act, 2025 gave these sections new numbers from 1 April 2026; the limits stayed the same.' : ''}</p>
      </div>
      <div class="pg-section">Advance tax</div>
      <div class="card">
        <div class="tx-timeline">${adv.dates.map(d => `<div class="tx-date${d.past ? ' past' : ''}${adv.next && d.date === adv.next.date ? ' next' : ''}"><b>${new Date(d.date + 'T00:00:00').toLocaleDateString('en-IN', { day: 'numeric', month: 'short' })}</b><small>${d.cumulative_pct}% paid by then</small></div>`).join('')}</div>
        <p class="pg-sub" style="margin-top:10px">Needed only if your tax after TDS is more than ₹10,000 a year, for example with freelance, rent or capital-gains income.</p>
        <label class="tx-switch"><input type="checkbox" id="tx-remind" ${data.reminders ? 'checked' : ''}/> Remind me 7 days and 1 day before each date</label>
      </div>`;
    $('tx-fy').addEventListener('change', e => load(e.target.value));
    $('tx-remind').addEventListener('change', async e => { await api('/tax/reminders', 'PUT', { on: e.target.checked }); toast('🔔', e.target.checked ? "We'll remind you before each date." : 'Reminders off.'); });
    $('tx-form').addEventListener('submit', async e => {
      e.preventDefault();
      const body = { fy: data.fy, salaried: $('f-salaried').checked };
      FIELDS.forEach(([k]) => { body[k] = Number($('f-' + k).value) || 0; });
      data = await api('/tax', 'PUT', body); render(); toast('✅', 'Updated.');
    });
  }
  async function load(fy) { data = await api('/tax' + (fy ? '?fy=' + encodeURIComponent(fy) : '')); render(); }
  async function start() { await load(); }
  document.addEventListener('DOMContentLoaded', () => {
    ui = window.finaceUI; esc = ui.escapeHtml;
    const user = window.finaceAuth.getUser();
    if (!user || user.id == null) { guestView(); return; }
    start(user).catch(err => { $('page-content').innerHTML = '<div class="card">' + ui.emptyState('chart', "Can't load this page", esc(err.message)) + '</div>'; });
  });
})();

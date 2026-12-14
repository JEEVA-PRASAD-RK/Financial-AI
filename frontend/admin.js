/* The script of admin.html. */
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
  function guestView() { guest('chart', 'Team dashboard', 'Sign in with a team account.'); }
  function heat(pct) { return pct === null || pct === undefined ? '<span class="ad-cell pg-note">—</span>' : `<span class="ad-cell" style="background:color-mix(in srgb, var(--accent) ${Math.round(pct * .7)}%, transparent)">${pct}%</span>`; }
  const SEC_LABELS = { login_failed: 'Wrong-password sign-ins', '2fa_failed': 'Wrong two-step codes', session_reuse: 'Stolen sign-ins blocked', password_reset: 'Password resets',
    password_changed: 'Passwords changed', email_changed: 'Emails changed', '2fa_off': 'Two-step turned off', new_device: 'New-device sign-ins',
    upi_changed: 'UPI IDs changed', data_export: 'Data exports', reauth_failed: 'Failed "confirm it\'s you"', admin_view: 'Team dashboard opened' };
  function securityPanel(s) {
    if (!s) return '';
    const kpis = Object.entries(s.counts).map(([k, v]) => `<div class="card ad-kpi${(k === 'session_reuse' && v) || (k === 'login_failed' && v >= 50) ? ' ad-alert' : ''}"><b>${esc(String(v))}</b><small>${esc(SEC_LABELS[k] || k)}</small></div>`).join('');
    return `<div class="pg-section">Security (last ${s.days} days)</div>
      <div class="ad-kpis">${kpis}</div>
      <div class="ad-two">
        <div><div class="pg-section">Wrong passwords by network address</div><div class="card"><table class="ad-table"><thead><tr><th>Address</th><th>Tries</th></tr></thead>
          <tbody>${s.failed_by_ip.map(r => `<tr><td>${esc(r.ip)}</td><td>${r.count}</td></tr>`).join('') || '<tr><td colspan="2" class="pg-note">None. Good.</td></tr>'}</tbody></table>
          <p class="pg-note">Many tries from one address can be password guessing. Block it at your firewall or Cloudflare.</p></div></div>
        <div><div class="pg-section">Recent sensitive changes and team access</div><div class="card"><table class="ad-table"><thead><tr><th>When</th><th>Who</th><th>What</th></tr></thead>
          <tbody>${s.recent.map(r => `<tr><td>${esc(new Date(r.at).toLocaleString('en-IN', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }))}</td><td>${esc(r.user)}</td><td>${esc(SEC_LABELS[r.event] || r.event)}<br><small class="pg-note">${esc(r.detail)}</small></td></tr>`).join('') || '<tr><td colspan="3" class="pg-note">Nothing yet.</td></tr>'}</tbody></table></div></div>
      </div>`;
  }
  // Which banks' statements are read badly. Only counts: no names, no amounts, no files.
  function readingPanel(list) {
    return `<div class="pg-section">Statement reading by bank (30 days)</div>
      <div class="card"><table class="ad-table"><thead><tr><th>Bank</th><th>File</th><th>Read</th><th>Balance matched</th><th>Can't be checked</th><th>Needs a look</th><th>Failed</th><th>Problems</th></tr></thead>
        <tbody>${list.map(r => `<tr><td>${esc(r.bank)}</td><td>${esc(r.kind)}</td><td>${r.total}</td><td>${r.matched}</td><td>${r.unknown}</td><td>${r.check}</td><td>${r.failed}</td><td>${r.problem_pct}%</td></tr>`).join('') || '<tr><td colspan="8" class="pg-note">No statements read yet.</td></tr>'}</tbody></table>
        <p class="pg-note">Worst first. Only counts are kept, never whose statement it was.</p></div>`;
  }
  async function start() {
    let m;
    try { m = await api('/admin/metrics?days=30'); }
    catch (err) { $('page-content').innerHTML = '<div class="card">' + ui.emptyState('chart', 'Team only', esc(err.message)) + '</div>'; return; }
    const t = m.totals;
    $('page-content').innerHTML = `
      <div class="ad-kpis">${[['Users', t.users], ['Active today', t.dau], ['Active this week', t.wau], ['Active this month', t.mau], ['New in 30 days', t.signups], ['Notifications on', t.push_subscribers], ['AI cost (30 days)', inr(m.ai.cost_inr)], ['AI cost per active user', inr(m.ai.per_active_user_inr)]]
        .map(([l, v]) => `<div class="card ad-kpi"><b>${esc(String(v))}</b><small>${esc(l)}</small></div>`).join('')}</div>
      <div class="ad-two">
        <div class="card"><div class="card-title">Active people per day</div><div id="ad-active"></div></div>
        <div class="card"><div class="card-title">Sign-ups per day</div><div id="ad-signups"></div></div>
      </div>
      <div class="pg-section">Retention by sign-up week</div>
      <div class="card"><table class="ad-table"><thead><tr><th>Week of</th><th>New users</th><th>Back after a day</th><th>After a week</th><th>After a month</th></tr></thead>
        <tbody>${m.cohorts.map(c => `<tr><td>${esc(c.week)}</td><td>${c.users}</td><td>${heat(c.d1)}</td><td>${heat(c.d7)}</td><td>${heat(c.d30)}</td></tr>`).join('')}</tbody></table>
        <p class="pg-note">"Back after a week" = people from that week who used Finace again 7 or more days after signing up.</p></div>
      <div class="ad-two">
        <div><div class="pg-section">Features used (30 days)</div><div class="card"><table class="ad-table"><thead><tr><th>Feature</th><th>Uses</th><th>People</th></tr></thead>
          <tbody>${m.features.map(f => `<tr><td>${esc(f.event.replace(/_/g, ' '))}</td><td>${f.uses}</td><td>${f.people}</td></tr>`).join('') || '<tr><td colspan="3" class="pg-note">No activity yet.</td></tr>'}</tbody></table></div></div>
        <div><div class="pg-section">Heaviest AI users (30 days)</div><div class="card"><table class="ad-table"><thead><tr><th>User</th><th>Calls</th><th>Tokens</th><th>Cost</th></tr></thead>
          <tbody>${m.ai.top_users.map(u => `<tr><td>${esc(u.user)}</td><td>${u.calls}</td><td>${u.tokens.toLocaleString('en-IN')}</td><td>${inr(u.cost_inr)}</td></tr>`).join('') || '<tr><td colspan="4" class="pg-note">No AI use yet.</td></tr>'}</tbody></table>
          <p class="pg-note">Users are shown by number only.</p></div></div>
      </div>
      ${m.jobs && !m.jobs.running ? '<p class="card pg-note" role="alert"><b>Alerts and e-mails are not running.</b> Start the "Finace Alerts" program (python -m backend.jobs).</p>' : ''}
      ${readingPanel(m.statements || [])}
      ${securityPanel(m.security)}`;
    const pts = key => m.series.map(d => ({ label: new Date(d.date + 'T00:00:00').toLocaleDateString('en-IN', { day: 'numeric', month: 'short' }), short: new Date(d.date + 'T00:00:00').toLocaleDateString('en-IN', { day: 'numeric', month: 'short' }), t: Date.parse(d.date), value: d[key], tipText: String(d[key]), tip: `<b>${d.date}</b>${d[key]}` }));
    window.finaceCharts.line($('ad-active'), pts('active'), { label: 'Active people per day', height: 200, count: true });
    window.finaceCharts.bars($('ad-signups'), pts('signups').slice(-14), { label: 'Sign-ups per day', height: 200, count: true });
  }
  document.addEventListener('DOMContentLoaded', () => {
    ui = window.finaceUI; esc = ui.escapeHtml;
    const user = window.finaceAuth.getUser();
    if (!user || user.id == null) { guestView(); return; }
    start(user).catch(err => { $('page-content').innerHTML = '<div class="card">' + ui.emptyState('chart', "Can't load this page", esc(err.message)) + '</div>'; });
  });
})();

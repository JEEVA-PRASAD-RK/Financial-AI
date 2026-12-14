/* The script of Notifications.html. */
const API = window.FINACE_API_BASE || 'http://127.0.0.1:8000';
const esc = value => window.finaceUI ? window.finaceUI.escapeHtml(value) : String(value ?? '');
const MAX_NW_HISTORY = 50;
let currentUser = null;
let notifications = [];
let currentFilter = 'all';
let pendingYesId = null;

// ── STORAGE HELPERS ──
const NS = 'finace_notifs';
function loadNotifs() {
  try { return JSON.parse(localStorage.getItem(NS) || '[]'); } catch(e) { return []; }
}
function saveNotifs(arr) {
  try { localStorage.setItem(NS, JSON.stringify(arr)); } catch(e) {}
}

// ── INIT ──
window.addEventListener('DOMContentLoaded', async () => {
  const u = JSON.parse(localStorage.getItem('ft_user') || 'null');
  if (u) {
    currentUser = u;
    document.getElementById('sbAv').textContent = u.initials || (u.fullName || u.name || 'U')[0].toUpperCase();
    document.getElementById('sbName').textContent = u.fullName || u.name || '—';
    document.getElementById('sbEmail').textContent = u.email || '—';
    document.getElementById('sbLogoutBtn').style.display = 'flex';
    await generateReminders();
  } else {
    showDemoNotifications();
  }
  render();
});

function logout() {
  window.finaceAuth.logout();
}

// ── THIS MONTH'S REMINDERS ──
async function generateReminders() {
  if (!currentUser) return;
  const now = new Date();
  const monthKey = `${now.getFullYear()}-${now.getMonth()}`;
  const local = loadNotifs().filter(n => n.userId === currentUser.id);
  const server = await fetchServerNotifs();
  if (!server) {
    // Keep the saved reminders; never mix sample data into a real account.
    notifications = local.filter(n => n.type || n.monthKey === monthKey);
    showToast('!', "Couldn't refresh reminders. Showing your saved ones.");
    return;
  }
  // The server makes the reminders from what is in Net Worth now, so one for a
  // deleted or paid-off loan is gone. Only net worth changes start on a device.
  const known = new Set(server.map(n => n.id));
  const mine = [...server, ...local.filter(n => n.type === 'nw_update' && !known.has(n.id))];
  const history = mine.filter(n => n.type === 'nw_update')
    .sort((a, b) => (Date.parse(b.createdAt) || 0) - (Date.parse(a.createdAt) || 0))
    .slice(0, MAX_NW_HISTORY);
  notifications = [...mine.filter(n => n.type !== 'nw_update'), ...history];
  const daysLeft = new Date(now.getFullYear(), now.getMonth() + 1, 0).getDate() - now.getDate();
  notifications.forEach(n => { if (!n.type) updateEscalation(n, daysLeft); });

  saveNotifs([...loadNotifs().filter(n => n.userId !== currentUser.id), ...notifications]);
  syncNotifsToServer(0);
}

// ── ACCOUNT SYNC (GET/PUT /notifications) ──
async function fetchServerNotifs() {
  try {
    const res = await fetch(`${API}/notifications`);
    if (!res.ok) throw new Error(`Notifications request failed (${res.status})`);
    const data = await res.json();
    return (data.records || []).filter(n => n && n.id);
  } catch (e) {
    console.warn('[Notifications] sync', e.message);
    return null;
  }
}
let syncTimer = null;
function syncNotifsToServer(delay = 600) {
  if (!currentUser) return;
  clearTimeout(syncTimer);
  syncTimer = setTimeout(() => {
    fetch(`${API}/notifications`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ records: notifications.slice(0, 300) })
    }).catch(e => console.warn('[Notifications] save', e.message));
  }, delay);
}

function updateEscalation(notif, daysLeft) {
  if (notif.status === 'paid' || notif.status === 'dismissed') return;
  if (daysLeft <= 1 && notif.snoozeCount >= 2) {
    notif.isWarning = true;
    notif.status = 'warned';
  } else if (notif.snoozeUntil) {
    const until = new Date(notif.snoozeUntil);
    if (new Date() >= until) {
      notif.status = 'pending';
    }
  }
}

// ── DEMO (guest) ──
function showDemoNotifications() {
  const now = new Date();
  const mk = `${now.getFullYear()}-${now.getMonth()}`;
  notifications = [
    { id:'d1', itemId:1, entryType:'liability', category:'Home Loan', name:'SBI Home Loan', amount:24500, label:'EMI', outstanding:2200000, monthKey:mk, status:'pending', snoozeCount:0, snoozeUntil:null, isRead:false, isWarning:false, warningType:'orange', createdAt:now.toISOString(), updatedAt:now.toISOString() },
    { id:'d2', itemId:2, entryType:'liability', category:'Vehicle Loan', name:'Car Loan', amount:8200, label:'EMI', outstanding:380000, monthKey:mk, status:'warned', snoozeCount:2, snoozeUntil:null, isRead:false, isWarning:true, warningType:'orange', createdAt:now.toISOString(), updatedAt:now.toISOString() },
    { id:'d3', itemId:3, entryType:'asset', category:'Market Investments', name:'HDFC Flexicap SIP', amount:5000, label:'SIP instalment', outstanding:185000, monthKey:mk, status:'pending', snoozeCount:0, snoozeUntil:null, isRead:false, isWarning:false, warningType:'yellow', createdAt:now.toISOString(), updatedAt:now.toISOString() },
    { id:'d4', itemId:4, entryType:'asset', category:'Retirement Fund', name:'EPF Contribution', amount:3000, label:'monthly contribution', outstanding:520000, monthKey:mk, status:'snoozed', snoozeCount:1, snoozeUntil:null, isRead:true, isWarning:false, warningType:'yellow', createdAt:now.toISOString(), updatedAt:now.toISOString() },
    { id:'d5', itemId:5, entryType:'liability', category:'Credit Card Due', name:'HDFC Credit Card', amount:45000, label:'outstanding balance', outstanding:45000, monthKey:mk, status:'paid', snoozeCount:0, snoozeUntil:null, isRead:true, isWarning:false, warningType:'orange', createdAt:now.toISOString(), updatedAt:now.toISOString() },
  ];
}

// ── FILTER ──
function setFilter(f, btn) {
  currentFilter = f;
  document.querySelectorAll('.ftab').forEach(b => b.classList.remove('active'));
  btn.classList.add('active');
  render();
}

function getFiltered() {
  return notifications.filter(n => {
    if (currentFilter === 'unread') return !n.isRead && n.status !== 'paid';
    if (currentFilter === 'warning') return n.isWarning;
    if (currentFilter === 'liability') return n.entryType === 'liability';
    if (currentFilter === 'asset') return n.entryType === 'asset';
    if (currentFilter === 'nw_update') return n.type === 'nw_update';
    return true;
  });
}

// ── RENDER ──
function render() {
  const all = getFiltered();
  const nwUpdates = all.filter(n => n.type === 'nw_update');
  const warnings = all.filter(n => n.isWarning && n.status !== 'paid' && n.status !== 'dismissed' && n.type !== 'nw_update');
  const active = all.filter(n => !n.isWarning && n.status !== 'paid' && n.status !== 'dismissed' && n.type !== 'nw_update');
  const paid = all.filter(n => n.status === 'paid' && n.type !== 'nw_update');
  const allNotPaid = notifications.filter(n => n.status !== 'paid' && n.status !== 'dismissed');
  const unread = allNotPaid.filter(n => !n.isRead);

  document.getElementById('statTotal').textContent = notifications.length;
  document.getElementById('statUnread').textContent = unread.length;
  document.getElementById('statWarn').textContent = notifications.filter(n => n.isWarning).length;
  document.getElementById('statPaid').textContent = notifications.filter(n => n.status === 'paid').length;

  // Update bell badge in Home.html storage
  try { localStorage.setItem('finace_notif_count', unread.length); } catch(e) {}

  const warnSec = document.getElementById('warnSection');
  const paidSec = document.getElementById('paidSection');
  const emptySec = document.getElementById('emptyState');

  warnSec.style.display = warnings.length ? '' : 'none';
  paidSec.style.display = paid.length ? '' : 'none';

  // Inject NW Update section dynamically
  let nwSec = document.getElementById('nwUpdateSection');
  if (!nwSec) {
    nwSec = document.createElement('div');
    nwSec.id = 'nwUpdateSection';
    // insert before warnSection
    warnSec.parentNode.insertBefore(nwSec, warnSec);
  }
  if (nwUpdates.length) {
    nwSec.innerHTML = `
      <div class="sec-label" style="color:var(--teal)">⚖️ Net Worth Changes</div>
      <div class="notif-list">${nwUpdates.map(n => buildCard(n)).join('')}</div>`;
    nwSec.style.display = '';
  } else {
    nwSec.style.display = 'none';
  }

  document.getElementById('warnList').innerHTML = warnings.map(n => buildCard(n)).join('');
  document.getElementById('activeList').innerHTML = active.map(n => buildCard(n)).join('');
  document.getElementById('paidList').innerHTML = paid.map(n => buildPaidCard(n)).join('');

  emptySec.style.display = (warnings.length + active.length + paid.length + nwUpdates.length === 0) ? '' : 'none';

  // Mark visible as read
  all.forEach(n => { if (!n.isRead) { n.isRead = true; } });
  persistNotifs();
}

function fmtAmt(n) {
  n = Math.round(parseFloat(n) || 0);
  const sign = n < 0 ? '−' : '', a = Math.abs(n);
  if (a >= 1e7) return sign + '₹' + (a/1e7).toFixed(2) + 'Cr';
  if (a >= 1e5) return sign + '₹' + (a/1e5).toFixed(2) + 'L';
  return sign + '₹' + a.toLocaleString('en-IN');
}

function buildCard(n) {
  // ── Net Worth Update cards ─────────────────────────────────────────────────
  if (n.type === 'nw_update') return buildNWCard(n);
  if (n.type === 'budget_alert') return buildBudgetCard(n);
  if (n.type === 'bill_due') return buildBillCard(n);

  const isLiab = n.entryType === 'liability';
  const isWarn = n.isWarning;
  const isAssetWarn = isWarn && !isLiab;
  const isSnoozed = n.snoozeCount > 0 && !isWarn;

  let cardClass = 'notif-card';
  if (isWarn) cardClass += isLiab ? ' warn-orange' : ' warn-yellow';
  else cardClass += isLiab ? ' type-liab' : ' type-asset';
  if (!n.isRead) cardClass += ' unread';
  if (isSnoozed) cardClass += ` snooze-${n.snoozeCount}`;

  const iconClass = isWarn ? (isLiab ? 'warn-o' : 'warn-y') : (isLiab ? 'liab' : 'asset');
  const emoji = isWarn ? (isLiab ? '⚠️' : '!') : (isLiab ? '💸' : '🏦');

  let warnBadge = '';
  if (isWarn) {
    const cls = isLiab ? 'nwb-orange' : 'nwb-yellow';
    const label = isLiab ? '⚠ Liability warning · Unpaid this month' : '! Asset reminder · Unconfirmed this month';
    warnBadge = `<div class="notif-warn-badge ${cls}">${label}</div>`;
  }

  const desc = isLiab
    ? `Your <span class="name">${esc(n.category)}</span> ${esc(n.label)} of <span class="amt">${fmtAmt(n.amount)}</span> is due. Have you paid it this month?`
    : `Your <span class="name">${esc(n.category)}</span> ${esc(n.label)} of <span class="amt">${fmtAmt(n.amount)}</span> is scheduled. Did it go through this month?`;

  const metaTags = [
    isLiab ? '<span class="meta-tag" style="color:var(--red)">Liability</span>' : '<span class="meta-tag" style="color:var(--green)">Asset</span>',
    n.snoozeCount > 0 ? `<span class="meta-tag" style="color:var(--amber)">Reminder #${n.snoozeCount + 1}</span>` : '',
    isWarn ? `<span class="meta-tag" style="color:var(--orange)">Escalated</span>` : '',
  ].filter(Boolean).join('');

  const noBtn = !isWarn ? `<button class="btn-no" data-on-click="handleNo('${n.id}')">Not yet</button>` : '';

  return `
    <div class="${cardClass}" id="card_${n.id}">
      <div class="notif-icon ${iconClass}">${emoji}</div>
      <div class="notif-body">
        ${warnBadge}
        <div class="notif-title">${esc(n.name)} — ${esc(n.label)}</div>
        <div class="notif-desc">${desc}</div>
        <div class="notif-actions">
          <button class="btn-yes" data-on-click="handleYes('${n.id}')">✓ Yes, ${isLiab ? 'paid' : 'done'}</button>
          ${noBtn}
        </div>
        <div class="notif-meta">${metaTags}</div>
      </div>
    </div>`;
}

function buildBudgetCard(n) {
  const over = n.pct > 100;
  const cls = 'notif-card warn-yellow' + (n.isRead ? '' : ' unread');
  return `
    <div class="${cls}" id="card_${esc(n.id)}">
      <div class="notif-icon warn-y">${over ? '⚠️' : '📊'}</div>
      <div class="notif-body">
        <div class="notif-warn-badge nwb-yellow">${over ? '⚠ Over budget this month' : '! Nearly at your budget'}</div>
        <div class="notif-title">${esc(n.category)} — ${Math.round(n.pct)}% of budget</div>
        <div class="notif-desc">You've spent <span class="amt">${fmtAmt(n.amount)}</span> of your <span class="amt">${fmtAmt(n.limit)}</span> <span class="name">${esc(n.category)}</span> limit${over ? `, <span class="amt">${fmtAmt(n.amount - n.limit)}</span> over` : ''}.</div>
        <div class="notif-actions">
          <button class="btn-yes" data-on-click="go('dashboard.html')">Review budget</button>
          <button class="btn-no" data-on-click="dismissNotif('${esc(n.id)}')">Dismiss</button>
        </div>
        <div class="notif-meta"><span class="meta-tag" style="color:var(--amber)">Budget</span></div>
      </div>
    </div>`;
}

function buildBillCard(n) {
  const when = n.daysLeft === 0 ? 'today' : n.daysLeft === 1 ? 'tomorrow' : 'in ' + n.daysLeft + ' days';
  const tile = window.finaceUI && window.finaceUI.categoryTile ? window.finaceUI.categoryTile(n.category, 40) : '🔔';
  return `
    <div class="notif-card type-liab${n.isRead ? '' : ' unread'}" id="card_${esc(n.id)}">
      <div class="notif-icon" style="background:none;border:0">${tile}</div>
      <div class="notif-body">
        <div class="notif-title">${esc(n.name)} renews ${when}</div>
        <div class="notif-desc">About <span class="amt">${fmtAmt(n.amount)}</span> on ${esc(new Date(n.dueDate + 'T00:00:00').toLocaleDateString('en-IN', { day: 'numeric', month: 'short' }))}. Keep enough in the account, or cancel it first if you don't use it any more.</div>
        <div class="notif-actions">
          <button class="btn-yes" data-on-click="dismissNotif('${esc(n.id)}')">Got it</button>
          <button class="btn-no" data-on-click="go('dashboard.html')">See all bills</button>
        </div>
        <div class="notif-meta"><span class="meta-tag" style="color:var(--accent)">${n.label === 'subscription' ? 'Subscription' : 'Bill'}</span></div>
      </div>
    </div>`;
}

function dismissNotif(id) {
  notifications = notifications.map(item => item.id === id ? { ...item, status: 'dismissed', isRead: true, updatedAt: new Date().toISOString() } : item);
  persistNotifs();
  render();
  showToast('🔕', 'Alert dismissed.');
}

function buildPaidCard(n) {
  const isLiab = n.entryType === 'liability';
  return `
    <div class="notif-card" style="opacity:.6" id="card_${n.id}">
      <div class="notif-icon" style="background:rgba(0,232,122,0.12)">✅</div>
      <div class="notif-body">
        <div class="notif-title">${esc(n.name)} — ${esc(n.label)}</div>
        <div class="notif-desc"><span class="amt">${fmtAmt(n.amount)}</span> ${isLiab ? 'paid' : 'confirmed'} this month. ${isLiab ? `Remaining balance: <span class="amt">${fmtAmt(n.outstanding)}</span>` : `Holding now: <span class="amt">${fmtAmt(n.outstanding)}</span>`}</div>
        <div class="notif-meta"><span class="meta-tag" style="color:var(--green)">Completed this month</span></div>
      </div>
    </div>`;
}

// ── ACTIONS ──
function handleYes(id) {
  const n = notifications.find(x => x.id === id);
  if (!n) return;
  pendingYesId = id;
  const isLiab = n.entryType === 'liability';
  document.getElementById('confirmIcon').textContent = isLiab ? '💸' : '🏦';
  document.getElementById('confirmTitle').textContent = isLiab ? 'Confirm payment' : 'Confirm contribution';
  document.getElementById('confirmDesc').innerHTML = `Mark <strong>${esc(n.name)}</strong> ${esc(n.label)} of <strong>${fmtAmt(n.amount)}</strong> as ${isLiab ? 'paid' : 'done'} this month?<br><br>${isLiab ? `The outstanding balance will go down by <strong>${fmtAmt(n.amount)}</strong>.` : `<strong>${fmtAmt(n.amount)}</strong> will be added to this holding's value.`}`;
  document.getElementById('confirmOverlay').classList.add('open');
}

async function executeYes() {
  const savedId = pendingYesId;   // save BEFORE closing
  closeConfirm();
  const n = notifications.find(x => x.id === savedId);

  if (!n) {
    console.error('[executeYes] ✗ Notification not found!');
    return;
  }

  try {
    const { notification: updated, result } = await window.FinaceNotificationActions.markPaid(n, {
      apiBase: API,
      userId: currentUser && currentUser.id,
      allowLocalOnly: true
    });
    notifications = notifications.map(item => item.id === savedId ? updated : item);
    if (result && result.net_worth !== undefined) {
      // Paying a liability or adding to an asset both raise net worth.
      const previous = result.previous_net_worth !== undefined
        ? result.previous_net_worth
        : result.net_worth - Number(result.amount_paid ?? n.amount ?? 0);
      pushNWChangeNotif(previous, result.net_worth, `${n.entryType === 'liability' ? 'Payment' : 'Contribution'}: ${n.name}`, 'payment');
    }
    persistNotifs();
    showToast('✅', n.entryType === 'liability' ? `Payment recorded for ${n.name}.` : `Contribution added to ${n.name}.`);
    render();
  } catch (error) {
    console.warn('[Payment] Could not update networth:', error.message);
    showToast('!', error.message || 'Payment could not be recorded.');
    render();
  }
}

function handleNo(id) {
  const n = notifications.find(x => x.id === id);
  if (!n) return;
  const { notification: updated, message } = window.FinaceNotificationActions.markNotYet(n);
  notifications = notifications.map(item => item.id === id ? updated : item);
  persistNotifs();
  render();
  const icon = updated.status === 'warned' ? '⚠️' : '🔔';
  showToast(icon, message);
}

function closeConfirm() {
  document.getElementById('confirmOverlay').classList.remove('open');
  pendingYesId = null;
}

function markAllRead() {
  notifications.forEach(n => { n.isRead = true; });
  persistNotifs();
  try { localStorage.setItem('finace_notif_count', 0); } catch(e) {}
  render();
  showToast('✅', 'All notifications marked as read.');
}

function clearDismissed() {
  // Dismissed reminders and alerts stay (hidden) so the server doesn't raise them again this month.
  notifications = notifications.filter(n => n.status !== 'dismissed' || n.type !== 'nw_update');
  persistNotifs();
  render();
  showToast('🗑', 'Dismissed notifications cleared.');
}

function persistNotifs() {
  if (currentUser) {
    const others = loadNotifs().filter(n => n.userId !== currentUser.id);
    saveNotifs([...others, ...notifications]);
    syncNotifsToServer();
  }
  // Update bell count in localStorage for Home.html
  const unread = notifications.filter(n => !n.isRead && n.status !== 'paid' && n.status !== 'dismissed').length;
  try { localStorage.setItem('finace_notif_count', unread); } catch(e) {}
}

function showToast(icon, msg) {
  document.getElementById('toastIcon').textContent = icon;
  document.getElementById('toastText').textContent = msg;
  const t = document.getElementById('toast');
  t.classList.add('show');
  setTimeout(() => t.classList.remove('show'), 3200);
}

document.getElementById('confirmOverlay').addEventListener('click', function(e) {
  if (e.target === this) closeConfirm();
});

// ── MONTHLY SCHEDULER ──
// Check if we need to generate reminders for a new month
// ── NET WORTH UPDATE CARDS ───────────────────────────────────────────────────
function buildNWCard(n) {
  const gain = n.diff >= 0;
  const color = gain ? 'var(--green)' : 'var(--red)';
  const colorDim = gain ? 'rgba(0,232,122,0.10)' : 'rgba(255,77,106,0.10)';
  const borderColor = gain ? 'rgba(0,232,122,0.25)' : 'rgba(255,77,106,0.25)';
  const accentColor = gain ? 'var(--teal)' : 'var(--red)';
  const arrow = gain ? '▲' : '▼';
  const emoji = gain ? '📈' : '📉';
  const sign = gain ? '+' : '';
  const actionLabel = {add:'Entry Added', update:'Entry Updated', delete:'Entry Deleted', payment:'Payment Recorded'}[n.action] || 'Updated';
  const unreadDot = !n.isRead ? `<style>#card_${n.id}.unread::after{background:${accentColor};box-shadow:0 0 8px ${accentColor}}</style>` : '';
  return `${unreadDot}
    <div class="notif-card${!n.isRead ? ' unread' : ''}" id="card_${n.id}"
         style="border-color:${borderColor};background:${colorDim}">
      <div class="notif-icon" style="background:${colorDim};color:${color};font-size:1.2rem">${emoji}</div>
      <div class="notif-body">
        <div style="font-size:.6rem;font-weight:700;letter-spacing:2px;text-transform:uppercase;color:var(--mu);margin-bottom:4px">Net Worth Update · ${actionLabel}</div>
        <div class="notif-title" style="font-size:.92rem">${esc(n.label)}</div>
        <div class="notif-desc" style="margin-top:6px">
          Net worth changed by
          <span style="font-weight:800;color:${color}">${arrow} ${sign}${fmtAmt(Math.abs(n.diff))}</span>
          &nbsp;→&nbsp;
          <span style="font-weight:700;color:var(--text)">${fmtAmt(n.newNW)}</span>
        </div>
        <div class="notif-meta" style="margin-top:8px">
          <span class="meta-tag" style="color:${accentColor}">Net Worth Change</span>
          <span class="meta-tag" style="color:var(--mu);font-size:.62rem">${new Date(n.createdAt).toLocaleString('en-IN',{dateStyle:'medium',timeStyle:'short'})}</span>
        </div>
      </div>
    </div>`;
}

function pushNWChangeNotif(prevNW, newNW, label, action) {
  const diff = newNW - prevNW;
  if (Math.abs(diff) < 1) return;
  try {
    const u = JSON.parse(localStorage.getItem('ft_user') || 'null');
    const now = new Date();
    const notif = {
      id: `nw_${Date.now()}`,
      userId: u ? u.id : null,
      type: 'nw_update',
      action,
      label,
      prevNW,
      newNW,
      diff,
      isRead: false,
      status: 'info',
      createdAt: now.toISOString(),
      updatedAt: now.toISOString(),
    };
    // Insert at the start of the user's notifications list
    notifications.unshift(notif);
    persistNotifs();
    render();
  } catch(e) { console.warn('[NW notif]', e); }
}

// Month roll-over is handled in generateReminders().

// What the page's data-on-* attributes may call.
FinaceActions.expose({
  clearDismissed, closeConfirm, dismissNotif, executeYes, handleNo, handleYes, logout, markAllRead,
  setFilter
});

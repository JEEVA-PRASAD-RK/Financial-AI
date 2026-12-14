// dashboard.js — moved out of dashboard.html so it can be edited, linted and cached on its own.
// Loaded from the same place in the page as before (end of <body>), so globals and
// the data-on-* actions (finace-actions.js) keep working.
/* ════════════════════════════════════════════════
   THEME SYSTEM
════════════════════════════════════════════════ */
function getStoredTheme() {
  try { return localStorage.getItem('ft_theme') || localStorage.getItem('finace_theme') || localStorage.getItem('theme') || 'dark'; } catch { return 'dark'; }
}
function applyTheme(theme) {
  document.documentElement.setAttribute('data-theme', theme);
  const label = document.getElementById('theme-label');
  if (label) label.textContent = theme === 'dark' ? 'Dark' : 'Light';
  try { localStorage.setItem('ft_theme', theme); } catch(_) {}
}
function toggleTheme() {
  const current = document.documentElement.getAttribute('data-theme') || 'dark';
  const next = current === 'dark' ? 'light' : 'dark';
  applyTheme(next);
  showToast(next === 'light' ? '☀️' : '🌙', next === 'light' ? 'Switched to Light mode' : 'Switched to Dark mode');
}
// Apply immediately on load (before DOMContentLoaded to avoid flash)
applyTheme(getStoredTheme());

/* ════════════════════════════════════════════════
   CONSTANTS & STATE
════════════════════════════════════════════════ */
const now2 = new Date();
const opts = { weekday:'long', year:'numeric', month:'long', day:'numeric' };
setTimeout(() => {
  const d = document.getElementById('today-date');
  const td = document.getElementById('top-date');
  if(d) d.textContent = now2.toLocaleDateString('en-IN', opts);
  if(td) td.textContent = now2.toLocaleDateString('en-IN', opts);
}, 0);

const API = window.FINACE_API_BASE || "http://127.0.0.1:8000";
let parsedStatement = null;
let statementSource = null; // {file} or {text}: what the AI check reads again
let currentUser     = null;
let currentCatTotals = {};
let budgetEditSnapshot = {};
let budgetSpent = {}; // this month from every source (statement, phone, SMS, cash), the same figure as Home and the phone alerts
let txFilter = "all", txSearch = "", txPage = 1;
let allTxns = null; // signed in: every saved transaction (statements, SMS, receipts, manual), newest first
const TX_PER_PAGE = 15;

const CAT_ICON = {
  "Income":           { icon: "✓",  bg: "rgba(34,197,94,.12)" },
  "Salary / Income":  { icon: "💰", bg: "rgba(34,197,94,.12)" },
  "Food & Dining":    { icon: "🍽️", bg: "rgba(249,115,22,.12)" },
  "Transport":        { icon: "🚗", bg: "rgba(14,165,233,.12)" },
  "Entertainment":    { icon: "🎬", bg: "rgba(168,85,247,.12)" },
  "Health":           { icon: "💊", bg: "rgba(16,185,129,.12)" },
  "Healthcare":       { icon: "💊", bg: "rgba(16,185,129,.12)" },
  "Housing":          { icon: "🏠", bg: "rgba(79,70,229,.12)" },
  "Shopping":         { icon: "🛍️", bg: "rgba(236,72,153,.12)" },
  "Finance":          { icon: "💰", bg: "rgba(245,158,11,.12)" },
  "Loan / EMI":       { icon: "🏦", bg: "rgba(239,68,68,.12)" },
  "UPI Payment":      { icon: "📱", bg: "rgba(99,102,241,.12)" },
  "Cash / ATM":       { icon: "💵", bg: "rgba(100,116,139,.12)" },
  "Mobile & Internet":{ icon: "📡", bg: "rgba(2,132,199,.12)" },
  "Rent & Utilities": { icon: "🏡", bg: "rgba(5,150,105,.12)" },
  "Others":           { icon: "📦", bg: "rgba(100,116,139,.12)" }
};
const CAT_COLORS = {
  "Food & Dining":    "#B8926E",
  "Transport":        "#8AA0B6",
  "Entertainment":    "#A399B8",
  "Housing":          "#8696AB",
  "Shopping":         "#B08796",
  "Health":           "#6FB08F",
  "Loan / EMI":       "#C47780",
  "Salary / Income":  "#6FB08F",
  "Others":           "#8590A0",
  "UPI Payment":      "#8D9BB6",
  "Cash / ATM":       "#979089",
  "Mobile & Internet":"#7F9DB0",
  "Rent & Utilities": "#6A9F88"
};
try { const ov = localStorage.getItem('finace_cat_colors'); if (ov) Object.assign(CAT_COLORS, JSON.parse(ov)); } catch(e) {}

const SAMPLE_STATEMENT = {
  txns: [
    { date:"01 Apr", desc:"Salary Credit",       amount:85000,  raw_amount:85000,  type:"Credit", cat:"Salary / Income", page:1 },
    { date:"02 Apr", desc:"Swiggy Food Order",   amount:-648,   raw_amount:648,    type:"Debit",  cat:"Food & Dining",   page:1 },
    { date:"03 Apr", desc:"OLA Cab Ride",         amount:-320,   raw_amount:320,    type:"Debit",  cat:"Transport",       page:1 },
    { date:"05 Apr", desc:"Netflix Subscription", amount:-649,   raw_amount:649,    type:"Debit",  cat:"Entertainment",   page:1 },
    { date:"07 Apr", desc:"Electricity Bill",    amount:-1800,  raw_amount:1800,   type:"Debit",  cat:"Housing",         page:1 },
    { date:"10 Apr", desc:"Amazon Shopping",     amount:-2499,  raw_amount:2499,   type:"Debit",  cat:"Shopping",        page:1 },
    { date:"12 Apr", desc:"Pharmacy - Apollo",   amount:-540,   raw_amount:540,    type:"Debit",  cat:"Health",          page:1 },
    { date:"15 Apr", desc:"SBI Home Loan EMI",   amount:-22000, raw_amount:22000,  type:"Debit",  cat:"Loan / EMI",      page:1 },
    { date:"18 Apr", desc:"Zomato Order",        amount:-380,   raw_amount:380,    type:"Debit",  cat:"Food & Dining",   page:1 },
    { date:"20 Apr", desc:"Petrol - Indian Oil", amount:-2000,  raw_amount:2000,   type:"Debit",  cat:"Transport",       page:1 }
  ],
  totalIn: 85000, totalOut: 30836, source: "Sample Data"
};

const DEFAULT_LIMITS = {
  "Housing":15000,"Food & Dining":8000,"Transport":4000,
  "Entertainment":3000,"Health":2500,"Shopping":5000,
  "Loan / EMI":22000,"Others":3000,"Mobile & Internet":3000,
  "UPI Payment":50000,"Cash / ATM":10000,"Salary / Income":0,
  "Rent & Utilities":8000
};

const DEFAULT_GOALS = [
  { n:'Emergency Fund',    target:300000,  saved:180000, i:'🛡️', c:'var(--teal)' },
  { n:'Home Down Payment', target:1000000, saved:420000, i:'🏠', c:'var(--green)' },
  { n:'Europe Trip',       target:200000,  saved:85000,  i:'✈️', c:'var(--amber)' }
];

/* ════════ HELPERS ════════ */
function fmt(n) {
  const v = typeof n === "number" ? n : parseFloat(n) || 0;
  return "₹" + Math.round(Math.abs(v)).toLocaleString("en-IN");
}
function ci(cat) { return CAT_ICON[cat] || CAT_ICON["Others"]; }
// Bank statement text (UPI payee names, narrations) comes from outside the
// app, so it must never be inserted into the page as raw HTML.
const esc = value => window.finaceUI ? window.finaceUI.escapeHtml(value) : String(value ?? '').replace(/[&<>"']/g, ch => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch]));
const inr = value => '₹' + Math.round(Number(value) || 0).toLocaleString('en-IN');
const storageKey = base => window.finaceAuth?.userKey ? window.finaceAuth.userKey(base, currentUser) : base;
function showToast(icon, msg) {
  document.getElementById("toast-icon").textContent = icon;
  document.getElementById("toast-text").textContent = msg;
  const t = document.getElementById("toast");
  t.classList.add("show");
  setTimeout(() => t.classList.remove("show"), 3500);
}
function catIconMap(cat) {
  const m = { "Housing":"🏠","Food & Dining":"🍽️","Transport":"🚗","Entertainment":"🎬","Health":"💊","Shopping":"🛍️","Loan / EMI":"🏦","Others":"📦","Mobile & Internet":"📱","UPI Payment":"📲","Cash / ATM":"💵","Rent & Utilities":"🏘️" };
  return m[cat] || '💰';
}

/* ════════ STORAGE ════════ */
function getBudgetLimits() {
  try {
    const saved = JSON.parse(localStorage.getItem(storageKey('finace_budget_limits')) || '{}');
    return currentUser ? saved : { ...DEFAULT_LIMITS, ...saved };
  } catch { return currentUser ? {} : { ...DEFAULT_LIMITS }; }
}
async function saveBudgetToStorage(limits, changedCategories = Object.keys(limits)) {
  try { localStorage.setItem(storageKey('finace_budget_limits'), JSON.stringify(limits)); } catch(e) {}
  if (!currentUser?.id || changedCategories.length === 0) return true;
  const results = await Promise.all(changedCategories.map(async category => {
    const fd = new FormData();
    fd.append('user_id', currentUser.id);
    fd.append('category', category);
    fd.append('amount', limits[category]);
    const response = await fetch(`${API}/budget/save`, { method: 'POST', body: fd });
    return response.ok;
  }));
  return results.every(Boolean);
}
function getSavedGoals() {
  try {
    const s = localStorage.getItem(storageKey('finace_goals'));
    const goals = s ? JSON.parse(s) : (currentUser ? [] : DEFAULT_GOALS.map(g => ({ ...g })));
    return Array.isArray(goals) ? goals : [];
  } catch { return currentUser ? [] : DEFAULT_GOALS.map(g => ({ ...g })); }
}
function saveGoalsToStorage(goals) {
  try { localStorage.setItem(storageKey('finace_goals'),JSON.stringify(goals)); } catch(e) {}
}
// Goals live on the account (GET/PUT /goals); localStorage is only a fast cache.
const toApiGoal=g=>({name:String(g.n||'').slice(0,60),icon:String(g.i||'🎯').slice(0,16),target:Math.max(0,+g.target||0),saved:Math.max(0,+g.saved||0),color:g.c||'var(--teal)',target_date:g.d||null});
const fromApiGoal=g=>({n:g.name,i:g.icon||'🎯',target:+g.target||0,saved:+g.saved||0,c:g.color||'var(--teal)',d:g.target_date||''});
// Same maths as the server's goal_plan: what to put aside to arrive on time.
function goalPlan(g){
  const target=Number(g.target)||0, saved=Number(g.saved)||0, rem=Math.max(0,target-saved);
  if(!g.d||!rem) return null;
  const days=Math.round((new Date(g.d+'T00:00:00')-new Date(new Date().toDateString()))/86400000);
  if(days<0) return {overdue:true};
  return {monthly:Math.round(rem/Math.max(1,days/30.44)),weekly:Math.round(rem/Math.max(1,days/7)),by:new Date(g.d+'T00:00:00').toLocaleDateString('en-IN',{month:'short',year:'numeric'})};
}
async function pushGoalsToDB(goals) {
  if(!currentUser) return true;
  try {
    const res=await fetch(`${API}/goals`,{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({goals:goals.filter(g=>g.n).map(toApiGoal)})});
    return res.ok;
  } catch { return false; }
}
async function loadGoalsFromDB() {
  try {
    const res=await fetch(`${API}/goals`);
    if(!res.ok) throw new Error(`Goals request failed (${res.status})`);
    const remote=(await res.json()).goals||[];
    const local=getSavedGoals();
    if(remote.length) saveGoalsToStorage(remote.map(fromApiGoal));
    else if(local.length) await pushGoalsToDB(local); // first sync: move this browser's goals to the account
    renderGoals(parsedStatement?Math.max(0,parsedStatement.totalIn-parsedStatement.totalOut):0);
  } catch(e) { console.warn('loadGoalsFromDB:',e.message); }
}
function getSpendingColors() {
  try { const s=localStorage.getItem('finace_cat_colors'); return s?{...CAT_COLORS,...JSON.parse(s)}:{...CAT_COLORS}; } catch { return {...CAT_COLORS}; }
}

/* ════════ ANIMATION ════════ */
function animateCard(card, colorType) {
  const ripple = document.createElement('div');
  ripple.className = 'ripple';
  const rect = card.getBoundingClientRect();
  ripple.style.left = (rect.width/2)+'px'; ripple.style.top = (rect.height/2)+'px';
  const cols = { teal:'var(--teal-dim)', green:'var(--green-dim)', red:'var(--red-dim)', amber:'var(--amber-dim)' };
  ripple.style.background = cols[colorType]||'var(--teal-dim)';
  card.appendChild(ripple);
  setTimeout(()=>ripple.remove(),700);
  const valEl = card.querySelector('.sum-val');
  if (valEl) { valEl.classList.remove('flashing'); void valEl.offsetWidth; valEl.classList.add('flashing'); setTimeout(()=>valEl.classList.remove('flashing'),550); }
}

function getProfileImageSource(user) {
  const profile = user?.profile && typeof user.profile === 'object' ? user.profile : {};
  const candidates = [
    user?.profileImage, user?.profilePicture, user?.profilePictureUrl, user?.profile_image,
    user?.profile_picture, user?.profile_picture_url, user?.profile_image_data,
    user?.avatarUrl, user?.avatar_url, user?.avatar, user?.avatarData, user?.avatar_data,
    profile.profileImage, profile.profilePicture, profile.profilePictureUrl, profile.profile_image,
    profile.profile_picture, profile.profile_picture_url, profile.profile_image_data,
    profile.avatarUrl, profile.avatar_url, profile.avatar, profile.avatarData, profile.avatar_data,
    profile.picture, profile.photo, profile.imageUrl, profile.image_url, profile.imageData, profile.image_data
  ];
  return candidates.find(value => typeof value === 'string' && value.trim())?.trim() || '';
}

function renderSidebarProfile(user) {
  const name = user?.fullName || user?.name || user?.email?.split('@')[0] || 'Guest';
  const email = user?.email || (user ? 'Email unavailable' : 'Not logged in');
  const initial = String(user?.initials || name || email || 'G').trim().charAt(0).toUpperCase() || 'G';
  const avatar = document.getElementById('sb-av');
  const nameLink = document.getElementById('sb-uname');
  const emailLabel = document.getElementById('sb-uemail');
  if (nameLink) nameLink.textContent = name;
  if (emailLabel) emailLabel.textContent = email;
  if (!avatar) return;
  avatar.replaceChildren();
  const fallback = document.createElement('span');
  fallback.textContent = initial;
  avatar.appendChild(fallback);
  avatar.setAttribute('aria-label', `Open profile for ${name}`);
  avatar.title = name === 'Guest' ? 'Open profile' : `Open ${name}'s profile`;
  const imageSource = getProfileImageSource(user);
  if (!imageSource) return;
  const image = document.createElement('img');
  image.alt = '';
  image.setAttribute('aria-hidden', 'true');
  image.className = 'sidebar-profile-image';
  image.onload = () => { fallback.hidden = true; };
  image.onerror = () => image.remove();
  image.src = imageSource;
  avatar.appendChild(image);
}

function formatMetalRate(value) {
  const price = Number(value);
  return Number.isFinite(price) && price > 0 ? `₹${price.toLocaleString('en-IN')}/g` : 'Unavailable';
}

function showCachedMetalRates() {
  let gold = '', silver = '';
  try {
    gold = localStorage.getItem('lastGoldRate') || '';
    silver = localStorage.getItem('lastSilverRate') || '';
  } catch (_) {}
  document.getElementById('gold-rate-value').textContent = gold ? formatMetalRate(gold) : 'Unavailable';
  document.getElementById('silver-rate-value').textContent = silver ? formatMetalRate(silver) : 'Unavailable';
  document.getElementById('rates-updated').textContent = gold || silver ? 'Last saved rates' : 'Live rates unavailable';
}

async function loadMetalRates() {
  try {
    // No date: the API returns the latest available day. (Sending the UTC
    // date asked for "yesterday" before 5:30 am IST.)
    const response = await fetch(`${API}/metal-rates`);
    if (!response.ok) throw new Error(`Rates request failed (${response.status})`);
    const data = await response.json();
    const rates = Array.isArray(data.rates) ? data.rates : [];
    const gold = rates.find(rate => rate.metal === 'Gold' && rate.karat === '22KT');
    const silver = rates.find(rate => rate.metal === 'Silver');
    if (!gold && !silver) throw new Error('No metal rates returned');
    document.getElementById('gold-rate-value').textContent = formatMetalRate(gold?.price);
    document.getElementById('silver-rate-value').textContent = formatMetalRate(silver?.price);
    try {
      if (gold?.price) localStorage.setItem('lastGoldRate', gold.price);
      if (silver?.price) localStorage.setItem('lastSilverRate', silver.price);
      localStorage.setItem('lastRateUpdate', new Date().toISOString());
    } catch (_) {}
    const today = new Date().toLocaleDateString('en-CA');
    document.getElementById('rates-updated').textContent = !data.date || data.date === today
      ? 'Updated today'
      : 'As of ' + new Date(data.date + 'T00:00:00').toLocaleDateString('en-IN', { day: 'numeric', month: 'short' });
  } catch (error) {
    console.warn('Dashboard market rates:', error.message);
    showCachedMetalRates();
  }
}

/* ════════ SESSION ════════ */
function loadSession() {
  try { currentUser = window.finaceAuth?.getUser?.() || JSON.parse(localStorage.getItem('ft_user') || 'null'); } catch(_) { currentUser = null; }
  renderSidebarProfile(currentUser);
  const logoutBtn = document.getElementById('sb-logout-btn');
  const hour = new Date().getHours();
  document.getElementById('dash-greeting').textContent = hour < 12 ? 'Good morning' : hour < 17 ? 'Good afternoon' : 'Good evening';
  if (currentUser) {
    const displayName = currentUser.fullName || currentUser.name || currentUser.email?.split('@')[0] || 'there';
    document.getElementById("dash-name").textContent = displayName.split(" ")[0];
    if(logoutBtn) logoutBtn.style.display='flex';
    showLoadingState();
    loadStatementFromDB(currentUser.id);
    loadRecentTransactions();
    loadBudgetFromDB(currentUser.id);
    loadSpendingTrend();
    loadGoalsFromDB();
    loadBills();
    loadForecast();
  } else {
    applySampleData();
    renderSpendingTrend(null);
    renderBills([{name:'Netflix',category:'Entertainment',amount:649,next_date:new Date(Date.now()+3*864e5).toISOString().slice(0,10),days_left:3,kind:'subscription'},{name:'Rent',category:'Rent & Utilities',amount:22000,next_date:new Date(Date.now()+12*864e5).toISOString().slice(0,10),days_left:12,kind:'bill'},{name:'Airtel',category:'Mobile & Internet',amount:399,next_date:new Date(Date.now()+18*864e5).toISOString().slice(0,10),days_left:18,kind:'subscription'}]);
    injectGuestBanner();
  }
}

function showLoadingState() {
  document.getElementById("sum-balance").textContent="Loading…";
  ["sum-income","sum-expense","sum-savings-rate"].forEach(id=>document.getElementById(id).textContent="—");
  const loading='<p style="text-align:center;color:var(--tx-sec);font-size:.8rem;padding:28px 0">⏳ Loading…</p>';
  ["spending-body","transactions-body"].forEach(id=>document.getElementById(id).innerHTML=loading);
  renderGoals(0);
  renderBudgets({});
}

function injectGuestBanner() {
  window.finaceUI?.showGuestBanner("You're viewing sample data. Sign in to see your own dashboard.");
}

function applySampleData() {
  const s=SAMPLE_STATEMENT;
  parsedStatement={...s,credits:s.txns.filter(t=>t.amount>0),debits:s.txns.filter(t=>t.amount<0)};
  applyStatementToUI(parsedStatement);
}

function doLogout() {
  window.finaceAuth.logout();
}

async function loadBudgetFromDB(userId) {
  try {
    const [response, status] = await Promise.all([fetch(`${API}/budget/${userId}`), fetch(`${API}/budget-status`)]);
    if (status.ok) budgetSpent = Object.fromEntries((await status.json()).budgets.map(b => [b.category, b.spent]));
    if (!response.ok) throw new Error(`Budget request failed (${response.status})`);
    const data = await response.json();
    const saved = Array.isArray(data.budgets)
      ? Object.fromEntries(data.budgets.map(item => [item.category, Number(item.amount)]).filter(([, amount]) => Number.isFinite(amount)))
      : {};
    if (Object.keys(saved).length) {
      const merged = { ...getBudgetLimits(), ...saved };
      localStorage.setItem(storageKey('finace_budget_limits'), JSON.stringify(merged));
    }
    renderBudgets(currentCatTotals);
  } catch (error) {
    console.warn('loadBudgetFromDB:', error.message);
    renderBudgets(currentCatTotals);
  }
}

/* ════════ SPENDING OVER TIME ════════ */
const MONTH_NAMES=["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"];
function renderSpendingTrend(months) {
  const body=document.getElementById("trend-body");
  if(!body||!window.finaceCharts) return;
  if(months===null){ const art=window.finaceUI&&window.finaceUI.emptyState; body.innerHTML=art?art('chart','Your month-by-month story','<a href="auth.html">Sign in</a> and add statements to see how your spending changes.'):'<div class="empty-state">Sign in and add statements to see how your spending changes month to month.</div>'; return; }
  const rows=(months||[]).map(m=>{
    const [y,mo]=String(m.month).split("-").map(Number);
    const label=`${MONTH_NAMES[mo-1]||m.month} ${y}`;
    const net=(m.income||0)-(m.expense||0);
    return {label,short:MONTH_NAMES[mo-1]||m.month,value:m.expense||0,tipText:fmt(m.expense||0),
      tip:`<b>${label}</b>Spent ${fmt(m.expense||0)}<br>Received ${fmt(m.income||0)}<br>Net ${net<0?"−":""}${fmt(Math.abs(net))}`};
  });
  document.getElementById("trend-tag").textContent=rows.length?`Last ${rows.length} month${rows.length>1?"s":""}`:"No history";
  const art=window.finaceUI&&window.finaceUI.emptyState;
  window.finaceCharts.bars(body,rows,{label:"Monthly spending",height:210,empty:art?art('chart','No spending history yet','Add a bank statement and each month shows up here.'):"Add a bank statement to start your monthly spending history."});
}
function renderBills(bills) {
  const body=document.getElementById('bills-body');
  if(!body) return;
  const ui=window.finaceUI||{};
  if(!bills||!bills.length){
    body.innerHTML=ui.emptyState?ui.emptyState('bills','No repeating bills yet','Finace spots subscriptions and monthly bills (rent, Netflix, phone, EMIs) once a statement shows them.'):'<div class="empty-state">No repeating bills found yet.</div>';
    document.getElementById('bills-tag').textContent='Auto-detected';
    return;
  }
  const monthly=bills.reduce((s,b)=>s+b.amount,0);
  document.getElementById('bills-tag').textContent=`≈ ${fmt(monthly)}/month`;
  body.innerHTML=bills.slice(0,6).map(b=>{
    const soon=b.days_left<=3;
    const when=b.days_left===0?'Due today':b.days_left===1?'Due tomorrow':`In ${b.days_left} days`;
    const tile=ui.categoryTile?ui.categoryTile(b.category,36):'';
    return `<div class="tx-row bill-row">${tile}<div class="tx-info"><div class="tx-name">${esc(b.name)}</div><div class="tx-cat">${b.kind==='subscription'?'Subscription':'Monthly bill'} · next ${esc(new Date(b.next_date+'T00:00:00').toLocaleDateString('en-IN',{day:'numeric',month:'short'}))}</div></div><div style="text-align:right"><div class="tx-amt">${fmt(b.amount)}</div><div class="bill-when${soon?' soon':''}">${when}</div></div></div>`;
  }).join('');
}
async function loadBills() {
  try {
    const res=await fetch(`${API}/insights/bills`);
    if(!res.ok) throw new Error(`Bills failed (${res.status})`);
    renderBills((await res.json()).bills||[]);
  } catch(e) { console.warn('loadBills:',e.message); renderBills([]); }
}
async function loadForecast() {
  try {
    const res=await fetch(`${API}/insights/forecast`);
    if(!res.ok) return;
    const f=(await res.json()).forecast;
    const el=document.getElementById('trend-forecast');
    if(!f||f.complete||!f.spent){ el.hidden=true; return; }
    const month=new Date(f.month+'-01T00:00:00').toLocaleDateString('en-IN',{month:'long'});
    const vs=f.last_month?(f.projected>f.last_month?` · ${fmt(f.projected-f.last_month)} more than last month`:` · ${fmt(f.last_month-f.projected)} less than last month`):'';
    el.innerHTML=`<span aria-hidden="true">🔮</span> At this pace you'll spend <b>${fmt(f.projected)}</b> in ${esc(month)}${esc(vs)}`;
    el.hidden=false;
  } catch(_) {}
}

async function loadSpendingTrend() {
  try {
    const res=await fetch(`${API}/insights/monthly?months=6`);
    if(!res.ok) throw new Error(`Monthly insights failed (${res.status})`);
    const data=await res.json();
    renderSpendingTrend(data.months||[]);
  } catch(e) {
    console.warn("loadSpendingTrend:",e.message);
    const body=document.getElementById("trend-body");
    if(body) body.innerHTML='<div class="empty-state">Spending history is unavailable right now.</div>';
  }
}

// Every saved transaction, newest first by its own date, whichever statement
// or import it came from. Recent Transactions and View All show these.
async function loadRecentTransactions() {
  try {
    const res=await fetch(`${API}/transactions/all`);
    if(!res.ok) throw new Error(`Transactions request failed (${res.status})`);
    const rows=(await res.json()).transactions||[];
    allTxns=rows.map(t=>normaliseTransaction({...t,date:showDate(t.date)}));
    renderRecentTransactions(allTxns.slice(0,6));
    document.getElementById("transactions-count").textContent=`${allTxns.length} total`;
  } catch(e) { console.warn("loadRecentTransactions:",e.message); }
}

async function loadStatementFromDB(userId) {
  try {
    const res=await fetch(`${API}/statement/${userId}`);
    if (!res.ok) throw new Error(`Statement request failed (${res.status})`);
    const data=await res.json();
    if(data.statement){
      const s=data.statement;
      // The server sends the statement with the newest dates, not the newest upload.
      const txns=newestFirst(JSON.parse(s.transactions_json||"[]").map(normaliseTransaction));
      const credits=txns.filter(t=>t.amount>0),debits=txns.filter(t=>t.amount<0);
      const period=s.period_end?{start:parseTxnDate(s.period_start),end:parseTxnDate(s.period_end)}:txnPeriod(txns);
      parsedStatement={txns,totalIn:credits.reduce((a,t)=>a+t.raw_amount,0),totalOut:debits.reduce((a,t)=>a+t.raw_amount,0),credits,debits,source:s.period_label||"Saved Statement",period};
      applyStatementToUI(parsedStatement);
      document.getElementById("stmt-badge").style.display="inline-flex";
    } else { showEmptyState(); }
  } catch(e) { console.warn("loadStatementFromDB:",e.message); showEmptyState(); }
}

function showEmptyState() {
  ["sum-balance","sum-income","sum-expense","sum-savings-rate"].forEach(id=>document.getElementById(id).textContent="—");
  document.getElementById("sum-income-change").textContent="No statement uploaded yet";
  document.getElementById("sum-expense-change").textContent="No statement uploaded yet";
  document.getElementById("sum-savings-note").textContent="Upload a statement to begin";
  renderSpending({}, 0);
  // SMS, receipts and manual entries still count as recent transactions.
  renderRecentTransactions((allTxns||[]).slice(0,6));
  renderBudgets(currentCatTotals);
  document.getElementById("transactions-count").textContent=`${allTxns?allTxns.length:0} total`;
  const tag=document.getElementById("budgets-ok-tag");
  if(tag && !Object.values(getBudgetLimits()).some(value => Number(value) > 0)){tag.textContent="Not set";tag.className="card-tag tag-slate";}
  renderGoals(0);
}

/* ════════ DATES ════════ */
// The formats the server reads (insights.parse_txn_date). A date with no year
// ("05 Mar") is the latest such day that is not in the future.
const MONTH_INDEX={jan:0,feb:1,mar:2,apr:3,may:4,jun:5,jul:6,aug:7,sep:8,oct:9,nov:10,dec:11};
function parseTxnDate(raw) {
  const s=String(raw||"").trim(); let y,m,d,guessed=false,x;
  if((x=s.match(/^(\d{4})-(\d{1,2})-(\d{1,2})/))){y=+x[1];m=+x[2]-1;d=+x[3];}
  else if((x=s.match(/^(\d{1,2})[\/\-.](\d{1,2})[\/\-.](\d{2,4})/))){d=+x[1];m=+x[2]-1;y=+x[3];if(y<100)y+=2000;}
  else if((x=s.match(/^(\d{1,2})[\s\-]([A-Za-z]{3})[A-Za-z]*[\s\-,']*(\d{2,4})?/))&&MONTH_INDEX[x[2].toLowerCase()]!==undefined){
    d=+x[1];m=MONTH_INDEX[x[2].toLowerCase()];
    if(x[3]){y=+x[3];if(y<100)y+=2000;}else{y=new Date().getFullYear();guessed=true;}
  } else return null;
  let when=new Date(y,m,d);
  if(when.getFullYear()!==y||when.getMonth()!==m||when.getDate()!==d) return null;
  if(guessed&&when.getTime()>Date.now()+864e5) when=new Date(y-1,m,d);
  return when;
}
function txnTime(t){const d=parseTxnDate(t.date);return d?d.getTime():-Infinity;}
// Newest first by transaction date; rows without a readable date go last, in their own order.
function newestFirst(txns){return txns.map((t,i)=>[t,i]).sort((a,b)=>(txnTime(b[0])-txnTime(a[0]))||(a[1]-b[1])).map(p=>p[0]);}
// First and last day on a statement (days after today are misreads and don't count).
function txnPeriod(txns){
  const days=txns.map(t=>parseTxnDate(t.date)).filter(d=>d&&d.getTime()<=Date.now()+864e5);
  return days.length?{start:new Date(Math.min(...days)),end:new Date(Math.max(...days))}:null;
}
function periodLabel(period){
  if(!period||!period.start||!period.end) return "";
  const {start,end}=period, mon=d=>MONTH_NAMES[d.getMonth()], full=d=>`${mon(d)} ${d.getFullYear()}`;
  if(start.getFullYear()!==end.getFullYear()) return `${full(start)} – ${full(end)}`;
  return start.getMonth()===end.getMonth()?full(end):`${mon(start)} – ${full(end)}`;
}
// "2026-03-05" (the server's format) reads as "05 Mar 2026"; other formats stay as written.
function showDate(raw){
  if(!/^\d{4}-\d{2}-\d{2}$/.test(String(raw||""))) return raw||"";
  const d=parseTxnDate(raw);
  return d?`${String(d.getDate()).padStart(2,"0")} ${MONTH_NAMES[d.getMonth()]} ${d.getFullYear()}`:raw;
}

/* ════════ NORMALISE TX ════════ */
function normaliseTransaction(t) {
  let rawAmt=0,signedAmt=0;
  if(typeof t.amount==="number"&&!isNaN(t.amount)){signedAmt=t.amount;rawAmt=Math.abs(t.amount);}
  else if(typeof t.debit==="number"&&typeof t.credit==="number"){rawAmt=t.debit>0?t.debit:t.credit;signedAmt=t.credit>0?t.credit:-t.debit;}
  else{const pa=v=>(v===undefined||v===null||v===""||v==="-")?0:parseFloat(String(v).replace(/[₹,\s]/g,""))||0;const d=pa(t.debit),c=pa(t.credit);if(c>0&&d===0){rawAmt=c;signedAmt=c;}else if(d>0&&c===0){rawAmt=d;signedAmt=-d;}else{rawAmt=pa(t.amount||t.raw_amount||0);signedAmt=rawAmt;}}
  let txnType=(t.type||t.txn_type||"").toUpperCase();
  if(!txnType||txnType==="UNKNOWN") txnType=signedAmt>0?"CREDIT":"DEBIT";
  if(txnType==="CREDIT") txnType="Credit";
  if(txnType==="DEBIT")  txnType="Debit";
  if(txnType==="Credit"&&signedAmt<0) signedAmt=rawAmt;
  if(txnType==="Debit"&&signedAmt>0)  signedAmt=-rawAmt;
  return{date:t.date||"",desc:t.desc||t.description||t.narration||t.particulars||"",amount:signedAmt,raw_amount:rawAmt,type:txnType,cat:t.cat||t.category||"Others",page:t.page||1};
}

/* ════════ APPLY TO UI ════════ */
function applyStatementToUI({txns,totalIn,totalOut,credits,debits,source,period}) {
  const net=totalIn-totalOut;
  const savPct=totalIn>0?Math.round((net/totalIn)*100):0;
  document.getElementById("sum-income").textContent=fmt(totalIn);
  document.getElementById("sum-expense").textContent=fmt(totalOut);
  document.getElementById("sum-balance").textContent=fmt(net);
  document.getElementById("sum-income-change").textContent=`✓ ${credits.length} credit transactions`;
  document.getElementById("sum-expense-change").textContent=`${debits.length} debit transactions`;
  const rateEl=document.getElementById("sum-savings-rate");
  const noteEl=document.getElementById("sum-savings-note");
  rateEl.textContent=savPct+"%";
  rateEl.style.color=savPct>=20?"var(--green)":savPct>=10?"var(--amber)":"var(--red)";
  noteEl.textContent=savPct>=20?"✓ Above target 20%":savPct>=10?"→ Target: 20%+":"⚠ Below target";
  noteEl.style.color=rateEl.style.color;
  const catTotals={};
  debits.forEach(t=>{catTotals[t.cat]=(catTotals[t.cat]||0)+t.raw_amount;});
  currentCatTotals=catTotals;
  renderSpending(catTotals,totalOut);
  // Which dates these totals cover: the statement's own period, not "this month".
  const spendTag=document.getElementById("spending-tag");
  if(spendTag) spendTag.textContent=periodLabel(period||txnPeriod(txns))||"This Month";
  // Recent = newest by date across everything saved (signed in), else this statement newest first.
  const recent=allTxns||newestFirst(txns);
  renderRecentTransactions(recent.slice(0,6));
  renderBudgets(catTotals);
  renderGoals(Math.max(0,net));
  document.getElementById("transactions-count").textContent=`${recent.length} total`;
  const badge=document.getElementById("stmt-badge");
  const isSample = source === "Sample Data";
  badge.textContent = isSample ? "Sample data" : "Statement loaded";
  badge.style.display="inline-flex";
  badge.title=isSample ? "Showing example numbers" : (source||"Statement")+" · loaded";
}

/* ── RENDER FUNCTIONS ── */
function renderSpending(catTotals,totalOut) {
  const sorted=Object.entries(catTotals).sort((a,b)=>b[1]-a[1]).slice(0,7);
  document.getElementById("spending-body").innerHTML=sorted.length
    ?sorted.map(([cat,amt])=>{const pct=totalOut>0?Math.round((amt/totalOut)*100):0;return `<div class="bar-row"><div class="bar-meta"><div class="bar-label">${ci(cat).icon} ${esc(cat)}</div><div class="bar-val">${fmt(amt)} · ${pct}%</div></div><div class="bar-track"><div class="bar-fill" style="width:${pct}%;background:${esc(CAT_COLORS[cat]||'#64748b')}"></div></div></div>`;}).join('')
    :'<p style="text-align:center;color:var(--tx-sec);font-size:.8rem;padding:18px 0">No expense data</p>';
}

function renderRecentTransactions(txns) {
  document.getElementById("transactions-body").innerHTML=txns.length
    ?txns.map(t=>`<div class="tx-row"><div class="tx-ic" style="background:${ci(t.cat).bg}">${ci(t.cat).icon}</div><div class="tx-info"><div class="tx-name" title="${esc(t.desc)}">${esc((t.desc||"").slice(0,30))}</div><div class="tx-cat">${esc(t.date)} · ${esc(t.cat)}</div></div><div><div class="tx-amt" style="color:${t.amount>=0?'var(--green)':'var(--red)'}">${t.amount>=0?'+':'-'}${fmt(t.raw_amount)}</div></div></div>`).join('')
    :'<p style="color:var(--tx-sec);font-size:.8rem">No transactions.</p>';
}

function renderBudgets(statementTotals) {
  const catTotals = { ...statementTotals, ...budgetSpent };
  const LIMITS=getBudgetLimits();
  const rows=Object.entries(LIMITS).filter(([category,limit])=>category!=="Income"&&category!=="Salary / Income"&&Number(limit)>0).sort((a,b)=>(catTotals[b[0]]||0)-(catTotals[a[0]]||0)).slice(0,8);
  let over=0;
  document.getElementById("budgets-body").innerHTML=rows.length
    ?rows.map(([cat,limit])=>{
      const spent=Number(catTotals[cat])||0;
      const pct=Math.round((spent/Number(limit))*100);
      // Over budget only once the limit is actually exceeded; 90–100% is a warning.
      const isOver=pct>100, isNear=!isOver&&pct>=90;
      if(isOver)over++;
      const col=isOver?"var(--red)":isNear?"var(--amber)":(CAT_COLORS[cat]||"var(--teal)");
      const tone=isOver?'var(--red)':isNear?'var(--amber)':'var(--tx-sec)';
      const note=isOver?` — ${inr(spent-Number(limit))} over budget`:isNear?" — close to your limit":"";
      return `<div class="budget-row"><div class="budget-top"><div class="budget-name">${ci(cat).icon} ${esc(cat)}</div><div class="budget-nums" style="color:${tone}">${inr(spent)} / ${inr(limit)}</div></div><div class="budget-bar-track"><div class="budget-bar-fill" style="width:${Math.min(pct,100)}%;background:${esc(col)}"></div></div><div class="budget-note" style="color:${tone}">${pct}% used${note}</div></div>`;
    }).join('')
    :'<p class="empty-state">No budget limits saved yet. Use Edit to set your limits.</p>';
  const tag=document.getElementById("budgets-ok-tag");
  tag.textContent=rows.length===0?"Not set":over>0?over+" Over budget":rows.length+" Active";
  tag.className="card-tag "+(over>0?"tag-red":rows.length?"tag-green":"tag-slate");
}

function renderGoals(monthlySavings) {
  const goals=getSavedGoals();
  if(currentUser&&window.finaceUI&&window.finaceUI.celebrateGoals) window.finaceUI.celebrateGoals(goals.map(g=>({name:g.n,target:Number(g.target)||0,saved:Number(g.saved)||0})));
  const body=document.getElementById('goals-body');
  const cnt=document.getElementById('goals-count-tag');
  if(cnt) cnt.textContent=goals.length+' Goals';
  if(!body) return;
  if(!goals.length){body.innerHTML='<div style="text-align:center;color:var(--tx-sec);padding:18px;font-size:.8rem">No goals yet. Click ✏️ Edit to add one.</div>';return;}
  body.innerHTML=goals.map(g=>{
    const target=Number(g.target)||0, saved=Number(g.saved)||0;
    // A new goal starts with target 0, which used to render "NaN%".
    const pct=target>0?Math.min(100,Math.round((saved/target)*100)):0;
    const rem=Math.max(0,target-saved);
    const mo=(rem>0&&typeof monthlySavings==='number'&&monthlySavings>0)?Math.ceil(rem/monthlySavings):null;
    const plan=goalPlan(g);
    const status=target<=0?' · set a target':rem===0?' · reached 🎉':plan&&plan.overdue?' · past its date':plan?` · save ${inr(plan.monthly)}/mo to reach by ${plan.by}`:mo?` · ~${mo}mo left`:' · add a date for a plan';
    const color=esc(g.c||'var(--teal)');
    return `<div class="goal-row"><div class="goal-top"><div class="goal-pic${pct>=100?' full':''}" aria-hidden="true"><i>${esc(g.i||'🎯')}</i><i class="on" style="clip-path:inset(${100-pct}% 0 0 0)">${esc(g.i||'🎯')}</i></div><div class="goal-info"><div class="goal-name">${esc(g.n)}</div><div class="goal-sub">${inr(saved)} of ${inr(target)}${status}</div></div><div class="goal-pct" style="color:${color}">${pct}%</div></div><div class="goal-bar-track"><div class="goal-bar-fill" style="width:${pct}%;background:${color}"></div></div></div>`;
  }).join('');
}

/* ════════ BUDGET EDIT ════════ */
function openBudgetEdit() {
  const limits=getBudgetLimits();
  budgetEditSnapshot = { ...limits };
  const spentNow={...currentCatTotals,...budgetSpent};
  const cats=[...new Set([...Object.keys(limits),...Object.keys(currentCatTotals),...Object.keys(DEFAULT_LIMITS)])].filter(c=>c!=='Salary / Income'&&c!=='Income');
  document.getElementById('budget-edit-fields').innerHTML=cats.map(cat=>{const spent=Math.round(spentNow[cat]||0);const lim=limits[cat]??'';const isOver=Number(lim)>0&&spent/Number(lim)>.9;const spentHtml=spent>0?`<span style="color:${isOver?'var(--red)':'var(--tx-sec)'};font-weight:500;margin-left:auto">Spent: ₹${spent.toLocaleString('en-IN')}</span>`:'';return `<div class="be-row"><div class="be-label">${catIconMap(cat)} ${esc(cat)}${spentHtml}</div><input class="be-input" type="number" min="0" step="500" id="blimit_${cat.replace(/[^a-z0-9]/gi,'_')}" value="${esc(lim)}" placeholder="Monthly limit (₹)" /></div>`;}).join('');
  document.getElementById('budget-edit-modal').classList.add('open');
}
function closeBudgetEdit() { document.getElementById('budget-edit-modal').classList.remove('open'); }
function saveBudgetLimits() {
  const limits=getBudgetLimits();
  const categories=[...new Set([...Object.keys(DEFAULT_LIMITS),...Object.keys(currentCatTotals),...Object.keys(limits)])];
  document.querySelectorAll('[id^="blimit_"]').forEach(inp=>{const val=inp.value.trim()===''?NaN:parseFloat(inp.value);if(Number.isFinite(val)&&val>=0){const raw=inp.id.replace('blimit_','');categories.forEach(cat=>{if(cat.replace(/[^a-z0-9]/gi,'_')===raw) limits[cat]=val;});}});
  const changed=categories.filter(cat=>limits[cat]!==budgetEditSnapshot[cat]&&Number.isFinite(Number(limits[cat])));
  const sync=saveBudgetToStorage(limits,changed);
  closeBudgetEdit();
  renderBudgets(currentCatTotals);
  sync.then(ok=>{if(ok&&currentUser?.id)loadBudgetFromDB(currentUser.id);showToast(ok?'✓':'!',ok?'Budget limits saved.':`Saved on this device; server sync failed.`);}).catch(error=>{console.warn('saveBudgetLimits:',error.message);showToast('!',`Saved on this device; server sync failed.`);});
}

/* ════════ GOALS EDIT ════════ */
function openGoalsEdit() {
  const goals=getSavedGoals();
  document.getElementById('goals-edit-fields').innerHTML=goals.map((g,i)=>buildGoalField(g,i)).join('');
  document.getElementById('goals-edit-modal').classList.add('open');
}
const GOAL_PICTURES=['🎯','🏠','🚗','🛵','✈️','🎓','💍','👶','📱','💻','🛡️','🪔'];
function pickGoalPicture(i,btn) {
  document.getElementById('gi_'+i).value=btn.textContent;
  document.getElementById('ge_'+i).textContent=btn.textContent;
  btn.parentElement.querySelectorAll('button').forEach(b=>b.setAttribute('aria-pressed',String(b===btn)));
}
function buildGoalField(g,i) {
  return `<div class="goal-edit-row" id="gf_${i}"><div class="goal-edit-row-top"><span class="goal-edit-emoji" id="ge_${i}">${esc(g.i||'🎯')}</span><input placeholder="Goal name" value="${esc(g.n)}" maxlength="60" id="gn_${i}" style="flex:1;padding:5px 8px;border-radius:7px;border:1px solid var(--border);background:var(--bg-base);color:var(--tx-pri);font-size:.82rem;font-family:'Outfit',sans-serif;outline:none"/><button class="goal-del-btn" data-on-click="removeGoalField(${i})">🗑️</button></div><div class="goal-edit-inputs"><div class="goal-pics" role="group" aria-label="Picture">${GOAL_PICTURES.map(p=>`<button type="button" aria-pressed="${p===(g.i||'🎯')}" data-on-click="pickGoalPicture('${i}',this)">${p}</button>`).join('')}<input value="${esc(g.i||'🎯')}" maxlength="4" id="gi_${i}" aria-label="Another picture (emoji)"/></div><div><label>Target (₹)</label><input type="number" value="${esc(g.target)}" id="gt_${i}" min="0"/></div><div><label>Saved So Far (₹)</label><input type="number" value="${esc(g.saved)}" id="gs_${i}" min="0"/></div><div><label>Reach by</label><input type="date" value="${esc(g.d||'')}" id="gd_${i}" min="${new Date().toISOString().slice(0,10)}"/></div></div></div>`;
}
function addGoalField() {
  const fields=document.getElementById('goals-edit-fields');
  const newIdx=Date.now();
  const div=document.createElement('div');
  div.innerHTML=buildGoalField({n:'',i:'🎯',target:0,saved:0,d:'',c:'var(--teal)'},newIdx);
  fields.appendChild(div.firstElementChild);
}
function removeGoalField(i) { const el=document.getElementById('gf_'+i); if(el) el.remove(); }
function saveGoals() {
  const fields=document.getElementById('goals-edit-fields');
  const rows=fields.querySelectorAll('.goal-edit-row');
  const COLORS=['var(--teal)','var(--green)','var(--amber)','var(--violet)'];
  const goals=[];
  rows.forEach((row,idx)=>{const sfx=row.id.replace('gf_','');const n=document.getElementById('gn_'+sfx)?.value?.trim();const i=document.getElementById('gi_'+sfx)?.value?.trim()||'🎯';const target=Math.max(0,parseFloat(document.getElementById('gt_'+sfx)?.value)||0);const saved=Math.max(0,parseFloat(document.getElementById('gs_'+sfx)?.value)||0);const d=document.getElementById('gd_'+sfx)?.value||'';if(n) goals.push({n,i,target,saved,d,c:COLORS[idx%COLORS.length]});});
  saveGoalsToStorage(goals);
  renderGoals(parsedStatement?Math.max(0,parsedStatement.totalIn-parsedStatement.totalOut):0);
  closeGoalsEdit();
  window.finaceHaptics?.tap();
  pushGoalsToDB(goals).then(ok=>showToast(ok?'✅':'!',ok?'Goals saved!':'Saved on this device only. Could not reach your account; try saving again.'));
}
function closeGoalsEdit() { document.getElementById('goals-edit-modal').classList.remove('open'); }

/* ════════ SPENDING COLOR EDIT ════════ */
function openSpendingEdit() {
  const colors=getSpendingColors();
  const cats=[...new Set([...Object.keys(CAT_COLORS),...Object.keys(currentCatTotals)])];
  document.getElementById('spending-edit-fields').innerHTML=cats.map(cat=>{const col=colors[cat]||'#64748b';return `<div style="display:flex;align-items:center;gap:10px;padding:7px 0;border-bottom:1px solid var(--border)"><span style="font-size:.95rem;width:22px;text-align:center">${ci(cat).icon}</span><span style="flex:1;font-size:.82rem;font-weight:600;color:var(--tx-pri)">${esc(cat)}</span><input type="color" value="${esc(col)}" id="cc_${cat.replace(/[^a-z0-9]/gi,'_')}" style="width:36px;height:30px;border:none;border-radius:7px;cursor:pointer;padding:2px;background:none"/></div>`;}).join('');
  document.getElementById('spending-edit-modal').classList.add('open');
}
function saveSpendingColors() {
  const cats=[...new Set([...Object.keys(CAT_COLORS),...Object.keys(currentCatTotals)])];
  const overrides={};
  cats.forEach(cat=>{const el=document.getElementById('cc_'+cat.replace(/[^a-z0-9]/gi,'_'));if(el) overrides[cat]=el.value;});
  try{localStorage.setItem('finace_cat_colors',JSON.stringify(overrides));}catch(e){}
  Object.assign(CAT_COLORS,overrides);
  if(parsedStatement){const catTotals={};parsedStatement.debits.forEach(t=>{catTotals[t.cat]=(catTotals[t.cat]||0)+t.raw_amount;});renderSpending(catTotals,parsedStatement.totalOut);renderBudgets(catTotals);}
  closeSpendingEdit();
  showToast('✅','Category colours saved!');
}
function closeSpendingEdit() { document.getElementById('spending-edit-modal').classList.remove('open'); }

/* ════════ UPLOAD MODAL ════════ */
function openUploadModal()  { document.getElementById("upload-modal").classList.add("open"); resetModal(); }
function closeUploadModal() { document.getElementById("upload-modal").classList.remove("open"); }
function resetModal() {
  delete document.getElementById("ai-check-btn").dataset.done;
  document.getElementById("stmt-text").value="";
  document.getElementById("parse-status").style.display="none";
  document.getElementById("parsed-preview").style.display="none";
  document.getElementById("apply-btn").style.display="none";
  document.getElementById("stmt-file").value="";
  window.finaceStatement.hide();
  readingNow++;
  document.getElementById("pp-ai").hidden=true;
  statementSource=null;
  if(stopPasswordWait) stopPasswordWait();
}
function handleDragOver(e)  { e.preventDefault(); document.getElementById("drop-zone").classList.add("drag-over"); }
function handleDragLeave()  { document.getElementById("drop-zone").classList.remove("drag-over"); }
function handleDrop(e) { e.preventDefault(); document.getElementById("drop-zone").classList.remove("drag-over"); const f=e.dataTransfer.files[0]; if(f) processFile(f); }
function handleFileSelect(i) { const f=i.files[0]; if(f) processFile(f); }

const PHOTO_TYPES=["png","jpg","jpeg","webp","heic","heif"];
const FILE_TYPES=["pdf","xlsx","xls","csv","txt"];
// Choosing another file while one is still being read makes the older one stop.
let readingNow=0;
async function processFile(file,columns=null,password="") {
  const mine=++readingNow;
  if(stopPasswordWait) stopPasswordWait();
  window.finaceStatement.hide();
  document.getElementById("parsed-preview").style.display="none";
  document.getElementById("apply-btn").style.display="none";
  const ext=file.name.split(".").pop().toLowerCase(), photo=PHOTO_TYPES.includes(ext);
  if(!photo&&!FILE_TYPES.includes(ext)){showParseStatus("err","❌ Upload a PDF, Excel, CSV or TXT statement, or a photo of it.");return;}
  if(file.size>10*1024*1024){showParseStatus("err","❌ Statements can be up to 10 MB.");return;}
  if(!currentUser?.id&&(photo||ext.startsWith("xls"))){showParseStatus("err",`❌ Sign in to read ${photo?"statement photos":"Excel files"}. PDFs and CSVs work without signing in.`);return;}
  showParseStatus("loading",photo?`Reading the photo ${esc(file.name)}… this can take a few seconds`:`Reading ${esc(file.name)}…`);
  try {
    if(!currentUser?.id&&ext!=="pdf"){
      const text=await file.text().catch(()=>"");
      if(!text.trim()) throw new Error("That file is empty.");
      await parseAndPreview(text,file.name);
      return;
    }
    const inSteps=!!currentUser?.id&&!photo;
    const onProgress=job=>{if(mine===readingNow) showReadingProgress(job,file.name);};
    let data;
    for(;;){
      data=inSteps?await window.finaceStatement.read(file,{password,columns,onProgress}):await readOnce(file,password,photo);
      if(mine!==readingNow) return;
      if(!data.locked) break;
      password=await askPdfPassword(data.locked==="wrong");
      if(!password) return; // another file was chosen or the window was closed
      showParseStatus("loading",`Opening ${esc(file.name)}…`);
    }
    statementSource=ext.startsWith("xls")?null:{file,password}; // the AI check can't open Excel files
    const found=!!data.transactions?.length;
    if(found) handleParsedData(data,file.name);
    else {
      showParseStatus("err",`❌ ${esc(data.detail||"No payments found in this file.")}`);
      document.getElementById("parsed-preview").classList.add("only-check");
      document.getElementById("parsed-preview").style.display=data.layout?"block":"none";
    }
    if(inSteps) window.finaceStatement.showCheck(data,{rows:found?parsedStatement.txns:[],
      onChange:rows=>{parsedStatement=statementOf(rows,parsedStatement.source);showParsedPreview(parsedStatement);},
      onColumns:chosen=>processFile(file,chosen,password)});
  } catch(err) {
    if(mine===readingNow) showParseStatus("err",`❌ ${esc(err.message==="Failed to fetch"?"Can't reach the server. Is the backend running?":err.message)}`);
  }
}
async function readOnce(file,password,photo) {
  const fd=new FormData(); fd.append("file",file);
  if(password) fd.append("password",password);
  const res=await fetch(`${API}/statement/${photo?"parse-photo":"parse-ocr"}`,{method:"POST",body:fd});
  const locked=res.headers.get("X-Pdf-Password"); // "required" or "wrong"
  if(locked) return {locked};
  if(!res.ok){const e=await res.json().catch(()=>({}));throw new Error(typeof e.detail==="string"?e.detail:`Server error ${res.status}`);}
  return res.json();
}
// Long statements are read in the background; this shows how far it is.
function showReadingProgress(job,name) {
  if(!job.pages) return showParseStatus("loading",`Reading ${esc(name)}…`);
  const pct=Math.round(job.page/job.pages*100);
  showParseStatus("loading",`<div class="sr-progress"><span>Reading page ${Math.min(job.page+1,job.pages)} of ${job.pages}</span><progress max="100" value="${pct}" aria-label="${esc(name)}"></progress></div>`);
}

// Most bank PDFs are locked (often with the date of birth or PAN). The password
// opens the file for this upload only; it is never saved.
let stopPasswordWait=null;
function askPdfPassword(wrong) {
  if(stopPasswordWait) stopPasswordWait();
  return new Promise(resolve=>{
    showParseStatus("err",`<form class="pdf-pass" id="pdf-pass"><label for="pdf-pass-input">${wrong?"That password didn't open it. Try again:":"This PDF is locked. Enter its password:"}</label>
      <div><input class="be-input" type="password" id="pdf-pass-input" autocomplete="off" maxlength="128" required /><button class="upload-btn" type="submit">Open</button></div>
      <small>Your bank's e-mail says what it is, often your date of birth or PAN. Finace uses it once and doesn't keep it.</small></form>`);
    const form=document.getElementById("pdf-pass"),input=document.getElementById("pdf-pass-input");
    stopPasswordWait=()=>{stopPasswordWait=null;resolve("");};
    form.addEventListener("submit",e=>{e.preventDefault();stopPasswordWait=null;resolve(input.value);});
    input.focus();
  });
}

function handleParsedData(data,sourceName) {
  if(!data.transactions||!data.transactions.length){showParseStatus("err","❌ No transaction rows found.");return;}
  const txns=data.transactions.map(normaliseTransaction);
  const credits=txns.filter(t=>t.amount>0),debits=txns.filter(t=>t.amount<0);
  let totalIn=(typeof data.total_income==="number"&&!isNaN(data.total_income))?data.total_income:credits.reduce((s,t)=>s+t.raw_amount,0);
  let totalOut=(typeof data.total_expense==="number"&&!isNaN(data.total_expense))?data.total_expense:debits.reduce((s,t)=>s+t.raw_amount,0);
  if(totalIn===0&&credits.length) totalIn=credits.reduce((s,t)=>s+t.raw_amount,0);
  if(totalOut===0&&debits.length) totalOut=debits.reduce((s,t)=>s+t.raw_amount,0);
  parsedStatement={txns,totalIn,totalOut,credits,debits,source:sourceName||"Statement"};
  showParsedPreview(parsedStatement);
}
function statementOf(txns,source) {
  const credits=txns.filter(t=>t.amount>0),debits=txns.filter(t=>t.amount<0),sum=list=>list.reduce((s,t)=>s+t.raw_amount,0);
  return {txns,credits,debits,totalIn:sum(credits),totalOut:sum(debits),source};
}

// Offline fallback only (the server parser is better). Dates, times and
// account/reference numbers are blanked out first so they can never be
// read as amounts; an amount must look like money (e.g. 1,234.50).
function parseTextFallback(text,sourceName) {
  const DATE_RE=/(\d{1,2}[\/.-]\d{1,2}[\/.-]\d{2,4}|\d{4}-\d{2}-\d{2}|\d{1,2}[\s-][A-Za-z]{3}[\s-]'?\d{2,4})/;
  const MASKS=[/\d{1,2}[\/.-]\d{1,2}[\/.-]\d{2,4}/g,/\d{4}-\d{2}-\d{2}/g,/\d{1,2}[\s-][A-Za-z]{3}[\s-]'?\d{2,4}/g,/\b\d{1,2}:\d{2}(?::\d{2})?\b/g,/[A-Za-z]*\d[\dA-Za-z\/-]{7,}/g];
  // Paise are required, or any number would count, except after a ₹ sign: "₹379" is money.
  const MONEY=/(?<![\w\/.:])(-?₹\s*\d[\d,]*(?:\.\d{1,2})?|(?<!-)(?:\d{1,3}(?:,\d{2})*,\d{3}|\d{1,3}(?:,\d{3})+|\d{1,7})\.\d{2})(?:\s*(Cr|Dr)\b)?(?![\w\/:-])/gi;
  const rows=[];
  for(const line of text.split(/\r?\n/).map(l=>l.trim()).filter(l=>l.length>5)){
    if(/^(date|description|narration|particulars|opening|closing|total|statement|account)/i.test(line)) continue;
    const dateM=line.match(DATE_RE);
    if(!dateM) continue;
    let masked=line; MASKS.forEach(re=>{masked=masked.replace(re,m=>" ".repeat(m.length));});
    const tokens=[...masked.matchAll(MONEY)].map(m=>({value:parseFloat(m[1].replace(/[^\d.]/g,"")),mark:(m[2]||"").toLowerCase(),at:m.index})).filter(t=>t.value>0&&t.value<1e8);
    if(!tokens.length) continue;
    const amount=tokens[0].value, balance=tokens.length>1?tokens[tokens.length-1].value:0;
    let isCredit=tokens[0].mark==="cr"||(!tokens[0].mark&&/\bcr\b|credit|deposit|received|salary|refund|cashback/i.test(line));
    const desc=line.slice(dateM.index+dateM[0].length,tokens[0].at).replace(/\s+/g," ").trim().slice(0,60)||(isCredit?"Credit":"Debit");
    rows.push({date:dateM[1],desc,amount,balance,isCredit});
  }
  // The running balance is more reliable than keywords when it is there.
  for(let i=1;i<rows.length;i++){
    const d=Math.round((rows[i].balance-rows[i-1].balance)*100)/100;
    if(rows[i].balance&&rows[i-1].balance&&Math.abs(Math.abs(d)-rows[i].amount)<0.011) rows[i].isCredit=d>0;
  }
  const txns=rows.map(r=>({date:r.date,desc:r.desc,amount:r.isCredit?r.amount:-r.amount,raw_amount:r.amount,type:r.isCredit?"Credit":"Debit",cat:r.isCredit?"Salary / Income":"Others",page:1}));
  const credits=txns.filter(t=>t.amount>0),debits=txns.filter(t=>t.amount<0);
  handleParsedData({transactions:txns,total_income:credits.reduce((s,t)=>s+t.raw_amount,0),total_expense:debits.reduce((s,t)=>s+t.raw_amount,0)},sourceName);
}

async function parseAndPreview(text,sourceName="Pasted Text") {
  if(text.length<10) return;
  showParseStatus("loading","Parsing…");
  try {
    const fd=new FormData(); fd.append("text",text);
    const res=await fetch(`${API}/statement/parse-text`,{method:"POST",body:fd});
    if(!res.ok) throw new Error();
    statementSource={text};
    handleParsedData(await res.json(),sourceName);
  } catch { parseTextFallback(text,sourceName); }
}

function showParseStatus(type,msg) {
  const el=document.getElementById("parse-status");
  el.style.display="flex";
  el.className="parse-status"+(type==="ok"?" ok":type==="err"?" err":"");
  el.innerHTML=type==="loading"?`<span class="spinning">⟳</span> ${msg}`:msg;
}

function showParsedPreview({txns,totalIn,totalOut,debits}) {
  const largest=debits?.length?debits.reduce((a,b)=>a.raw_amount>b.raw_amount?a:b):null;
  const credits=txns.filter(t=>t.amount>0),dList=txns.filter(t=>t.amount<0);
  document.getElementById("pp-income").textContent=fmt(totalIn);
  document.getElementById("pp-expense").textContent=fmt(totalOut);
  document.getElementById("pp-count").textContent=`${txns.length} transactions`;
  document.getElementById("pp-largest").textContent=largest?`${(largest.desc||"").slice(0,22)} (${fmt(largest.raw_amount)})`:"—";
  document.getElementById("parsed-preview").classList.remove("only-check");
  document.getElementById("parsed-preview").style.display="block";
  document.getElementById("apply-btn").style.display=txns.length?"block":"none";
  showParseStatus("ok",`✓ Found ${txns.length} transactions (${credits.length} credits, ${dList.length} debits)`);
  document.getElementById("apply-btn").textContent = currentUser ? "✓ Save to Dashboard" : "✓ Preview on Dashboard";
  const ai=document.getElementById("pp-ai");
  ai.hidden=!(currentUser?.id&&statementSource);
  const btn=document.getElementById("ai-check-btn");
  if(!btn.dataset.done){btn.disabled=false;btn.textContent="✨ Ask AI to look for missed rows";}
}

// Optional second look: the AI only adds rows it can quote from the statement.
async function aiCheckStatement() {
  if(!parsedStatement||!statementSource) return;
  const btn=document.getElementById("ai-check-btn");
  btn.disabled=true; btn.textContent="Checking with AI…";
  const fd=new FormData();
  if(statementSource.file){fd.append("file",statementSource.file);if(statementSource.password) fd.append("password",statementSource.password);} else fd.append("text",statementSource.text);
  fd.append("rows_json",JSON.stringify(parsedStatement.txns.map(t=>({date:t.date,desc:t.desc,amount:t.amount,raw_amount:t.raw_amount,type:t.type}))));
  try{
    const res=await fetch(`${API}/statement/ai-check`,{method:"POST",body:fd});
    const data=await res.json().catch(()=>({}));
    if(!res.ok) throw new Error(data.detail||`Server error ${res.status}`);
    const added=(data.added||[]).map(normaliseTransaction);
    btn.dataset.done="1";
    if(!added.length){btn.textContent="✓ AI found nothing missing";return;}
    const txns=[...parsedStatement.txns,...added].sort((a,b)=>String(a.date).localeCompare(String(b.date)));
    const credits=txns.filter(t=>t.amount>0),debits=txns.filter(t=>t.amount<0);
    parsedStatement={...parsedStatement,txns,credits,debits,
      totalIn:credits.reduce((s,t)=>s+t.raw_amount,0),totalOut:debits.reduce((s,t)=>s+t.raw_amount,0)};
    showParsedPreview(parsedStatement);
    window.finaceStatement.hide(); // its row numbers no longer fit this longer list
    btn.textContent=`✓ AI added ${added.length} missed row${added.length===1?"":"s"}`;
    showParseStatus("ok",`✓ ${txns.length} transactions, including ${added.length} the AI found`);
  }catch(err){
    btn.disabled=false; btn.textContent="✨ Try the AI check again";
    showParseStatus("err",`❌ ${esc(err.message==="Failed to fetch"?"Can't reach the server.":err.message)} Your ${parsedStatement.txns.length} rows are still here.`);
  }
}

async function applyStatement() {
  if(!parsedStatement) return;
  const uploaded=parsedStatement;
  closeUploadModal();
  if(!currentUser?.id){
    applyStatementToUI(uploaded);
    showToast("✅",`Preview updated with ${uploaded.txns.length} transactions. Sign in to save it.`);
    return;
  }
  try{
    const catTotals={};
    uploaded.debits.forEach(t=>{catTotals[t.cat]=(catTotals[t.cat]||0)+t.raw_amount;});
    const fd=new FormData();
    fd.append("user_id",currentUser.id);fd.append("total_income",Math.round(uploaded.totalIn));
    fd.append("total_expense",Math.round(uploaded.totalOut));fd.append("period_label",uploaded.source||"Uploaded Statement");
    fd.append("transactions_json",JSON.stringify(uploaded.txns));fd.append("cat_totals_json",JSON.stringify(catTotals));
    const res=await fetch(`${API}/statement/save`,{method:"POST",body:fd});
    if(!res.ok){const e=await res.json().catch(()=>({}));throw new Error(e.detail||`Server error ${res.status}`);}
    const saved=await res.json().catch(()=>({}));
    const n=uploaded.txns.length;
    const span=periodLabel(saved.period_end?{start:parseTxnDate(saved.period_start),end:parseTxnDate(saved.period_end)}:txnPeriod(uploaded.txns));
    window.finaceHaptics?.tap();
    if(saved.kept===false) showToast("!",`Not kept: ${span||"this statement"} is older than your 12 saved statements.`);
    else if(saved.is_latest===false) showToast("✅",`Saved — ${n} transactions from ${span||"an earlier period"} added to those months. The dashboard stays on your latest statement.`);
    else showToast("✅",`Saved — ${n} transactions loaded.`);
    // The server picks the latest statement by its dates, so an older upload
    // fills in its own months instead of taking over the dashboard.
    loadStatementFromDB(currentUser.id);
    loadRecentTransactions();
    loadSpendingTrend();
    loadBills(); loadBudgetFromDB(currentUser.id);
    loadForecast();
  }catch(e){
    console.warn("Statement save:",e.message);
    allTxns=null; // show the unsaved upload itself
    applyStatementToUI(uploaded);
    showToast("!",`Shown here, but not saved: ${e.message==="Failed to fetch"?"server unreachable":e.message}`);
  }
}

/* ════════ TX MODAL ════════ */
function openTransactionsModal() {
  if(!parsedStatement&&!allTxns) return;
  txFilter="all"; txSearch=""; txPage=1;
  document.getElementById("tx-search").value="";
  document.querySelectorAll(".tx-filter-btn").forEach(b=>b.classList.toggle("active",b.dataset.filter==="all"));
  document.getElementById("tx-modal").classList.add("open");
  renderTxModal();
}
function closeTxModal() { document.getElementById("tx-modal").classList.remove("open"); }
function setTxFilter(f,btn) { txFilter=f; txPage=1; document.querySelectorAll(".tx-filter-btn").forEach(b=>b.classList.remove("active")); btn.classList.add("active"); renderTxModal(); }
function filterTxSearch() { txSearch=document.getElementById("tx-search").value.toLowerCase(); txPage=1; renderTxModal(); }
function getFilteredTxns() {
  const list=allTxns||(parsedStatement?newestFirst(parsedStatement.txns):[]);
  return list.filter(t=>{const mf=txFilter==="all"||(txFilter==="credit"&&t.amount>0)||(txFilter==="debit"&&t.amount<0);const ms=!txSearch||(t.desc||"").toLowerCase().includes(txSearch)||(t.cat||"").toLowerCase().includes(txSearch)||(t.date||"").toLowerCase().includes(txSearch);return mf&&ms;});
}
function renderTxModal() {
  const all=getFilteredTxns();
  const totalPages=Math.max(1,Math.ceil(all.length/TX_PER_PAGE));
  txPage=Math.min(txPage,totalPages);
  const slice=all.slice((txPage-1)*TX_PER_PAGE,txPage*TX_PER_PAGE);
  document.getElementById("tx-modal-count").textContent=`(${all.length} transactions)`;
  const body=document.getElementById("tx-modal-body");
  if(!slice.length){body.innerHTML=`<div class="empty-state">🔍 No transactions match your filter.</div>`;}
  else{body.innerHTML=`<div class="tx-table-header"><div class="tx-th">Date</div><div class="tx-th">Details</div><div class="tx-th">Type</div><div class="tx-th" style="text-align:right">Amount</div></div>`+slice.map(t=>`<div class="tx-table-row"><div class="tx-td-date">${esc(t.date)}</div><div class="tx-td-desc"><div class="tx-td-desc-main" title="${esc(t.desc||'')}">${esc((t.desc||"").slice(0,40))}</div><div class="tx-td-desc-cat">${esc(t.cat||"Others")}</div></div><div><span class="tx-td-type ${t.amount>=0?'type-credit':'type-debit'}">${t.amount>=0?'Credit':'Debit'}</span></div><div class="tx-td-amount" style="color:${t.amount>=0?'var(--green)':'var(--red)'}">${t.amount>=0?'+':'-'}${fmt(t.raw_amount)}</div></div>`).join('');}
  const visIn=slice.filter(t=>t.amount>0).reduce((s,t)=>s+t.raw_amount,0);
  const visOut=slice.filter(t=>t.amount<0).reduce((s,t)=>s+t.raw_amount,0);
  document.getElementById("tx-summary-chips").innerHTML=`<span style="padding:3px 9px;border-radius:12px;font-size:.68rem;font-weight:700;background:var(--green-dim);color:var(--green);border:1px solid rgba(34,197,94,.25)">+${fmt(visIn)}</span><span style="padding:3px 9px;border-radius:12px;font-size:.68rem;font-weight:700;background:var(--red-dim);color:var(--red);border:1px solid rgba(239,68,68,.25);margin-left:5px">-${fmt(visOut)}</span><span style="font-size:.72rem;color:var(--tx-sec);margin-left:7px;align-self:center">Page ${txPage}/${totalPages}</span>`;
  const pgEl=document.getElementById("tx-pagination");
  if(totalPages<=1){pgEl.innerHTML="";return;}
  let btns=`<button class="pg-btn" data-on-click="changeTxPage(${txPage-1})" ${txPage===1?"disabled":""}>‹</button>`;
  for(let i=Math.max(1,txPage-2);i<=Math.min(totalPages,txPage+2);i++) btns+=`<button class="pg-btn ${i===txPage?'active':''}" data-on-click="changeTxPage(${i})">${i}</button>`;
  btns+=`<button class="pg-btn" data-on-click="changeTxPage(${txPage+1})" ${txPage===totalPages?"disabled":""}>›</button>`;
  pgEl.innerHTML=btns;
}
function changeTxPage(p) { const max=Math.ceil(getFilteredTxns().length/TX_PER_PAGE); if(p<1||p>max) return; txPage=p; renderTxModal(); document.getElementById("tx-modal-body").scrollTop=0; }

/* ════════ INIT ════════ */
document.addEventListener("DOMContentLoaded",()=>{
  loadSession();
  loadMetalRates();
  const ta=document.getElementById("stmt-text");
  if(ta){let timer;ta.addEventListener("input",()=>{clearTimeout(timer);timer=setTimeout(()=>{if(ta.value.trim().length>20) parseAndPreview(ta.value.trim());},900);});}
  takeSharedFile();
  window.addEventListener("finace:saved",()=>{if(currentUser?.id){loadRecentTransactions();loadBills();loadBudgetFromDB(currentUser.id);}});
  document.getElementById("upload-modal")?.addEventListener("click",e=>{if(e.target.id==="upload-modal") closeUploadModal();});
  document.getElementById("tx-modal")?.addEventListener("click",e=>{if(e.target.id==="tx-modal") closeTxModal();});
  document.getElementById("budget-edit-modal")?.addEventListener("click",e=>{if(e.target.id==="budget-edit-modal") closeBudgetEdit();});
  document.getElementById("goals-edit-modal")?.addEventListener("click",e=>{if(e.target.id==="goals-edit-modal") closeGoalsEdit();});
  document.getElementById("spending-edit-modal")?.addEventListener("click",e=>{if(e.target.id==="spending-edit-modal") closeSpendingEdit();});
  document.addEventListener("keydown",e=>{if(e.key==="Escape"){closeTxModal();closeUploadModal();closeBudgetEdit();closeGoalsEdit();closeSpendingEdit();}});
});

// "Open with Finace" on a computer, and "Share" on a phone (sw.js keeps the
// shared file until this page takes it).
function openWithFile(file) { if(!file) return; openUploadModal(); processFile(file); }
async function takeSharedFile() {
  if("launchQueue" in window) window.launchQueue.setConsumer(async params=>{
    if(params.files?.length) openWithFile(await params.files[0].getFile().catch(()=>null));
  });
  if(new URLSearchParams(location.search).get("shared")!=="1"||!("caches" in window)) return;
  history.replaceState(null,"","dashboard.html");
  try{
    const cache=await caches.open("finace-shared"), hit=await cache.match("shared-file");
    if(!hit) return;
    await cache.delete("shared-file");
    openWithFile(new File([await hit.blob()],decodeURIComponent(hit.headers.get("X-File-Name")||"statement.pdf"),{type:hit.headers.get("Content-Type")||""}));
  }catch(e){console.warn("Shared file:",e.message);}
}

// What the page's data-on-* attributes may call.
FinaceActions.expose({
  addGoalField, aiCheckStatement, animateCard, applyStatement, changeTxPage, closeBudgetEdit,
  closeGoalsEdit, closeSpendingEdit, closeTxModal, closeUploadModal, doLogout, filterTxSearch,
  handleDragLeave, handleDragOver, handleDrop, handleFileSelect, openBudgetEdit, openGoalsEdit,
  openSpendingEdit, openTransactionsModal, openUploadModal, pickGoalPicture, removeGoalField, saveBudgetLimits,
  saveGoals, saveSpendingColors, setTxFilter
});

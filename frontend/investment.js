/* The script of investment.html. */
const API = window.FINACE_API_BASE || 'http://127.0.0.1:8000';
const INV_ICONS = {"gold": "<ellipse cx=\"12\" cy=\"7\" rx=\"7\" ry=\"3\"/><path d=\"M5 7v5c0 1.7 3.1 3 7 3s7-1.3 7-3V7M5 12v5c0 1.7 3.1 3 7 3s7-1.3 7-3v-5\"/>", "silver": "<rect x=\"3\" y=\"9\" width=\"18\" height=\"10\" rx=\"2\"/><path d=\"M7 9l2-4h6l2 4M8 14h8\"/>", "bitcoin": "<path d=\"M9 5v14M9 5h4a3 3 0 0 1 0 6H9m0 0h5a3 3 0 0 1 0 6H9M11 3v2M11 19v2\"/>", "mutual-funds": "<path d=\"M12 3a9 9 0 1 0 9 9h-9z\"/><path d=\"M15 3.5A9 9 0 0 1 20.5 9H15z\"/>", "fd": "<path d=\"M3 10l9-6 9 6M5 10v8M9.5 10v8M14.5 10v8M19 10v8M3 20h18\"/>", "insurance": "<path d=\"M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6z\"/><path d=\"M9 12l2 2 4-4\"/>", "sip": "<path d=\"M3 17l6-6 4 4 8-8\"/><path d=\"M15 7h6v6\"/>", "swp": "<path d=\"M4 7h14a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a1 1 0 0 1-1-1z\"/><path d=\"M4 7l11-3v3M16 13.5h.01\"/>"};
const invIcon = id => `<svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${INV_ICONS[id] || ''}</svg>`;
let currentUser = null;
let metalRates = {};

/* ─── SESSION ─── */
function loadSession() {
  try { const s = localStorage.getItem('ft_user'); if (s) currentUser = JSON.parse(s); } catch (_) {}
  const logoutBtn = document.getElementById('sb-logout-btn');
  logoutBtn.style.display = 'none';
  if (currentUser) {
    document.getElementById('sb-av').textContent = currentUser.initials || (currentUser.fullName || currentUser.name || 'U')[0].toUpperCase();
    document.getElementById('sb-uname').textContent = currentUser.fullName || currentUser.name || 'User';
    document.getElementById('sb-uemail').textContent = currentUser.email || '—';
    logoutBtn.style.display = 'flex';
  } else { injectGuestBanner(); }
}

function injectGuestBanner() {
  window.finaceUI?.showGuestBanner('Sign in to save your history and get advice tailored to you.');
}

function doLogout() {
  window.finaceAuth.logout();
}

// Only real rates are shown: live from the API (latest available day), or
// the last real rates this browser saved within 48 hours. The old
// hard-coded "estimates" (₹7,200/g for 24K) were far from actual prices.
const FALLBACK_RATES = { Gold: {}, Silver: {} };
let ratesNote = '';

async function fetchMetalRates() {
  try {
    const res = await fetch(`${API}/metal-rates`, { signal: AbortSignal.timeout(4000) });
    if (!res.ok) throw new Error('bad status');
    const data = await res.json();
    if (data.rates && data.rates.length) {
      data.rates.forEach(r => {
        if (!metalRates[r.metal]) metalRates[r.metal] = {};
        if (r.metal === 'Silver') metalRates['Silver'].perGram = parseFloat(r.price);
        else metalRates[r.metal][r.karat] = parseFloat(r.price);
      });
      const today = new Date().toLocaleDateString('en-CA');
      ratesNote = data.date && data.date !== today ? `Rates as of ${new Date(data.date + 'T00:00:00').toLocaleDateString('en-IN', { day: 'numeric', month: 'short' })}` : '';
      try { localStorage.setItem('inv_metalRates', JSON.stringify(metalRates)); localStorage.setItem('inv_metalRates_ts', Date.now()); } catch (_) {}
      return;
    }
  } catch (e) { console.warn('Live metal rates failed:', e.message); }

  try {
    const cached = localStorage.getItem('inv_metalRates');
    const ts = parseInt(localStorage.getItem('inv_metalRates_ts') || '0');
    if (cached && (Date.now() - ts) < 48 * 60 * 60 * 1000) {
      metalRates = JSON.parse(cached);
      ratesNote = 'Last saved rates — live prices unavailable';
      return;
    }
  } catch (_) {}
  metalRates = {};
}

const INVESTMENTS = [
  { id:'gold',         name:'Gold',          icon:'🪙', bg:'linear-gradient(135deg,#fef3c7,#fde68a)', shortDesc:'Jewellery and coins, gold ETFs or gold mutual funds. People hold it as a cushion when prices rise.', desc:'Gold is one of the oldest and most trusted investment assets in India.', returnRange:'About 8–12% a year over long periods', returnNote:'Some years it falls 10% or more', lockIn:'None', taxInfo:'LTCG 12.5% after 24 months (ETFs: 12 months)' },
  { id:'silver',       name:'Silver',         icon:'⬜', bg:'linear-gradient(135deg,#f1f5f9,#e2e8f0)', shortDesc:'A precious metal with growing industrial demand. Invest via physical silver or Silver ETFs.', desc:'Silver is both a precious metal and an industrial commodity.', returnRange:'About 6–14% a year over long periods', returnNote:'Swings much more than gold', lockIn:'None', taxInfo:'LTCG 12.5% after 24 months (ETFs: 12 months)' },
  { id:'bitcoin',      name:'Bitcoin',        icon:'₿',  bg:'linear-gradient(135deg,#fef3c7,#fcd34d)', shortDesc:"The world's leading cryptocurrency. It can double, and it can lose most of its value.", desc:'Bitcoin is a decentralized digital currency — high risk, high reward.', returnRange:'No usual range', returnNote:'Fell by more than 70% in 2018', lockIn:'None', taxInfo:'30% flat tax on gains + 1% TDS' },
  { id:'mutual-funds', name:'Mutual Funds',   icon:'📊', bg:'linear-gradient(135deg,#eef2ff,#c7d2fe)', shortDesc:'Professionally managed investment pools. Choose from Equity, Debt, Hybrid or Index funds.', desc:'Mutual funds pool money from multiple investors to invest in stocks, bonds, or other securities.', returnRange:'Equity funds: about 8–15% a year over 10+ years', returnNote:'Fell by a third or more in early 2020', lockIn:'None (ELSS 3yr)', taxInfo:'Equity: LTCG 12.5% above ₹1.25L; STCG 20%' },
  { id:'fd',           name:'Fixed Deposit',  icon:'🏦', bg:'linear-gradient(135deg,#dcfce7,#bbf7d0)', shortDesc:"Guaranteed returns with zero market risk. India's most popular safe investment.", desc:'Fixed Deposits are one of the safest investment instruments in India.', returnRange:'About 6–7.5% a year, fixed when you deposit', returnNote:'Check your bank: rates change often', lockIn:'Flexible (tax-saver: 5yr)', taxInfo:'Interest taxed per income slab; TDS applies' },
  { id:'insurance',    name:'Insurance',      icon:'🛡️', bg:'linear-gradient(135deg,#fee2e2,#fecaca)', shortDesc:'Financial protection for your family. Includes Term Life, Endowment, ULIPs, and Health plans.', desc:'Insurance provides financial protection against life uncertainties.', returnRange:'Endowment plans: about 4–6% a year', returnNote:'Term and health cover are protection, not an investment', lockIn:'Policy term (5-30yr)', taxInfo:'80C/80D deductions (old regime only)' },
  { id:'sip',          name:'SIP',            icon:'📈', bg:'linear-gradient(135deg,#f3e8ff,#e9d5ff)', shortDesc:'Invest a fixed amount monthly in mutual funds. Harnesses rupee cost averaging & compounding.', desc:'Systematic Investment Plan (SIP) allows you to invest a fixed amount regularly in mutual funds.', returnRange:'Equity SIPs: about 8–15% a year over 10+ years', returnNote:'Can be negative after 3 to 5 bad years', lockIn:'None (ELSS 3yr)', taxInfo:'Equity: LTCG 12.5% above ₹1.25L; STCG 20%' },
  { id:'swp',          name:'SWP',            icon:'💸', bg:'linear-gradient(135deg,#e0f2fe,#bae6fd)', shortDesc:'Withdraw a fixed amount regularly from your mutual fund. Ideal for creating passive income.', desc:'Systematic Withdrawal Plan (SWP) lets you withdraw a fixed amount regularly.', returnRange:'Depends on the fund: about 6–12% a year', returnNote:'In bad years the withdrawals eat the corpus faster', lockIn:'None', taxInfo:'Gains taxed per fund type and holding period' },
];

function renderCards() {
  document.getElementById('inv-grid').innerHTML = INVESTMENTS.map(inv => `
    <div class="inv-card" data-on-click="openModal('${inv.id}')">
      <div class="inv-card-icon">${invIcon(inv.id)}</div>
      <h3>${inv.name}</h3>
      <div class="inv-card-desc">${inv.shortDesc}</div>
      <div class="inv-card-footer">
        <span>View Details</span>
        <span class="inv-card-arrow">→</span>
      </div>
    </div>`).join('');
}

function openModal(id) {
  const inv = INVESTMENTS.find(i => i.id === id);
  if (!inv) return;
  document.getElementById('modal-icon').innerHTML = invIcon(inv.id);
  document.getElementById('modal-title').textContent = inv.name;
  let bodyHTML = `<div class="modal-desc">${inv.desc}</div>
    <div class="modal-info-grid">
      <div class="modal-info-item"><div class="modal-info-label">Past returns</div><div class="modal-info-val">${inv.returnRange}. ${inv.returnNote}.</div></div>
      <div class="modal-info-item"><div class="modal-info-label">Lock-in Period</div><div class="modal-info-val">${inv.lockIn}</div></div>
      <div class="modal-info-item"><div class="modal-info-label">Taxation</div><div class="modal-info-val" style="font-size:.76rem">${inv.taxInfo}</div></div>
    </div>`;
  if      (id === 'gold')         bodyHTML += buildGoldCalc();
  else if (id === 'silver')       bodyHTML += buildSilverCalc();
  else if (id === 'mutual-funds') bodyHTML += buildMFCalc();
  else if (id === 'fd')           bodyHTML += buildFDCalc();
  else if (id === 'sip')          bodyHTML += buildSIPCalc();
  else if (id === 'swp')          bodyHTML += buildSWPCalc();
  bodyHTML += `<div style="margin-top:18px"><a class="modal-know-more" href="investment-detail.html?type=${id}">📖 Know More →</a></div>`;
  document.getElementById('modal-body').innerHTML = bodyHTML;
  document.getElementById('inv-modal').classList.add('open');
}
function closeModal() { document.getElementById('inv-modal').classList.remove('open'); }

function buildGoldCalc() {
  const g = metalRates['Gold'] || {};
  const isFallback = g['24KT'] && g['24KT'] === FALLBACK_RATES.Gold['24KT'];
  const karatKeys = Object.keys(g);
  const priceStrip = karatKeys.length
    ? `<div class="live-price-strip">
        ${g['24KT'] ? `<div class="live-price-box"><div class="lp-label">24KT/g${isFallback?' (est.)':''}</div><div class="lp-val">&#8377;${g['24KT'].toLocaleString('en-IN')}</div></div>` : ''}
        ${g['22KT'] ? `<div class="live-price-box"><div class="lp-label">22KT/g${isFallback?' (est.)':''}</div><div class="lp-val">&#8377;${g['22KT'].toLocaleString('en-IN')}</div></div>` : ''}
        ${g['18KT'] ? `<div class="live-price-box"><div class="lp-label">18KT/g${isFallback?' (est.)':''}</div><div class="lp-val">&#8377;${g['18KT'].toLocaleString('en-IN')}</div></div>` : ''}
       </div>${ratesNote ? `<p style="font-size:.76rem;color:var(--amber);margin-bottom:8px;margin-top:-4px">&#9432; ${ratesNote}</p>` : ''}`
    : '<p style="font-size:.82rem;color:var(--amber);margin-bottom:12px">&#9888; Live prices unavailable.</p>';
  return `<div class="calc-section">
    <div class="calc-title">&#127885; Today's Gold Prices</div>${priceStrip}
    <div class="calc-title" style="margin-top:14px">&#129518; Calculator</div>
    <div class="calc-row">
      <div class="calc-field"><label>Karat</label>
        <select id="gold-karat" data-on-change="calcGold()">
          ${karatKeys.map(k => `<option value="${k}">${k}</option>`).join('') || '<option value="">N/A</option>'}
        </select>
      </div>
      <div class="calc-field"><label>Weight (g)</label>
        <input type="number" id="gold-grams" placeholder="10" value="1" min="0.1" step="0.1" data-on-input="calcGold()"/>
      </div>
    </div>
    <div class="calc-result" id="gold-result"><div style="text-align:center;opacity:.7;font-size:.82rem">Enter weight to see cost</div></div>
  </div>`;
}
function calcGold() {
  const g = metalRates['Gold'] || {};
  const chosen = document.getElementById('gold-karat')?.value;
  const karat = Object.keys(g).find(k => k === chosen) || '';
  const grams = parseFloat(document.getElementById('gold-grams') && document.getElementById('gold-grams').value) || 0;
  const price = g[karat] || 0;
  if (!price || !grams) { document.getElementById('gold-result').innerHTML = '<div style="text-align:center;opacity:.7;font-size:.82rem">Enter weight to see cost</div>'; return; }
  const total = price * grams;
  const isFallback = price === FALLBACK_RATES.Gold[karat];
  document.getElementById('gold-result').innerHTML =
    '<div class="calc-results-grid">' +
    '<div class="calc-res-item"><div class="calc-res-label">Price/gram</div><div class="calc-res-val">&#8377;' + price.toLocaleString('en-IN') + '</div></div>' +
    '<div class="calc-res-item"><div class="calc-res-label">Total for ' + grams + 'g</div><div class="calc-res-val">&#8377;' + Math.round(total).toLocaleString('en-IN') + '</div></div>' +
    '</div><div class="calc-result-sub">' + karat + ' &middot; ' + grams + 'g &middot; ' + (ratesNote ? 'last available rate' : "today's rate") + '</div>';
}
function buildSilverCalc() {
  const sp = (metalRates['Silver'] || {}).perGram || 0;
  const isFallback = sp && sp === FALLBACK_RATES.Silver.perGram;
  const strip = sp
    ? `<div class="live-price-strip"><div class="live-price-box silver-box"><div class="lp-label">Silver/g${isFallback ? ' (est.)' : ''}</div><div class="lp-val">&#8377;${sp.toLocaleString('en-IN')}</div></div></div>`
    : '<p style="font-size:.82rem;color:var(--amber);margin-bottom:12px">&#9888; Live prices unavailable.</p>';
  return `<div class="calc-section">
    <div class="calc-title">&#11036; Today's Silver Prices</div>${strip}
    <div class="calc-title" style="margin-top:14px">&#129518; Calculator</div>
    <div class="calc-row full"><div class="calc-field"><label>Weight (g)</label><input type="number" id="silver-grams" placeholder="100" value="1" min="0.1" step="0.1" data-on-input="calcSilver()"/></div></div>
    <div class="calc-result" id="silver-result"><div style="text-align:center;opacity:.7;font-size:.82rem">Enter weight to see cost</div></div>
  </div>`;
}
function calcSilver() {
  const p = (metalRates['Silver'] || {}).perGram || 0;
  const g = parseFloat(document.getElementById('silver-grams').value) || 0;
  if (!p || !g) { document.getElementById('silver-result').innerHTML = '<div style="text-align:center;opacity:.7;font-size:.82rem">Enter weight to see cost</div>'; return; }
  const total = p * g;
  const isFallback = p === FALLBACK_RATES.Silver.perGram;
  document.getElementById('silver-result').innerHTML =
    '<div class="calc-results-grid">' +
    '<div class="calc-res-item"><div class="calc-res-label">Price/gram</div><div class="calc-res-val">&#8377;' + p.toLocaleString('en-IN') + '</div></div>' +
    '<div class="calc-res-item"><div class="calc-res-label">Total for ' + g + 'g</div><div class="calc-res-val">&#8377;' + Math.round(total).toLocaleString('en-IN') + '</div></div>' +
    '</div>' +
    '<div class="calc-result-sub">Silver &middot; ' + g + 'g &middot; ' + (isFallback ? 'estimated rate' : "today\'s rate") + '</div>';
}
function buildMFCalc() { return `<div class="calc-section"><div class="calc-title">🧮 MF Returns</div><div class="calc-row"><div class="calc-field"><label>Mode</label><select id="mf-mode" data-on-change="calcMF()"><option value="sip">SIP (Monthly)</option><option value="lumpsum">Lump Sum</option></select></div><div class="calc-field"><label>Amount (₹)</label><input type="number" id="mf-amount" placeholder="5000" data-on-input="calcMF()"/></div></div><div class="calc-row"><div class="calc-field"><label>Return % p.a.</label><input type="number" id="mf-rate" placeholder="12" value="12" data-on-input="calcMF()"/></div><div class="calc-field"><label>Years</label><input type="number" id="mf-tenure" placeholder="10" value="10" data-on-input="calcMF()"/></div></div><div class="calc-result" id="mf-result"><div style="text-align:center;opacity:.7;font-size:.82rem">Fill inputs to see returns</div></div></div>`; }
function calcMF() { const mode = document.getElementById('mf-mode')?.value, amt = parseFloat(document.getElementById('mf-amount')?.value) || 0, rate = parseFloat(document.getElementById('mf-rate')?.value) || 0, yrs = parseInt(document.getElementById('mf-tenure')?.value) || 0; if (!amt || !rate || !yrs) { document.getElementById('mf-result').innerHTML = '<div style="text-align:center;opacity:.7;font-size:.82rem">Fill inputs</div>'; return; } let fv, inv; if (mode === 'sip') { const r = rate / 100 / 12, n = yrs * 12; fv = amt * ((Math.pow(1 + r, n) - 1) / r) * (1 + r); inv = amt * n; } else { fv = amt * Math.pow(1 + rate / 100, yrs); inv = amt; } const gain = fv - inv; document.getElementById('mf-result').innerHTML = `<div class="calc-results-grid"><div class="calc-res-item"><div class="calc-res-label">Invested</div><div class="calc-res-val">₹${Math.round(inv).toLocaleString('en-IN')}</div></div><div class="calc-res-item"><div class="calc-res-label">Returns</div><div class="calc-res-val">₹${Math.round(gain).toLocaleString('en-IN')}</div></div><div class="calc-res-item"><div class="calc-res-label">Total Value</div><div class="calc-res-val">₹${Math.round(fv).toLocaleString('en-IN')}</div></div><div class="calc-res-item"><div class="calc-res-label">Gain</div><div class="calc-res-val">${Math.round(gain / inv * 100)}%</div></div></div><div class="calc-result-sub">${mode === 'sip' ? 'SIP' : 'Lump Sum'} · ${rate}% p.a. · ${yrs}yr</div>`; }
function buildFDCalc() { return `<div class="calc-section"><div class="calc-title">🧮 FD Calculator</div><div class="calc-row"><div class="calc-field"><label>Principal (₹)</label><input type="number" id="fd-principal" placeholder="500000" data-on-input="calcFD()"/></div><div class="calc-field"><label>Rate % p.a.</label><input type="number" id="fd-rate" placeholder="7" value="7" step="0.1" data-on-input="calcFD()"/></div></div><div class="calc-range-wrap"><div class="calc-range-label"><span>Tenure</span><span class="calc-range-val" id="fd-range-val">1 Year</span></div><input type="range" id="fd-tenure" min="1" max="10" value="1" data-on-input="calcFD()"/></div><div class="calc-result" id="fd-result"><div style="text-align:center;opacity:.7;font-size:.82rem">Fill inputs</div></div></div>`; }
function calcFD() { const p = parseFloat(document.getElementById('fd-principal')?.value) || 0, r = parseFloat(document.getElementById('fd-rate')?.value) || 0, y = parseInt(document.getElementById('fd-tenure')?.value) || 1; document.getElementById('fd-range-val').textContent = y + (y === 1 ? ' Year' : ' Years'); if (!p || !r) { document.getElementById('fd-result').innerHTML = '<div style="text-align:center;opacity:.7;font-size:.82rem">Fill inputs</div>'; return; } const fv = p * Math.pow(1 + r / 100, y), int = fv - p; document.getElementById('fd-result').innerHTML = `<div class="calc-results-grid"><div class="calc-res-item"><div class="calc-res-label">Principal</div><div class="calc-res-val">₹${Math.round(p).toLocaleString('en-IN')}</div></div><div class="calc-res-item"><div class="calc-res-label">Interest</div><div class="calc-res-val">₹${Math.round(int).toLocaleString('en-IN')}</div></div><div class="calc-res-item"><div class="calc-res-label">Maturity</div><div class="calc-res-val">₹${Math.round(fv).toLocaleString('en-IN')}</div></div><div class="calc-res-item"><div class="calc-res-label">Return</div><div class="calc-res-val">${Math.round(int / p * 100)}%</div></div></div>`; }
function buildSIPCalc() { return `<div class="calc-section"><div class="calc-title">🧮 SIP Calculator</div><div class="calc-row"><div class="calc-field"><label>Monthly SIP (₹)</label><input type="number" id="sip-amount" placeholder="5000" data-on-input="calcSIP()"/></div><div class="calc-field"><label>Return % p.a.</label><input type="number" id="sip-rate" placeholder="12" value="12" data-on-input="calcSIP()"/></div></div><div class="calc-range-wrap"><div class="calc-range-label"><span>Period</span><span class="calc-range-val" id="sip-range-val">5 Years</span></div><input type="range" id="sip-tenure" min="1" max="30" value="5" data-on-input="calcSIP()"/></div><div class="calc-result" id="sip-result"><div style="text-align:center;opacity:.7;font-size:.82rem">Fill inputs</div></div></div>`; }
function calcSIP() { const p = parseFloat(document.getElementById('sip-amount')?.value) || 0, rate = parseFloat(document.getElementById('sip-rate')?.value) || 0, yrs = parseInt(document.getElementById('sip-tenure')?.value) || 1; document.getElementById('sip-range-val').textContent = yrs + (yrs === 1 ? ' Year' : ' Years'); if (!p || !rate) { document.getElementById('sip-result').innerHTML = '<div style="text-align:center;opacity:.7;font-size:.82rem">Fill inputs</div>'; return; } const r = rate / 100 / 12, n = yrs * 12, fv = p * ((Math.pow(1 + r, n) - 1) / r) * (1 + r), inv = p * n, gain = fv - inv; document.getElementById('sip-result').innerHTML = `<div class="calc-results-grid"><div class="calc-res-item"><div class="calc-res-label">Invested</div><div class="calc-res-val">₹${Math.round(inv).toLocaleString('en-IN')}</div></div><div class="calc-res-item"><div class="calc-res-label">Returns</div><div class="calc-res-val">₹${Math.round(gain).toLocaleString('en-IN')}</div></div><div class="calc-res-item"><div class="calc-res-label">Total</div><div class="calc-res-val">₹${Math.round(fv).toLocaleString('en-IN')}</div></div><div class="calc-res-item"><div class="calc-res-label">Gain</div><div class="calc-res-val">${Math.round(gain / inv * 100)}%</div></div></div>`; }
function buildSWPCalc() { return `<div class="calc-section"><div class="calc-title">🧮 SWP Calculator</div><div class="calc-row"><div class="calc-field"><label>Corpus (₹)</label><input type="number" id="swp-corpus" placeholder="5000000" data-on-input="calcSWP()"/></div><div class="calc-field"><label>Monthly Withdrawal (₹)</label><input type="number" id="swp-withdraw" placeholder="30000" data-on-input="calcSWP()"/></div></div><div class="calc-row"><div class="calc-field"><label>Return % p.a.</label><input type="number" id="swp-rate" placeholder="10" value="10" data-on-input="calcSWP()"/></div><div class="calc-field"><label>Duration (Years)</label><input type="number" id="swp-tenure" placeholder="10" value="10" data-on-input="calcSWP()"/></div></div><div class="calc-result" id="swp-result"><div style="text-align:center;opacity:.7;font-size:.82rem">Fill inputs</div></div></div>`; }
function calcSWP() { const c = parseFloat(document.getElementById('swp-corpus')?.value) || 0, w = parseFloat(document.getElementById('swp-withdraw')?.value) || 0, rate = parseFloat(document.getElementById('swp-rate')?.value) || 0, yrs = parseInt(document.getElementById('swp-tenure')?.value) || 0; if (!c || !w || !rate || !yrs) { document.getElementById('swp-result').innerHTML = '<div style="text-align:center;opacity:.7;font-size:.82rem">Fill inputs</div>'; return; } const r = rate / 100 / 12, n = yrs * 12; let bal = c, tw = 0, months = 0; for (let i = 0; i < n; i++) { bal = bal * (1 + r); const take = Math.min(w, bal); bal -= take; tw += take; if (take > 0) months++; if (bal <= 0) { bal = 0; break; } } const ranOut = months < n; const lasts = `${Math.floor(months / 12)} yr ${months % 12} mo`; document.getElementById('swp-result').innerHTML = `<div class="calc-results-grid"><div class="calc-res-item"><div class="calc-res-label">Total Withdrawn</div><div class="calc-res-val">₹${Math.round(tw).toLocaleString('en-IN')}</div></div><div class="calc-res-item"><div class="calc-res-label">Remaining</div><div class="calc-res-val">₹${Math.round(bal).toLocaleString('en-IN')}</div></div></div><div class="calc-result-sub">${ranOut ? `Corpus runs out after ${lasts}` : `Lasts the full ${yrs} years`}</div>`; }

function showToast(icon, msg) { document.getElementById('toast-icon').textContent = icon; document.getElementById('toast-text').textContent = msg; const t = document.getElementById('toast'); t.classList.add('show'); setTimeout(() => t.classList.remove('show'), 3200); }

document.addEventListener('DOMContentLoaded', async () => {
  loadSession();
  await fetchMetalRates();
  renderCards();
  document.getElementById('inv-modal').addEventListener('click', e => { if (e.target.id === 'inv-modal') closeModal(); });
  document.addEventListener('keydown', e => { if (e.key === 'Escape') closeModal(); });
});

// What the page's data-on-* attributes may call.
FinaceActions.expose({
  calcFD, calcGold, calcMF, calcSIP, calcSWP, calcSilver, closeModal, doLogout, openModal
});

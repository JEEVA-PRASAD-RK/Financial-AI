/* The script of networth.html. */
  const API = window.FINACE_API_BASE || 'http://127.0.0.1:8000';
  const esc = value => window.finaceUI ? window.finaceUI.escapeHtml(value) : String(value ?? '');
  // Calculator results are shown formatted ("₹22.00L"); keep the raw number on
  // the element so saving never re-parses display text (that turned ₹22 lakh into ₹22).
  function setCalc(id, value, text) { const el = document.getElementById(id); if (!el) return; el.textContent = text ?? fmt(value); el.dataset.value = Number.isFinite(Number(value)) ? String(Number(value)) : ''; }
  function readCalc(id) { const el = document.getElementById(id); const v = Number(el?.dataset?.value); return el && el.dataset.value !== '' && Number.isFinite(v) ? v : 0; }
  let userId = null, editId = null, selType = 'asset', selCat = null;
  let computedValue = 0, rawMeta = {}, aiClassifyResult = null, loanWillAddLiab = false;
  let state = { assets: [], liabilities: [], total_assets: 0, total_liabilities: 0, net_worth: 0 };
  let listModalType = 'asset', listPage = 1;
  const LIST_PER_PAGE = 12;

  const LOAN_CATS = new Set(['Home Loan', 'Personal Loan', 'Vehicle Loan', 'Education Loan', 'Loan', 'Credit Card Due', 'EMI / BNPL', 'Mortgage Loan', 'Mortgage Asset']);

  const ASSET_CATS = [
    { id: 'Gold & Jewellery', icon: '🥇', label: 'Gold' }, { id: 'Real Estate', icon: '🏠', label: 'Real Estate' }, { id: 'Vehicle', icon: '🚗', label: 'Vehicle' },
    { id: 'Fixed Deposit', icon: '🏦', label: 'FD / RD' }, { id: 'Market Investments', icon: '📈', label: 'Investments' }, { id: 'Retirement Fund', icon: '🛡️', label: 'Retirement' },
    { id: 'Cash & Savings', icon: '💵', label: 'Cash' }, { id: 'Insurance', icon: '🔒', label: 'Insurance' }, { id: 'Business / Equity', icon: '🏢', label: 'Business' },
    { id: 'Tax Refund', icon: '💰', label: 'Tax Refund' }, { id: 'Mortgage Asset', icon: '🔑', label: 'Mortgage\nAsset' }, { id: 'Other Asset', icon: '📦', label: 'Other…' },
  ];
  const LIAB_CATS = [
    { id: 'Home Loan', icon: '🏠', label: 'Home Loan' }, { id: 'Personal Loan', icon: '👤', label: 'Personal Loan' }, { id: 'Vehicle Loan', icon: '🚗', label: 'Vehicle Loan' },
    { id: 'Education Loan', icon: '🎓', label: 'Education\nLoan' }, { id: 'Credit Card Due', icon: '💳', label: 'Credit Card' }, { id: 'EMI / BNPL', icon: '📦', label: 'EMI / BNPL' },
    { id: 'Mortgage Loan', icon: '🔑', label: 'Mortgage\nLoan' }, { id: 'Other Liability', icon: '⚠️', label: 'Other…' },
  ];
  const CAT_ICONS = {};
  [...ASSET_CATS, ...LIAB_CATS].forEach(c => CAT_ICONS[c.id] = c.icon);
  const catIcon = c => CAT_ICONS[c] || '📦';

  /* ── INIT ── */
  window.addEventListener('DOMContentLoaded', () => {
    const u = JSON.parse(localStorage.getItem('ft_user') || 'null');
    if (u) {
      userId = u.id;
      document.getElementById('sbAv').textContent = u.initials || (u.fullName || u.name || 'U')[0].toUpperCase();
      document.getElementById('sbName').textContent = u.fullName || u.name || '—';
      document.getElementById('sbEmail').textContent = u.email || '—';
      document.getElementById('sbLogoutBtn').style.display = 'flex';
      loadData();
    } else {
      injectGuestBanner();
      renderSampleNetWorth();
      document.getElementById('nwTrend').innerHTML = window.finaceUI && window.finaceUI.emptyState ? window.finaceUI.emptyState('chart', 'Watch your wealth grow', '<a href="auth.html">Sign in</a> and Finace draws your net worth every day.') : '<div class="empty-state"><p>Sign in to track how your net worth changes over time.</p></div>';
      document.getElementById('trendBadge').textContent = 'Sample';
    }

    // index.html #login hash redirect support
    if (window.location.hash === '#add-savings' && userId) { // from the Finace Score
      history.replaceState(null, '', window.location.pathname);
      openAddModal(); selectCat('Cash & Savings');
    }
    if (window.location.hash === '#login') {
      history.replaceState(null, '', window.location.pathname);
    }
  });

  function logout() { window.finaceAuth.logout(); }

  function injectGuestBanner() {
    window.finaceUI?.showGuestBanner("You're viewing sample data. Sign in to track your real net worth.");
  }

  function renderSampleNetWorth() {
    state = {
      assets: [
        { id: 1, name: 'Savings Account', category: 'Cash & Savings', entry_type: 'asset', current_value: 250000, created_at: '2024-01-01', start_date: '' },
        { id: 2, name: 'HDFC Flexicap SIP', category: 'Market Investments', entry_type: 'asset', current_value: 185000, created_at: '2023-06-01', start_date: '2023-06-01' },
        { id: 3, name: 'Gold Jewellery 50g', category: 'Gold & Jewellery', entry_type: 'asset', current_value: 340000, created_at: '2022-01-01', start_date: '' },
        { id: 4, name: 'EPF Balance', category: 'Retirement Fund', entry_type: 'asset', current_value: 520000, created_at: '2020-04-01', start_date: '2020-04-01' },
      ],
      liabilities: [
        { id: 5, name: 'SBI Home Loan', category: 'Home Loan', entry_type: 'liability', current_value: 2200000, created_at: '2022-03-01', start_date: '2022-03-01' },
        { id: 6, name: 'Car Loan', category: 'Vehicle Loan', entry_type: 'liability', current_value: 380000, created_at: '2023-09-01', start_date: '2023-09-01' },
        { id: 7, name: 'HDFC Credit Card', category: 'Credit Card Due', entry_type: 'liability', current_value: 45000, created_at: '2024-03-01', start_date: '' },
      ],
      total_assets: 1295000, total_liabilities: 2625000, net_worth: -1330000,
    };
    render();
  }

  /* ── DATA ── */
  async function loadData() {
    try {
      const r = await fetch(`${API}/networth/all?user_id=${userId}`);
      if (!r.ok) throw new Error();
      state = await r.json(); render();
      loadTrend();
    } catch (e) { showToast('Failed to load data. Is backend running?', 'error'); }
  }

  /* ── NET WORTH TREND ── */
  async function loadTrend() {
    const body = document.getElementById('nwTrend');
    if (!body || !window.finaceCharts) return;
    try {
      const r = await fetch(`${API}/networth/history?user_id=${encodeURIComponent(userId)}&days=365`);
      if (!r.ok) throw new Error();
      const points = (await r.json()).points || [];
      const label = d => new Date(d + 'T00:00:00').toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' });
      const short = d => new Date(d + 'T00:00:00').toLocaleDateString('en-IN', { day: 'numeric', month: 'short' });
      document.getElementById('trendBadge').textContent = points.length > 1 ? `${points.length} days tracked` : 'Starting today';
      if (points.length < 2) {
        body.innerHTML = window.finaceUI && window.finaceUI.emptyState ? window.finaceUI.emptyState('chart', 'Your trend starts today', 'Finace saves your net worth once a day. Come back tomorrow to see the line begin.') : '<div class="empty-state"><p>Finace saves your net worth once a day.</p></div>';
        return;
      }
      window.finaceCharts.line(body, points.map(p => ({
        label: label(p.date), short: short(p.date), t: Date.parse(p.date + 'T00:00:00'), value: p.net_worth, tipText: fmt(p.net_worth),
        tip: `<b>${label(p.date)}</b>Net worth ${fmt(p.net_worth)}<br>Assets ${fmt(p.assets)}<br>Liabilities ${fmt(p.liabilities)}`
      })), { label: 'Net worth over time', height: 220 });
    } catch (_) {
      body.innerHTML = '<div class="empty-state"><p>Net worth history is unavailable right now.</p></div>';
    }
  }

  /* ── FORMAT ── */
  function fmt(n) {
    n = parseFloat(n) || 0;
    const sign = n < 0 ? '−' : '', a = Math.abs(n);
    if (a >= 1e7) return sign + '₹' + (a / 1e7).toFixed(2) + 'Cr';
    if (a >= 1e5) return sign + '₹' + (a / 1e5).toFixed(2) + 'L';
    return sign + '₹' + a.toLocaleString('en-IN', { minimumFractionDigits: 0, maximumFractionDigits: 2 });
  }

  /* ── RENDER ── */
  function render() {
    const { assets, liabilities, total_assets, total_liabilities, net_worth } = state;
    document.getElementById('sumAssets').textContent = fmt(total_assets);
    document.getElementById('sumLiabilities').textContent = fmt(total_liabilities);
    document.getElementById('sumNetWorth').textContent = fmt(net_worth);
    document.getElementById('sumNetWorth').className = 'sum-val ' + (net_worth >= 0 ? 'nw-pos' : 'nw-neg');
    document.getElementById('sumAssetsCount').textContent = `${assets.length} item${assets.length !== 1 ? 's' : ''}`;
    document.getElementById('sumLiabCount').textContent = `${liabilities.length} item${liabilities.length !== 1 ? 's' : ''}`;
    document.getElementById('totalAssetsTag').textContent = fmt(total_assets);
    document.getElementById('totalLiabTag').textContent = fmt(total_liabilities);
    document.getElementById('assetsBadge').textContent = assets.length;
    document.getElementById('liabBadge').textContent = liabilities.length;
    document.getElementById('chartBadge').textContent = `${assets.length + liabilities.length} items`;
    document.getElementById('donutVal').textContent = fmt(net_worth);
    renderList('assetsList', assets.slice(0, 6), 'asset');
    renderList('liabilitiesList', liabilities.slice(0, 6), 'liability');
    renderDonut(); renderCatBreakdown();
  }

  function renderList(cid, items, type) {
    const el = document.getElementById(cid);
    if (!items.length) {
      el.innerHTML = `<div class="empty-state"><div class="empty-icon">${type === 'asset' ? '🏦' : '💸'}</div><p>No ${type === 'asset' ? 'assets' : 'liabilities'} yet.${userId ? ' Click + Add Entry.' : ' Log in to add entries.'}</p></div>`;
      return;
    }
    el.innerHTML = items.map(item => {
      const pendingLoan = item.linked_liab_id && type === 'asset' ? `<div class="loan-tag">Loan tracked</div>` : '';
      return `<div class="entry-item" data-on-click="openDetailModal(${item.id})">
    <div class="entry-icon ${type === 'asset' ? 'cat-asset' : 'cat-liability'}">${catIcon(item.category)}</div>
    <div class="entry-info">
      <div class="entry-name" title="${esc(item.name)}">${esc(item.name)}</div>
      <div class="entry-cat">${esc(item.category)}${item.start_date ? ' · ' + esc(item.start_date) : ''}</div>${pendingLoan}
    </div>
    <div class="entry-value"><div class="entry-val-num ${type === 'asset' ? 'ev-g' : 'ev-r'}">${fmt(item.current_value)}</div></div>
    <div class="entry-actions">
      <button class="act-btn act-edit" title="Edit" data-on-click="stop(event);openEditModal(${item.id})">✏️</button>
      <button class="act-btn act-del" title="Delete" data-on-click="stop(event);deleteEntry(${item.id})">🗑️</button>
    </div>
  </div>`;
    }).join('');
  }

  const DONUT_COLORS = ['#4f46e5', '#7c3aed', '#16a34a', '#d97706', '#0891b2', '#be185d', '#059669', '#9333ea', '#ca8a04', '#dc2626'];
  function renderDonut() {
    const total = state.total_assets + state.total_liabilities;
    const svg = document.getElementById('donutSvg'), legend = document.getElementById('donutLegend');
    if (!total) { svg.innerHTML = `<circle cx="90" cy="90" r="70" fill="none" stroke="#f1f5f9" stroke-width="28"/>`; legend.innerHTML = '<div style="color:var(--sl500);font-size:.82rem">Add entries to see the chart.</div>'; return; }
    const catMap = {};[...state.assets, ...state.liabilities].forEach(item => { catMap[item.category] = (catMap[item.category] || 0) + item.current_value; });
    const entries = Object.entries(catMap).sort((a, b) => b[1] - a[1]);
    const circ = 2 * Math.PI * 70; let offset = 0, svgH = `<circle cx="90" cy="90" r="70" fill="none" stroke="#f1f5f9" stroke-width="28"/>`, legH = '';
    entries.forEach(([cat, val], i) => {
      const pct = val / total, dash = pct * circ, color = DONUT_COLORS[i % DONUT_COLORS.length];
      svgH += `<circle cx="90" cy="90" r="70" fill="none" stroke="${color}" stroke-width="28" stroke-dasharray="${dash} ${circ - dash}" stroke-dashoffset="${circ * 0.25}" transform="rotate(${(offset / circ) * 360} 90 90)"/>`;
      offset += dash;
      legH += `<div class="leg-item"><div class="leg-dot" style="background:${color}"></div><div class="leg-label">${catIcon(cat)} ${esc(cat)}</div><div class="leg-val">${fmt(val)}</div></div>`;
    });
    svg.innerHTML = svgH; legend.innerHTML = legH;
  }

  function renderCatBreakdown() {
    const el = document.getElementById('catBreakdown'), all = [...state.assets, ...state.liabilities];
    if (!all.length) { el.innerHTML = '<div class="empty-state"><div class="empty-icon">📋</div><p>No data yet.</p></div>'; return; }
    const catMap = {};
    all.forEach(item => { if (!catMap[item.category]) catMap[item.category] = { total: 0, type: item.entry_type, count: 0 }; catMap[item.category].total += item.current_value; catMap[item.category].count++; });
    const grand = Object.values(catMap).reduce((s, v) => s + v.total, 0);
    el.innerHTML = Object.entries(catMap).sort((a, b) => b[1].total - a[1].total).map(([cat, data]) => {
      const pct = grand > 0 ? (data.total / grand * 100) : 0, isA = data.type === 'asset', bc = isA ? '#16a34a' : '#dc2626';
      return `<div style="margin-bottom:12px"><div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:4px"><div style="font-size:.8rem;font-weight:600;color:var(--sl900)">${catIcon(cat)} ${esc(cat)}</div><div style="font-size:.8rem;font-weight:700;color:${bc}">${fmt(data.total)}</div></div><div style="height:6px;background:var(--sl200);border-radius:4px;overflow:hidden"><div style="height:100%;width:${pct.toFixed(1)}%;background:${bc};border-radius:4px;transition:width .6s"></div></div><div style="font-size:.69rem;color:var(--sl500);margin-top:3px">${data.count} item${data.count !== 1 ? 's' : ''} · ${pct.toFixed(1)}%</div></div>`;
    }).join('');
  }

  /* ── LIST MODAL ── */
  function setComputed(value) { computedValue = parseFloat(value) || 0; }
  function setComputedIfTyped(value) { if (value) setComputed(value); }
  function goListPage(page) { listPage = page; renderListModal(); }
  function openListModal(type) { listModalType = type; listPage = 1; document.getElementById('listModal').classList.add('open'); document.getElementById('lmTitle').textContent = type === 'asset' ? 'All Assets' : 'All Liabilities'; document.getElementById('lmSearch').value = ''; renderListModal(); }
  function closeListModal() { document.getElementById('listModal').classList.remove('open'); }
  function renderListModal() {
    const search = document.getElementById('lmSearch').value.toLowerCase();
    const items = (listModalType === 'asset' ? state.assets : state.liabilities).filter(item => !search || item.name.toLowerCase().includes(search) || item.category.toLowerCase().includes(search));
    const total = items.length, pages = Math.max(1, Math.ceil(total / LIST_PER_PAGE)); listPage = Math.min(listPage, pages);
    const slice = items.slice((listPage - 1) * LIST_PER_PAGE, listPage * LIST_PER_PAGE), isAsset = listModalType === 'asset';
    const body = document.getElementById('lmBody');
    if (!slice.length) { body.innerHTML = `<div class="empty-state" style="padding:40px 0"><div class="empty-icon">🔍</div><p>No entries found.</p></div>`; }
    else { body.innerHTML = `<div class="lm-table-header"><div class="lm-th">Name</div><div class="lm-th">Category</div><div class="lm-th">Date</div><div class="lm-th" style="text-align:right">Value</div></div>` + slice.map(item => `<div class="lm-row" data-on-click="openDetailModal(${item.id});closeListModal()"><div><div class="lm-row-name" title="${esc(item.name)}">${esc(item.name)}${item.linked_liab_id && isAsset ? '<span class="loan-tag" style="margin-left:6px;font-size:.62rem">loan</span>' : ''}</div><div class="lm-row-cat">${esc(item.category)}</div></div><div class="lm-row-cat">${catIcon(item.category)} ${esc(item.category)}</div><div class="lm-row-date">${esc(item.start_date || item.created_at || '—')}</div><div class="lm-row-val" style="color:${isAsset ? 'var(--g)' : 'var(--r)'}">${fmt(item.current_value)}</div></div>`).join(''); }
    document.getElementById('lmFooterInfo').textContent = `${total} total · Page ${listPage}/${pages}`;
    const el = document.getElementById('lmPagination'); if (pages <= 1) { el.innerHTML = ''; return; }
    let h = `<button class="pg-btn" data-on-click="goListPage(${listPage - 1})" ${listPage === 1 ? 'disabled' : ''}>‹</button>`;
    for (let i = Math.max(1, listPage - 2); i <= Math.min(pages, listPage + 2); i++)h += `<button class="pg-btn ${i === listPage ? 'active' : ''}" data-on-click="goListPage(${i})">${i}</button>`;
    h += `<button class="pg-btn" data-on-click="goListPage(${listPage + 1})" ${listPage === pages ? 'disabled' : ''}>›</button>`; el.innerHTML = h;
  }

  /* ── DETAIL MODAL ── */
  async function openDetailModal(id) {
    const itemLocal = [...state.assets, ...state.liabilities].find(i => i.id === id);
    if (!itemLocal) return;
    // Guest: show simple detail with login prompt
    if (!userId) {
      const isA = itemLocal.entry_type === 'asset';
      document.getElementById('detailModalBox').innerHTML = `
    <div class="dm-header"><div>
      <div class="dm-badge ${isA ? 'asset-badge' : 'liab-badge'}">${isA ? 'ASSET' : 'LIABILITY'} · ${esc(itemLocal.category)}</div>
      <div class="dm-name">${esc(itemLocal.name)}</div>
      <div class="dm-val ${isA ? 'asset-val' : 'liab-val'}">${fmt(itemLocal.current_value)}</div>
      <div class="dm-sub">Sample data · Log in to add real entries</div>
    </div><button class="modal-close" data-on-click="closeDetailModal()">✕</button></div>
    <div class="dm-body"><div class="dm-section"><div class="dm-section-title">Details</div>
      <div class="dm-grid">
        <div class="dm-field"><div class="dm-field-label">Category</div><div class="dm-field-value">${esc(itemLocal.category)}</div></div>
        <div class="dm-field ${isA ? 'success' : 'highlight'}"><div class="dm-field-label">Value</div><div class="dm-field-value">${fmt(itemLocal.current_value)}</div></div>
      </div>
      <div style="margin-top:16px;padding:12px;background:var(--ind-l);border-radius:10px;font-size:.82rem;color:var(--ind);text-align:center">
        🔒 Log in to add, edit and track your real assets & liabilities
      </div>
    </div></div>
    <div class="dm-actions"><a href="auth.html" style="flex:1;padding:10px;border-radius:10px;background:linear-gradient(135deg,var(--ind),var(--vio));color:#fff;font-family:inherit;font-size:.85rem;font-weight:600;cursor:pointer;box-shadow:var(--sh-i);text-align:center;text-decoration:none;display:flex;align-items:center;justify-content:center">Login to Add Real Data →</a></div>`;
      document.getElementById('detailModal').classList.add('open');
      return;
    }
    try {
      const r = await fetch(`${API}/networth/detail/${id}?user_id=${userId}`);
      if (!r.ok) throw new Error();
      const item = await r.json(); renderDetailModal(item);
      document.getElementById('detailModal').classList.add('open');
    } catch (e) { showToast('Failed to load details.', 'error'); }
  }
  function closeDetailModal() { document.getElementById('detailModal').classList.remove('open'); }

  function renderDetailModal(item) {
    const isAsset = item.entry_type === 'asset', m = item.raw_meta || {}, d = item.detail || {};
    const f = (label, val, cls = '') => val && val !== '0' && val !== '₹0' ? `<div class="dm-field ${cls}"><div class="dm-field-label">${label}</div><div class="dm-field-value">${esc(val)}</div></div>` : '';
    let fieldsHtml = '';
    switch (item.category) {
      case 'Gold & Jewellery': fieldsHtml = `<div class="dm-grid">${f('Metal', d.metal_type)}${f('Karat', d.karat)}${f('Weight', d.weight_g + 'g')}${f('Rate/g', fmt(d.rate_per_g))}</div>`; break;
      case 'Real Estate': fieldsHtml = `<div class="dm-grid">${f('Type', d.property_type)}${f('Area', d.area_sqft ? d.area_sqft + ' sq.ft' : '')}${f('Purchased', d.purchase_date)}${f('Purchase Price', fmt(d.purchase_price))}${f('Current Value', fmt(d.current_price), 'success')}</div>`; break;
      case 'Vehicle': fieldsHtml = `<div class="dm-grid">${f('Type', d.vehicle_type)}${f('Model', d.make_model)}${f('Purchased', d.purchase_date)}${f('Original Price', fmt(d.purchase_price))}${f('Depreciation', d.depreciation_rate + '% p.a.')}${f('Current Value', fmt(d.computed_value), 'success')}</div>`; break;
      case 'Fixed Deposit': fieldsHtml = `<div class="dm-grid">${f('Type', d.deposit_type)}${f('Principal', fmt(d.principal), 'success')}${f('Rate', d.interest_rate + '% p.a.')}${f('Compounding', d.compounding)}${f('Start', d.start_date)}${f('Maturity', d.maturity_date)}${f('Maturity Value', fmt(d.maturity_value), 'success')}</div>`; break;
      case 'Market Investments': fieldsHtml = `<div class="dm-grid">${f('Type', d.inv_type)}${f('Mode', d.payment_mode)}${f('Invested', fmt(d.invested_amount))}${f('Current Value', fmt(d.current_value), 'success')}${f('Expected Return', d.expected_return ? d.expected_return + '%' : '')}${f('Start', d.start_date)}</div>`; break;
      case 'Home Loan': case 'Personal Loan': case 'Vehicle Loan': case 'Education Loan': case 'Loan':
        fieldsHtml = `<div class="dm-grid">${f('Principal', fmt(d.principal_original))}${f('Paid', fmt(d.principal_paid), 'success')}${f('Outstanding', fmt(d.principal_outstanding), 'highlight')}${f('Rate', d.interest_rate + (d.rate_period === 'monthly' ? ' %/month' : ' %/year'))}${f('Type', d.interest_type)}${f('EMI', fmt(d.emi_amount), 'highlight')}${f('Start', d.start_date)}${f('End', d.end_date)}</div>`; break;
      case 'Credit Card Due': fieldsHtml = `<div class="dm-grid">${f('Bank', d.bank_name)}${f('Outstanding', fmt(d.outstanding), 'highlight')}${f('Min Due', fmt(d.min_due), 'highlight')}${f('Due Date', d.due_date)}${f('Interest Rate', d.interest_rate + '% p.a.')}</div>`; break;
      case 'EMI / BNPL': fieldsHtml = `<div class="dm-grid">${f('Provider', d.provider)}${f('Item', d.item_name)}${f('Total', fmt(d.total_amount))}${f('EMI/month', fmt(d.emi_amount), 'highlight')}${f('Months', `${d.months_paid}/${d.months_total}`)}${f('Paid', fmt(d.paid_amount), 'success')}${f('Outstanding', fmt(d.total_amount - d.paid_amount), 'highlight')}${f('End', d.end_date)}</div>`; break;
      case 'Mortgage Loan': fieldsHtml = `<div class="dm-grid">${f('Collateral', d.collateral_type)}${f('Collateral Value', fmt(d.collateral_value), 'success')}${f('Loan Amount', fmt(d.loan_amount))}${f('Paid', fmt(d.principal_paid), 'success')}${f('Outstanding', fmt(d.principal_outstanding), 'highlight')}${f('Rate', d.interest_rate + (d.rate_period === 'monthly' ? ' %/month' : ' %/year'))}${f('EMI', fmt(d.emi_amount), 'highlight')}${f('Lender', d.lender_name)}${f('Start', d.start_date)}${f('End', d.end_date)}</div>`; break;
      default: if (m.current_balance) fieldsHtml = `<div class="dm-grid">${f('Balance', fmt(m.current_balance), 'success')}</div>`; else fieldsHtml = `<div class="dm-grid">${f('Value', fmt(item.current_value), 'success')}</div>`;
    }
    let loanSection = '';
    if (isAsset && item.linked_liab_id) {
      const liabItem = state.liabilities.find(l => l.id === item.linked_liab_id);
      if (liabItem) { const lm = liabItem.raw_meta || {}; loanSection = `<div class="dm-section"><div class="dm-section-title" style="color:var(--r)">🔗 Attached Loan Liability</div><div class="dm-grid">${f('Outstanding', fmt(liabItem.current_value), 'highlight')}${f('Loan Type', liabItem.category)}${f('EMI', fmt(lm.emi_amount), 'highlight')}${f('Start', lm.start_date)}</div></div>`; }
    }
    document.getElementById('detailModalBox').innerHTML = `
  <div class="dm-header"><div>
    <div class="dm-badge ${isAsset ? 'asset-badge' : 'liab-badge'}">${isAsset ? 'ASSET' : 'LIABILITY'} · ${esc(item.category)}</div>
    <div class="dm-name">${esc(item.name)}</div>
    <div class="dm-val ${isAsset ? 'asset-val' : 'liab-val'}">${fmt(item.current_value)}</div>
    <div class="dm-sub">Added ${esc(item.created_at)}${item.start_date ? ' · Since ' + esc(item.start_date) : ''}</div>
  </div><button class="modal-close" data-on-click="closeDetailModal()">✕</button></div>
  <div class="dm-body"><div class="dm-section"><div class="dm-section-title">Details</div>${fieldsHtml || '<p style="color:var(--sl500);font-size:.82rem">No additional details stored.</p>'}</div>${loanSection}</div>
  <div class="dm-actions">
    <button class="dm-edit-btn" data-on-click="closeDetailModal();openEditModal(${item.id})">✏️ Edit Entry</button>
    <button class="dm-del-btn" data-on-click="closeDetailModal();deleteEntry(${item.id})">🗑️ Delete</button>
  </div>`;
  }

  /* ── ADD/EDIT MODAL ── */
  function openAddModal() {
    if (!userId) { showToast('Log in to add assets & liabilities', 'error'); return; }
    editId = null; selType = 'asset'; selCat = null; computedValue = 0; rawMeta = {}; aiClassifyResult = null; loanWillAddLiab = false;
    document.getElementById('mhTitle').textContent = 'Add Entry'; document.getElementById('mhIcon').textContent = '➕';
    document.getElementById('btnSubmitTxt').textContent = 'Add Entry'; document.getElementById('btnSubmit').style.display = 'none';
    setEntryType('asset'); document.getElementById('entryModal').classList.add('open');
  }
  function openEditModal(id) {
    if (!userId) return;
    const item = [...state.assets, ...state.liabilities].find(i => i.id === id); if (!item) return;
    editId = id; selCat = item.category; computedValue = item.current_value; rawMeta = item.raw_meta || {}; loanWillAddLiab = !!item.linked_liab_id;
    document.getElementById('mhTitle').textContent = 'Edit Entry'; document.getElementById('mhIcon').textContent = '✏️';
    document.getElementById('btnSubmitTxt').textContent = 'Save Changes'; document.getElementById('btnSubmit').style.display = 'flex';
    setEntryType(item.entry_type, false); selectCat(item.category, false); renderDynFields(item);
    document.getElementById('entryModal').classList.add('open');
  }
  function closeModal() { document.getElementById('entryModal').classList.remove('open'); editId = null; }
  function setEntryType(type, resetCat = true) {
    selType = type;
    document.getElementById('btnAsset').className = 'type-btn' + (type === 'asset' ? ' sel-asset' : '');
    document.getElementById('btnLiab').className = 'type-btn' + (type === 'liability' ? ' sel-liability' : '');
    if (resetCat) { selCat = null; document.getElementById('dynSection').style.display = 'none'; document.getElementById('btnSubmit').style.display = 'none'; }
    renderCatGrid();
  }
  function renderCatGrid() {
    const cats = selType === 'asset' ? ASSET_CATS : LIAB_CATS;
    document.getElementById('catGrid').innerHTML = cats.map(c => `<button type="button" class="cat-tile${selCat === c.id ? ' selected sel-' + selType : ''}" data-on-click="selectCat('${c.id}')"><span class="cat-tile-icon">${c.icon}</span><span style="line-height:1.2;text-align:center">${c.label.replaceAll('\n', '<br>')}</span></button>`).join('');
  }
  function selectCat(catId, renderFields = true) {
    selCat = catId; renderCatGrid();
    document.getElementById('dynSection').style.display = 'block'; document.getElementById('btnSubmit').style.display = 'flex';
    if (renderFields) renderDynFields(null);
  }

  /* ═══════════════════════════════════════════════════════
     DYNAMIC FIELD RENDERERS — FULL SET FROM ORIGINAL
  ═══════════════════════════════════════════════════════ */
  function renderDynFields(existingItem) {
    const m = existingItem ? existingItem.raw_meta : {};
    const el = document.getElementById('dynFields');
    switch (selCat) {
      case 'Gold & Jewellery': el.innerHTML = goldFields(m); break;
      case 'Real Estate': el.innerHTML = realEstateFields(m); break;
      case 'Vehicle': el.innerHTML = vehicleFields(m); break;
      case 'Fixed Deposit': el.innerHTML = fdFields(m); break;
      case 'Market Investments': el.innerHTML = investmentFields(m); break;
      case 'Retirement Fund': el.innerHTML = retirementFields(m); break;
      case 'Cash & Savings': el.innerHTML = cashFields(m); break;
      case 'Insurance': el.innerHTML = insuranceFields(m); break;
      case 'Business / Equity': el.innerHTML = businessFields(m); break;
      case 'Tax Refund': el.innerHTML = taxRefundFields(m); break;
      case 'Mortgage Asset': el.innerHTML = mortgageAssetFields(m); break;
      case 'Home Loan': case 'Personal Loan': case 'Vehicle Loan':
      case 'Education Loan': case 'Loan': el.innerHTML = loanFields(m, selCat); break;
      case 'Credit Card Due': el.innerHTML = creditCardFields(m); break;
      case 'EMI / BNPL': el.innerHTML = emiFields(m); break;
      case 'Mortgage Loan': el.innerHTML = mortgageLoanFields(m); break;
      case 'Other Asset': el.innerHTML = otherFields(m, 'asset'); break;
      case 'Other Liability': el.innerHTML = otherFields(m, 'liability'); break;
      default: el.innerHTML = '';
    }
    if (existingItem) populateComputed(existingItem);
    attachLiveEvents();
  }

  function goldFields(m) {
    return `
<div class="form-group"><label class="form-label">Entry Name <span class="req">*</span></label>
  <input class="form-input" id="fName" placeholder="e.g. Grandmother's Necklace" value="${m.name || ''}"/></div>
<div class="form-group"><label class="form-label">Metal Type <span class="req">*</span></label>
  <div class="radio-group" id="metalTypeGroup">
    ${['Gold', 'Silver', 'Platinum', 'Diamond Jewellery'].map(o => `<label class="radio-opt${(m.metal_type || 'Gold') === o ? ' checked' : ''}" data-on-click="radioSelect(this,'metalTypeGroup');updateGoldCalc()"><input type="radio" name="mt" value="${o}"/>${o}</label>`).join('')}
  </div></div>
<div class="form-group" id="karatGroupWrap">
  <label class="form-label">Karat</label>
  <div class="radio-group" id="karatGroup">
    ${['24K', '22K', '18K', '14K'].map(k => `<label class="radio-opt${(m.karat || '22K') === k ? ' checked' : ''}" data-on-click="radioSelect(this,'karatGroup');updateGoldCalc()"><input type="radio" name="k" value="${k}"/>${k}</label>`).join('')}
  </div></div>
<div class="form-row">
  <div class="form-group"><label class="form-label">Weight (grams) <span class="req">*</span></label>
    <input class="form-input" id="fGoldWeight" type="number" min="0" step="0.01" placeholder="e.g. 50" value="${m.weight_g || ''}" data-on-input="updateGoldCalc()"/></div>
  <div class="form-group"><label class="form-label">Rate per gram (₹) <span class="req">*</span></label>
    <div class="prefix-wrap"><span class="inp-prefix">₹</span>
      <input class="form-input" id="fGoldRate" type="number" min="0" placeholder="e.g. 6800" value="${m.rate_per_g || ''}" data-on-input="updateGoldCalc()"/>
    </div><span class="form-hint">Today's market rate</span></div>
</div>
<div class="computed-box" id="goldComputed" style="${m.weight_g && m.rate_per_g ? '' : 'display:none'}">
  <div class="comp-row"><span class="comp-label">Calculated Value</span><span class="comp-value green" id="goldCalcVal">${m.weight_g && m.rate_per_g ? fmt(m.weight_g * m.rate_per_g) : '₹0'}</span></div>
</div>
${loanOnAssetSection(m)}`;
  }

  function realEstateFields(m) {
    return `
<div class="form-group"><label class="form-label">Entry Name <span class="req">*</span></label>
  <input class="form-input" id="fName" placeholder="e.g. Apartment at T. Nagar" value="${m.name || ''}"/></div>
<div class="form-group"><label class="form-label">Property Type</label>
  <div class="radio-group" id="propTypeGroup">
    ${['Apartment/Flat', 'House/Villa', 'Plot/Land', 'Commercial', 'Agricultural'].map(o => `<label class="radio-opt${(m.property_type || 'Apartment/Flat') === o ? ' checked' : ''}" data-on-click="radioSelect(this,'propTypeGroup')"><input type="radio" name="pt" value="${o}"/>${o}</label>`).join('')}
  </div></div>
<div class="form-row">
  <div class="form-group"><label class="form-label">Area (sq. ft)</label>
    <input class="form-input" id="fAreaSqft" type="number" min="0" placeholder="1200" value="${m.area_sqft || ''}"/></div>
  <div class="form-group"><label class="form-label">Purchase Date</label>
    <input class="form-input" id="fRePurchaseDate" type="date" value="${m.purchase_date || ''}"/></div>
</div>
<div class="form-row">
  <div class="form-group"><label class="form-label">Purchase Price (₹)</label>
    <div class="prefix-wrap"><span class="inp-prefix">₹</span>
      <input class="form-input" id="fRePurchasePrice" type="number" min="0" placeholder="0" value="${m.purchase_price || ''}"/></div></div>
  <div class="form-group"><label class="form-label">Current Market Value (₹) <span class="req">*</span></label>
    <div class="prefix-wrap"><span class="inp-prefix">₹</span>
      <input class="form-input" id="fReCurrentPrice" type="number" min="0" placeholder="0" value="${m.current_price || ''}" data-on-input="setComputed(this.value)"/>
    </div><span class="form-hint">Use market / guideline value</span></div>
</div>
${loanOnAssetSection(m)}`;
  }

  function vehicleFields(m) {
    return `
<div class="form-group"><label class="form-label">Entry Name <span class="req">*</span></label>
  <input class="form-input" id="fName" placeholder="e.g. Honda City 2021" value="${m.name || ''}"/></div>
<div class="form-group"><label class="form-label">Vehicle Type <span class="req">*</span></label>
  <div class="radio-group" id="vehTypeGroup">
    ${['Car', 'Bike', 'Scooter', 'Truck', 'Van', 'Other'].map(o => `<label class="radio-opt${(m.vehicle_type || 'Car') === o ? ' checked' : ''}" data-on-click="radioSelect(this,'vehTypeGroup');updateVehicleCalc()"><input type="radio" name="vt" value="${o}"/>${o}</label>`).join('')}
  </div></div>
<div class="form-group"><label class="form-label">Make & Model</label>
  <input class="form-input" id="fVehModel" placeholder="e.g. Maruti Swift Dzire" value="${m.make_model || ''}"/></div>
<div class="form-row">
  <div class="form-group"><label class="form-label">Purchase Price (₹) <span class="req">*</span></label>
    <div class="prefix-wrap"><span class="inp-prefix">₹</span>
      <input class="form-input" id="fVehPurchasePrice" type="number" min="0" placeholder="0" value="${m.purchase_price || ''}" data-on-input="updateVehicleCalc()"/></div></div>
  <div class="form-group"><label class="form-label">Purchase Date <span class="req">*</span></label>
    <input class="form-input" id="fVehPurchaseDate" type="date" value="${m.purchase_date || ''}" data-on-change="updateVehicleCalc()"/></div>
</div>
<div class="computed-box" id="vehComputed" style="${m.computed_value ? '' : 'display:none'}">
  <div class="comp-row"><span class="comp-label">Current Depreciated Value</span><span class="comp-value green" id="vehCalcVal">${m.computed_value ? fmt(m.computed_value) : '—'}</span></div>
  <div class="comp-row"><span class="comp-label" id="vehDepNote" style="font-size:.7rem">Depreciation applied</span></div>
</div>
<div class="form-group"><label class="form-label">Override Value (optional)</label>
  <div class="prefix-wrap"><span class="inp-prefix">₹</span>
    <input class="form-input" id="fVehOverride" type="number" min="0" placeholder="From IDV or dealer quote" value="${m.override_value || ''}" data-on-input="setComputedIfTyped(this.value)"/>
  </div><span class="form-hint">Overrides auto-calculation</span></div>
${loanOnAssetSection(m)}`;
  }

  function fdFields(m) {
    return `
<div class="form-group"><label class="form-label">Entry Name <span class="req">*</span></label>
  <input class="form-input" id="fName" placeholder="e.g. SBI FD 2024" value="${m.name || ''}"/></div>
<div class="form-group"><label class="form-label">Deposit Type</label>
  <div class="radio-group" id="depTypeGroup">
    ${['FD (Fixed Deposit)', 'RD (Recurring Deposit)', 'Term Deposit'].map(o => `<label class="radio-opt${(m.deposit_type_label || 'FD (Fixed Deposit)') === o ? ' checked' : ''}" data-on-click="radioSelect(this,'depTypeGroup')"><input type="radio" name="dt" value="${o}"/>${o}</label>`).join('')}
  </div></div>
<div class="form-row">
  <div class="form-group"><label class="form-label">Principal (₹) <span class="req">*</span></label>
    <div class="prefix-wrap"><span class="inp-prefix">₹</span>
      <input class="form-input" id="fFdPrincipal" type="number" min="0" placeholder="0" value="${m.principal || ''}" data-on-input="updateFdCalc()"/></div></div>
  <div class="form-group"><label class="form-label">Interest Rate (% p.a.) <span class="req">*</span></label>
    <input class="form-input" id="fFdRate" type="number" min="0" step="0.01" placeholder="7.5" value="${m.interest_rate || ''}" data-on-input="updateFdCalc()"/></div>
</div>
<div class="form-group"><label class="form-label">Compounding</label>
  <div class="radio-group" id="compGroup">
    ${['Simple', 'Monthly', 'Quarterly', 'Annually'].map(o => `<label class="radio-opt${(m.compounding_label || 'Quarterly') === o ? ' checked' : ''}" data-on-click="radioSelect(this,'compGroup');updateFdCalc()"><input type="radio" name="cg" value="${o}"/>${o}</label>`).join('')}
  </div></div>
<div class="form-row">
  <div class="form-group"><label class="form-label">Start Date <span class="req">*</span></label>
    <input class="form-input" id="fFdStart" type="date" value="${m.start_date || ''}" data-on-change="updateFdCalc()"/></div>
  <div class="form-group"><label class="form-label">Maturity Date <span class="req">*</span></label>
    <input class="form-input" id="fFdMaturity" type="date" value="${m.maturity_date || ''}" data-on-change="updateFdCalc()"/></div>
</div>
<div class="computed-box" id="fdComputed" style="display:none">
  <div class="comp-row"><span class="comp-label">Current Accrued</span><span class="comp-value green" id="fdCurrentVal">—</span></div>
  <div class="comp-row"><span class="comp-label">Maturity Value</span><span class="comp-value" id="fdMaturityVal">—</span></div>
  <div class="comp-row"><span class="comp-label">Total Interest</span><span class="comp-value" id="fdInterest">—</span></div>
</div>`;
  }

  function investmentFields(m) {
    return `
<div class="form-group"><label class="form-label">Entry Name <span class="req">*</span></label>
  <input class="form-input" id="fName" placeholder="e.g. HDFC Flexicap Fund" value="${m.name || ''}"/></div>
<div class="form-group"><label class="form-label">Investment Type <span class="req">*</span></label>
  <div class="radio-group" id="invTypeGroup">
    ${['Mutual Fund', 'Direct Stocks', 'ETF', 'ELSS', 'NPS', 'PPF', 'Bonds', 'Other'].map(o => `<label class="radio-opt${(m.inv_type || 'Mutual Fund') === o ? ' checked' : ''}" data-on-click="radioSelect(this,'invTypeGroup')"><input type="radio" name="it" value="${o}"/>${o}</label>`).join('')}
  </div></div>
<div class="form-group"><label class="form-label">Payment Mode</label>
  <div class="radio-group" id="payModeGroup">
    ${['SIP (Monthly)', 'Lump Sum', 'SWP', 'Both'].map(o => `<label class="radio-opt${(m.payment_mode || 'SIP (Monthly)') === o ? ' checked' : ''}" data-on-click="radioSelect(this,'payModeGroup')"><input type="radio" name="pm" value="${o}"/>${o}</label>`).join('')}
  </div></div>
<div class="form-row">
  <div class="form-group"><label class="form-label">Total Invested (₹) <span class="req">*</span></label>
    <div class="prefix-wrap"><span class="inp-prefix">₹</span>
      <input class="form-input" id="fInvInvested" type="number" min="0" placeholder="0" value="${m.invested_amount || ''}" data-on-input="updateInvCalc()"/></div></div>
  <div class="form-group"><label class="form-label">Current Value (₹) <span class="req">*</span></label>
    <div class="prefix-wrap"><span class="inp-prefix">₹</span>
      <input class="form-input" id="fInvCurrent" type="number" min="0" placeholder="0" value="${m.current_value || ''}" data-on-input="updateInvCalc()"/>
    </div><span class="form-hint">From your app/demat</span></div>
</div>
<div class="form-row">
  <div class="form-group"><label class="form-label">Expected Return (%)</label>
    <input class="form-input" id="fInvReturn" type="number" min="0" step="0.1" placeholder="12" value="${m.expected_return || ''}"/></div>
  <div class="form-group"><label class="form-label">Start Date</label>
    <input class="form-input" id="fInvStart" type="date" value="${m.start_date || ''}"/></div>
</div>
<div class="computed-box" id="invComputed" style="display:none">
  <div class="comp-row"><span class="comp-label">Gain / Loss</span><span class="comp-value" id="invGainLoss">—</span></div>
  <div class="comp-row"><span class="comp-label">Returns %</span><span class="comp-value" id="invReturnPct">—</span></div>
</div>`;
  }

  function retirementFields(m) {
    return `
<div class="form-group"><label class="form-label">Entry Name <span class="req">*</span></label>
  <input class="form-input" id="fName" placeholder="e.g. EPF Account" value="${m.name || ''}"/></div>
<div class="form-group"><label class="form-label">Fund Type</label>
  <div class="radio-group" id="retTypeGroup">
    ${['EPF', 'PPF', 'NPS', 'Gratuity', 'Pension', 'Other'].map(o => `<label class="radio-opt${(m.fund_type || 'EPF') === o ? ' checked' : ''}" data-on-click="radioSelect(this,'retTypeGroup')"><input type="radio" name="rt" value="${o}"/>${o}</label>`).join('')}
  </div></div>
<div class="form-row">
  <div class="form-group"><label class="form-label">Current Balance (₹) <span class="req">*</span></label>
    <div class="prefix-wrap"><span class="inp-prefix">₹</span>
      <input class="form-input" id="fRetBalance" type="number" min="0" placeholder="0" value="${m.current_balance || ''}" data-on-input="setComputed(this.value)"/></div></div>
  <div class="form-group"><label class="form-label">Monthly Contribution (₹)</label>
    <div class="prefix-wrap"><span class="inp-prefix">₹</span>
      <input class="form-input" id="fRetContrib" type="number" min="0" placeholder="0" value="${m.monthly_contribution || ''}"/></div></div>
</div>
<div class="form-row">
  <div class="form-group"><label class="form-label">Start Date</label>
    <input class="form-input" id="fRetStart" type="date" value="${m.start_date || ''}"/></div>
  <div class="form-group"><label class="form-label">Maturity / Retirement Date</label>
    <input class="form-input" id="fRetEnd" type="date" value="${m.end_date || ''}"/></div>
</div>`;
  }

  function cashFields(m) {
    return `
<div class="form-group"><label class="form-label">Entry Name <span class="req">*</span></label>
  <input class="form-input" id="fName" placeholder="e.g. SBI Savings" value="${m.name || ''}"/></div>
<div class="form-group"><label class="form-label">Account Type</label>
  <div class="radio-group" id="cashTypeGroup">
    ${['Savings Account', 'Current Account', 'Cash in Hand', 'Wallet (PhonePe/Paytm)', 'Other'].map(o => `<label class="radio-opt${(m.account_type || 'Savings Account') === o ? ' checked' : ''}" data-on-click="radioSelect(this,'cashTypeGroup')"><input type="radio" name="ct" value="${o}"/>${o}</label>`).join('')}
  </div></div>
<div class="form-group"><label class="form-label">Current Balance (₹) <span class="req">*</span></label>
  <div class="prefix-wrap"><span class="inp-prefix">₹</span>
    <input class="form-input" id="fCashBalance" type="number" min="0" placeholder="0" value="${m.current_balance || ''}" data-on-input="setComputed(this.value)"/></div></div>`;
  }

  function insuranceFields(m) {
    return `
<div class="form-group"><label class="form-label">Entry Name <span class="req">*</span></label>
  <input class="form-input" id="fName" placeholder="e.g. LIC Endowment Plan" value="${m.name || ''}"/></div>
<div class="form-group"><label class="form-label">Insurance Type</label>
  <div class="radio-group" id="insTypeGroup">
    ${['Endowment', 'ULIP', 'Whole Life', 'Money Back', 'Other'].map(o => `<label class="radio-opt${(m.insurance_type || 'Endowment') === o ? ' checked' : ''}" data-on-click="radioSelect(this,'insTypeGroup')"><input type="radio" name="ins" value="${o}"/>${o}</label>`).join('')}
  </div></div>
<div class="form-row">
  <div class="form-group"><label class="form-label">Surrender / Maturity Value (₹) <span class="req">*</span></label>
    <div class="prefix-wrap"><span class="inp-prefix">₹</span>
      <input class="form-input" id="fInsSurrValue" type="number" min="0" placeholder="0" value="${m.surrender_value || ''}" data-on-input="setComputed(this.value)"/></div>
    <span class="form-hint">Current surrender value from policy statement</span></div>
  <div class="form-group"><label class="form-label">Annual Premium (₹)</label>
    <div class="prefix-wrap"><span class="inp-prefix">₹</span>
      <input class="form-input" id="fInsPremium" type="number" min="0" placeholder="0" value="${m.annual_premium || ''}"/></div></div>
</div>
<div class="form-row">
  <div class="form-group"><label class="form-label">Policy Start</label>
    <input class="form-input" id="fInsStart" type="date" value="${m.start_date || ''}"/></div>
  <div class="form-group"><label class="form-label">Policy Maturity</label>
    <input class="form-input" id="fInsEnd" type="date" value="${m.end_date || ''}"/></div>
</div>`;
  }

  function businessFields(m) {
    return `
<div class="form-group"><label class="form-label">Entry Name <span class="req">*</span></label>
  <input class="form-input" id="fName" placeholder="e.g. My Startup" value="${m.name || ''}"/></div>
<div class="form-row">
  <div class="form-group"><label class="form-label">Ownership %</label>
    <input class="form-input" id="fBizOwnership" type="number" min="0" max="100" placeholder="e.g. 40" value="${m.ownership_pct || ''}" data-on-input="updateBizCalc()"/></div>
  <div class="form-group"><label class="form-label">Business Valuation (₹) <span class="req">*</span></label>
    <div class="prefix-wrap"><span class="inp-prefix">₹</span>
      <input class="form-input" id="fBizValue" type="number" min="0" placeholder="0" value="${m.business_value || ''}" data-on-input="updateBizCalc()"/></div></div>
</div>
<div class="form-group"><label class="form-label">Your Share Value (₹)</label>
  <div class="prefix-wrap"><span class="inp-prefix">₹</span>
    <input class="form-input" id="fBizShareValue" type="number" min="0" placeholder="Auto-calculated" value="${m.share_value || ''}" data-on-input="setComputed(this.value)"/></div>
  <span class="form-hint">= Valuation × Ownership%. Override if needed.</span></div>`;
  }

  function taxRefundFields(m) {
    return `
<div class="form-group"><label class="form-label">Entry Name <span class="req">*</span></label>
  <input class="form-input" id="fName" placeholder="e.g. ITR Refund FY2024" value="${m.name || ''}"/></div>
<div class="form-row">
  <div class="form-group"><label class="form-label">Refund Amount (₹) <span class="req">*</span></label>
    <div class="prefix-wrap"><span class="inp-prefix">₹</span>
      <input class="form-input" id="fTaxRefundAmt" type="number" min="0" placeholder="0" value="${m.refund_amount || ''}" data-on-input="setComputed(this.value)"/></div></div>
  <div class="form-group"><label class="form-label">Expected Receipt Date</label>
    <input class="form-input" id="fTaxExpDate" type="date" value="${m.expected_date || ''}"/></div>
</div>`;
  }

  function mortgageAssetFields(m) {
    return `
<div class="form-group"><label class="form-label">Asset Name (used as collateral) <span class="req">*</span></label>
  <input class="form-input" id="fName" placeholder="e.g. Ancestral Land used as collateral" value="${m.name || ''}"/></div>
<div class="form-group"><label class="form-label">Collateral Type</label>
  <div class="radio-group" id="collTypeGroup">
    ${['Real Estate', 'Gold', 'Vehicle', 'Business Asset', 'Other'].map(o => `<label class="radio-opt${(m.collateral_type || 'Real Estate') === o ? ' checked' : ''}" data-on-click="radioSelect(this,'collTypeGroup')"><input type="radio" name="col" value="${o}"/>${o}</label>`).join('')}
  </div></div>
<div class="form-group"><label class="form-label">Collateral / Asset Value (₹) <span class="req">*</span></label>
  <div class="prefix-wrap"><span class="inp-prefix">₹</span>
    <input class="form-input" id="fCollValue" type="number" min="0" placeholder="0" value="${m.collateral_value || ''}" data-on-input="setComputed(this.value)"/></div>
  <span class="form-hint">Current market value of the collateral asset</span></div>
<div class="separator"></div>
<div class="section-label">Mortgage Loan Details</div>
<div class="form-row">
  <div class="form-group"><label class="form-label">Loan Amount (₹)</label>
    <div class="prefix-wrap"><span class="inp-prefix">₹</span>
      <input class="form-input" id="fMortLoanAmt" type="number" min="0" placeholder="0" value="${m.loan_amount || ''}" data-on-input="updateMortgageCalc()"/></div></div>
  <div class="form-group"><label class="form-label">Principal Already Paid (₹)</label>
    <div class="prefix-wrap"><span class="inp-prefix">₹</span>
      <input class="form-input" id="fMortPaid" type="number" min="0" placeholder="0" value="${m.principal_paid || 0}" data-on-input="updateMortgageCalc()"/></div></div>
</div>
<div class="form-row">
  <div class="form-group"><label class="form-label">Interest Rate</label>
    <input class="form-input" id="fMortRate" type="number" min="0" step="0.01" placeholder="e.g. 9.5" value="${m.interest_rate || ''}" data-on-input="updateMortgageCalc()"/></div>
  <div class="form-group"><label class="form-label">Rate Period</label>
    <div class="radio-group" id="mortRatePeriodGroup">
      <label class="radio-opt${(m.rate_period || 'annual') === 'annual' ? ' checked' : ''}" data-on-click="radioSelect(this,'mortRatePeriodGroup');updateMortgageCalc()"><input type="radio" name="mrp" value="annual"/>Per Annum</label>
      <label class="radio-opt${(m.rate_period || 'annual') === 'monthly' ? ' checked' : ''}" data-on-click="radioSelect(this,'mortRatePeriodGroup');updateMortgageCalc()"><input type="radio" name="mrp" value="monthly"/>Per Month</label>
    </div></div>
</div>
<div class="form-group"><label class="form-label">Interest Type</label>
  <div class="radio-group" id="mortIntTypeGroup">
    <label class="radio-opt${(m.interest_type || 'reducing') === 'reducing' ? ' checked' : ''}" data-on-click="radioSelect(this,'mortIntTypeGroup');updateMortgageCalc()"><input type="radio" name="mit" value="reducing"/>Reducing Balance</label>
    <label class="radio-opt${(m.interest_type || 'reducing') === 'flat' ? ' checked' : ''}" data-on-click="radioSelect(this,'mortIntTypeGroup');updateMortgageCalc()"><input type="radio" name="mit" value="flat"/>Flat Rate</label>
  </div></div>
<div class="form-row">
  <div class="form-group"><label class="form-label">Tenure (months)</label>
    <input class="form-input" id="fMortTenure" type="number" min="1" placeholder="120" value="${m.tenure_months || ''}" data-on-input="updateMortgageCalc()"/></div>
  <div class="form-group"><label class="form-label">Lender Name</label>
    <input class="form-input" id="fMortLender" placeholder="e.g. SBI, Family member" value="${m.lender_name || ''}"/></div>
</div>
<div class="form-row">
  <div class="form-group"><label class="form-label">Loan Start Date</label>
    <input class="form-input" id="fMortStart" type="date" value="${m.start_date || ''}"/></div>
  <div class="form-group"><label class="form-label">Loan End Date</label>
    <input class="form-input" id="fMortEnd" type="date" value="${m.end_date || ''}"/></div>
</div>
<div class="computed-box" id="mortComputed" style="display:none">
  <div class="comp-row"><span class="comp-label">Outstanding Principal</span><span class="comp-value red" id="mortOutstanding">—</span></div>
  <div class="comp-row"><span class="comp-label">EMI Amount</span><span class="comp-value" id="mortEmi">—</span></div>
  <div class="comp-row"><span class="comp-label">Monthly Interest</span><span class="comp-value" id="mortMonthlyInt">—</span></div>
</div>
<div class="info-note" style="margin-top:8px">The outstanding loan amount will automatically appear in your Liabilities section as a Mortgage Loan.</div>`;
  }

  function loanOnAssetSection(m) {
    const hasLoan = m.has_loan || false, liabAdded = loanWillAddLiab || false;
    return `
<div class="separator"></div>
<div class="form-group">
  <label class="form-label">Was this purchased with a loan / borrowed money?</label>
  <div class="radio-group" id="hasLoanGroup">
    <label class="radio-opt${hasLoan === true || hasLoan === 'true' ? ' checked' : ''}" data-on-click="radioSelect(this,'hasLoanGroup');toggleLoanSection(true)"><input type="radio" name="hl" value="true"/>Yes, loan/borrowed</label>
    <label class="radio-opt${!hasLoan || hasLoan === false || hasLoan === 'false' ? ' checked' : ''}" data-on-click="radioSelect(this,'hasLoanGroup');toggleLoanSection(false)"><input type="radio" name="hl" value="false"/>No, fully paid</label>
  </div>
</div>
<div id="assetLoanPanel" class="loan-panel" style="${hasLoan === true || hasLoan === 'true' ? '' : 'display:none'}">
  <div class="loan-panel-header">
    <span style="font-size:1.2rem">💸</span>
    <div><div class="loan-panel-title">Loan / Borrowed Amount Details</div>
      <div style="font-size:.73rem;color:#991b1b">This will automatically be added to your Liabilities</div></div>
  </div>
  <div class="form-group"><label class="form-label">Loan Category</label>
    <div class="radio-group" id="loanCatGroup">
      ${['Home Loan', 'Vehicle Loan', 'Personal Loan', 'Family/Friend', 'Other'].map(o => `<label class="radio-opt${(m.loan_category || 'Home Loan') === o ? ' checked' : ''}" data-on-click="radioSelect(this,'loanCatGroup')"><input type="radio" name="lcat" value="${o}"/>${o}</label>`).join('')}
    </div></div>
  <div class="form-row">
    <div class="form-group"><label class="form-label">Total Loan Amount (₹)</label>
      <div class="prefix-wrap"><span class="inp-prefix">₹</span>
        <input class="form-input" id="fLoanTotalAmt" type="number" min="0" placeholder="0" value="${m.loan_total_amount || ''}"/></div></div>
    <div class="form-group"><label class="form-label">Amount Already Paid (₹)</label>
      <div class="prefix-wrap"><span class="inp-prefix">₹</span>
        <input class="form-input" id="fLoanPaidAmt" type="number" min="0" placeholder="0" value="${m.loan_paid_amount || 0}" data-on-input="updateLoanPendingCalc()"/></div></div>
  </div>
  <div class="form-row">
    <div class="form-group"><label class="form-label">Pending Amount (₹)</label>
      <div class="prefix-wrap"><span class="inp-prefix">₹</span>
        <input class="form-input" id="fLoanPendingAmt" type="number" min="0" placeholder="Auto-calculated" value="${m.loan_pending_amount || ''}"/></div>
      <span class="form-hint">= Total − Paid. Edit if needed.</span></div>
    <div class="form-group"><label class="form-label">Monthly EMI (₹)</label>
      <div class="prefix-wrap"><span class="inp-prefix">₹</span>
        <input class="form-input" id="fLoanEmiAmt" type="number" min="0" placeholder="0" value="${m.loan_emi || ''}"/></div></div>
  </div>
  <div class="form-group"><label class="form-label">Interest Rate (if any)</label>
    <div class="radio-group" id="loanHasIntGroup">
      <label class="radio-opt${(m.loan_has_interest !== false && m.loan_has_interest !== 'false') ? ' checked' : ''}" data-on-click="radioSelect(this,'loanHasIntGroup');toggleLoanInterest(true)"><input type="radio" name="lhi" value="true"/>Has Interest</label>
      <label class="radio-opt${(m.loan_has_interest === false || m.loan_has_interest === 'false') ? ' checked' : ''}" data-on-click="radioSelect(this,'loanHasIntGroup');toggleLoanInterest(false)"><input type="radio" name="lhi" value="false"/>No Interest (family/friend)</label>
    </div></div>
  <div id="loanInterestSection" style="${(m.loan_has_interest === false || m.loan_has_interest === 'false') ? 'display:none' : ''}">
    <div class="form-row">
      <div class="form-group"><label class="form-label">Interest Rate</label>
        <input class="form-input" id="fLoanIntRate" type="number" min="0" step="0.01" placeholder="e.g. 8.5" value="${m.loan_interest_rate || ''}"/></div>
      <div class="form-group"><label class="form-label">Rate Period</label>
        <div class="radio-group" id="loanRatePeriodGroup">
          <label class="radio-opt${(m.loan_rate_period || 'annual') === 'annual' ? ' checked' : ''}" data-on-click="radioSelect(this,'loanRatePeriodGroup')"><input type="radio" name="lrp" value="annual"/>Per Annum</label>
          <label class="radio-opt${(m.loan_rate_period || 'annual') === 'monthly' ? ' checked' : ''}" data-on-click="radioSelect(this,'loanRatePeriodGroup')"><input type="radio" name="lrp" value="monthly"/>Per Month</label>
        </div></div>
    </div>
    <div class="form-group"><label class="form-label">Interest Type</label>
      <div class="radio-group" id="loanIntTypeGroup">
        <label class="radio-opt${(m.loan_interest_type || 'reducing') === 'reducing' ? ' checked' : ''}" data-on-click="radioSelect(this,'loanIntTypeGroup')"><input type="radio" name="lit" value="reducing"/>Reducing Balance</label>
        <label class="radio-opt${(m.loan_interest_type || 'reducing') === 'flat' ? ' checked' : ''}" data-on-click="radioSelect(this,'loanIntTypeGroup')"><input type="radio" name="lit" value="flat"/>Flat Rate</label>
      </div></div>
  </div>
  <div class="form-row">
    <div class="form-group"><label class="form-label">Loan Start Date</label>
      <input class="form-input" id="fLoanStartDate" type="date" value="${m.loan_start_date || ''}"/></div>
    <div class="form-group"><label class="form-label">Loan End / Final Date</label>
      <input class="form-input" id="fLoanEndDate" type="date" value="${m.loan_end_date || ''}"/></div>
  </div>
  <div class="liab-added-badge" id="liabAddedBadge" style="${liabAdded ? '' : 'display:none'}">
    ✅ This loan is tracked in your Liabilities section automatically.
  </div>
</div>`;
  }

  function loanFields(m, loanCat) {
    return `
<div class="form-group"><label class="form-label">Entry Name <span class="req">*</span></label>
  <input class="form-input" id="fName" placeholder="e.g. SBI Home Loan" value="${m.name || ''}"/></div>
<div class="form-group"><label class="form-label">Loan Status <span class="req">*</span></label>
  <div class="radio-group" id="loanStatusGroup">
    <label class="radio-opt${(m.loan_status || 'current') === 'new' ? ' checked' : ''}" data-on-click="radioSelect(this,'loanStatusGroup');toggleLoanStatus('new')"><input type="radio" name="ls" value="new"/>New Loan</label>
    <label class="radio-opt${(m.loan_status || 'current') === 'current' ? ' checked' : ''}" data-on-click="radioSelect(this,'loanStatusGroup');toggleLoanStatus('current')"><input type="radio" name="ls" value="current"/>Existing / Current</label>
  </div></div>
<div class="form-row">
  <div class="form-group"><label class="form-label">Principal Amount (₹) <span class="req">*</span></label>
    <div class="prefix-wrap"><span class="inp-prefix">₹</span>
      <input class="form-input" id="fLoanPrincipal" type="number" min="0" placeholder="0" value="${m.principal_original || ''}" data-on-input="updateLoanCalc()"/></div></div>
  <div class="form-group"><label class="form-label">Interest Rate <span class="req">*</span></label>
    <input class="form-input" id="fLoanRate" type="number" min="0" step="0.01" placeholder="e.g. 8.5" value="${m.interest_rate || ''}" data-on-input="updateLoanCalc()"/></div>
</div>
<div class="form-row">
  <div class="form-group"><label class="form-label">Rate Period</label>
    <div class="radio-group" id="ratePeriodGroup">
      <label class="radio-opt${(m.rate_period || 'annual') === 'annual' ? ' checked' : ''}" data-on-click="radioSelect(this,'ratePeriodGroup');updateLoanCalc()"><input type="radio" name="rp" value="annual"/>Per Annum</label>
      <label class="radio-opt${(m.rate_period || 'annual') === 'monthly' ? ' checked' : ''}" data-on-click="radioSelect(this,'ratePeriodGroup');updateLoanCalc()"><input type="radio" name="rp" value="monthly"/>Per Month</label>
    </div></div>
  <div class="form-group"><label class="form-label">Interest Type</label>
    <div class="radio-group" id="intTypeGroup">
      <label class="radio-opt${(m.interest_type || 'reducing') === 'reducing' ? ' checked' : ''}" data-on-click="radioSelect(this,'intTypeGroup');updateLoanCalc()"><input type="radio" name="itype" value="reducing"/>Reducing Balance</label>
      <label class="radio-opt${(m.interest_type || 'reducing') === 'flat' ? ' checked' : ''}" data-on-click="radioSelect(this,'intTypeGroup');updateLoanCalc()"><input type="radio" name="itype" value="flat"/>Flat Rate</label>
    </div></div>
</div>
<div class="info-note"><strong>Flat:</strong> Interest always on full principal (costlier). <strong>Reducing:</strong> Interest falls as you repay (standard bank loans).</div>
<div id="loanCurrentSection" style="${(m.loan_status || 'current') === 'new' ? 'display:none' : ''}">
  <div class="separator"></div><div class="section-label" style="margin-top:8px">Existing Loan Details</div>
  <div class="form-row">
    <div class="form-group"><label class="form-label">Principal Already Paid (₹)</label>
      <div class="prefix-wrap"><span class="inp-prefix">₹</span>
        <input class="form-input" id="fLoanPaid" type="number" min="0" placeholder="0" value="${m.principal_paid || 0}" data-on-input="updateLoanCalc()"/></div></div>
    <div class="form-group"><label class="form-label">Loan Start Date</label>
      <input class="form-input" id="fLoanStart" type="date" value="${m.start_date || ''}" data-on-change="updateLoanCalc()"/></div>
  </div>
</div>
<div class="form-row">
  <div class="form-group"><label class="form-label">Tenure (months) <span class="req">*</span></label>
    <input class="form-input" id="fLoanTenure" type="number" min="1" placeholder="e.g. 240" value="${m.tenure_months || ''}" data-on-input="updateLoanCalc()"/></div>
  <div class="form-group"><label class="form-label">Loan End Date</label>
    <input class="form-input" id="fLoanEnd" type="date" value="${m.end_date || ''}"/></div>
</div>
<div class="computed-box" id="loanComputed" style="display:none">
  <div class="comp-row"><span class="comp-label">Outstanding Principal</span><span class="comp-value red" id="loanOutstanding">—</span></div>
  <div class="comp-row"><span class="comp-label">EMI Amount</span><span class="comp-value" id="loanEmi">—</span></div>
  <div class="comp-row"><span class="comp-label">Monthly Interest</span><span class="comp-value" id="loanMonthlyInt">—</span></div>
</div>`;
  }

  function creditCardFields(m) {
    return `
<div class="form-group"><label class="form-label">Entry Name <span class="req">*</span></label>
  <input class="form-input" id="fName" placeholder="e.g. HDFC Millennia Card" value="${m.name || ''}"/></div>
<div class="form-group"><label class="form-label">Bank / Issuer</label>
  <input class="form-input" id="fCcBank" placeholder="e.g. HDFC, SBI, ICICI" value="${m.bank_name || ''}"/></div>
<div class="form-row">
  <div class="form-group"><label class="form-label">Total Outstanding (₹) <span class="req">*</span></label>
    <div class="prefix-wrap"><span class="inp-prefix">₹</span>
      <input class="form-input" id="fCcOutstanding" type="number" min="0" placeholder="0" value="${m.outstanding || ''}" data-on-input="setComputed(this.value)"/></div></div>
  <div class="form-group"><label class="form-label">Minimum Due (₹)</label>
    <div class="prefix-wrap"><span class="inp-prefix">₹</span>
      <input class="form-input" id="fCcMinDue" type="number" min="0" placeholder="0" value="${m.min_due || ''}"/></div></div>
</div>
<div class="form-row">
  <div class="form-group"><label class="form-label">Payment Due Date</label>
    <input class="form-input" id="fCcDueDate" type="date" value="${m.due_date || ''}"/></div>
  <div class="form-group"><label class="form-label">Interest Rate (% p.a.)</label>
    <input class="form-input" id="fCcRate" type="number" min="0" step="0.1" placeholder="36" value="${m.interest_rate || 36}"/></div>
</div>
<div class="info-note red-note">⚠️ CC interest (36–42% p.a.) is the costliest debt. Pay full outstanding, not just minimum.</div>`;
  }

  function emiFields(m) {
    return `
<div class="form-group"><label class="form-label">Entry Name <span class="req">*</span></label>
  <input class="form-input" id="fName" placeholder="e.g. iPhone 15 EMI" value="${m.name || ''}"/></div>
<div class="form-row">
  <div class="form-group"><label class="form-label">Provider / Platform</label>
    <input class="form-input" id="fEmiProvider" placeholder="e.g. Bajaj Finserv" value="${m.provider || ''}"/></div>
  <div class="form-group"><label class="form-label">Item / Purpose</label>
    <input class="form-input" id="fEmiItem" placeholder="e.g. Samsung TV" value="${m.item_name || ''}"/></div>
</div>
<div class="form-row">
  <div class="form-group"><label class="form-label">Total Amount (₹) <span class="req">*</span></label>
    <div class="prefix-wrap"><span class="inp-prefix">₹</span>
      <input class="form-input" id="fEmiTotal" type="number" min="0" placeholder="0" value="${m.total_amount || ''}" data-on-input="updateEmiCalc()"/></div></div>
  <div class="form-group"><label class="form-label">Monthly EMI (₹)</label>
    <div class="prefix-wrap"><span class="inp-prefix">₹</span>
      <input class="form-input" id="fEmiAmount" type="number" min="0" placeholder="0" value="${m.emi_amount || ''}" data-on-input="updateEmiCalc()"/></div></div>
</div>
<div class="form-row">
  <div class="form-group"><label class="form-label">Total Months</label>
    <input class="form-input" id="fEmiTotalMonths" type="number" min="1" placeholder="12" value="${m.months_total || ''}" data-on-input="updateEmiCalc()"/></div>
  <div class="form-group"><label class="form-label">Months Already Paid</label>
    <input class="form-input" id="fEmiPaidMonths" type="number" min="0" placeholder="0" value="${m.months_paid || 0}" data-on-input="updateEmiCalc()"/></div>
</div>
<div class="form-row">
  <div class="form-group"><label class="form-label">EMI Start Date</label>
    <input class="form-input" id="fEmiStart" type="date" value="${m.start_date || ''}"/></div>
  <div class="form-group"><label class="form-label">EMI End Date</label>
    <input class="form-input" id="fEmiEnd" type="date" value="${m.end_date || ''}"/></div>
</div>
<div class="computed-box" id="emiComputed" style="display:none">
  <div class="comp-row"><span class="comp-label">Outstanding</span><span class="comp-value red" id="emiOutstanding">—</span></div>
  <div class="comp-row"><span class="comp-label">Paid So Far</span><span class="comp-value" id="emiPaid">—</span></div>
</div>`;
  }

  function mortgageLoanFields(m) {
    return `
<div class="form-group"><label class="form-label">Entry Name <span class="req">*</span></label>
  <input class="form-input" id="fName" placeholder="e.g. Mortgage Loan against Land" value="${m.name || ''}"/></div>
<div class="form-group"><label class="form-label">Collateral Used</label>
  <input class="form-input" id="fMortCollateral" placeholder="e.g. Plot at Chennai, Gold 200g" value="${m.collateral_type || ''}"/></div>
<div class="form-row">
  <div class="form-group"><label class="form-label">Collateral Value (₹)</label>
    <div class="prefix-wrap"><span class="inp-prefix">₹</span>
      <input class="form-input" id="fMortCollValue" type="number" min="0" placeholder="0" value="${m.collateral_value || ''}"/></div></div>
  <div class="form-group"><label class="form-label">Loan Amount (₹) <span class="req">*</span></label>
    <div class="prefix-wrap"><span class="inp-prefix">₹</span>
      <input class="form-input" id="fMortLoanAmtL" type="number" min="0" placeholder="0" value="${m.loan_amount || ''}" data-on-input="updateMortgageLiabCalc()"/></div></div>
</div>
<div class="form-row">
  <div class="form-group"><label class="form-label">Principal Paid (₹)</label>
    <div class="prefix-wrap"><span class="inp-prefix">₹</span>
      <input class="form-input" id="fMortPaidL" type="number" min="0" placeholder="0" value="${m.principal_paid || 0}" data-on-input="updateMortgageLiabCalc()"/></div></div>
  <div class="form-group"><label class="form-label">Interest Rate</label>
    <input class="form-input" id="fMortRateL" type="number" min="0" step="0.01" placeholder="e.g. 9.5" value="${m.interest_rate || ''}" data-on-input="updateMortgageLiabCalc()"/></div>
</div>
<div class="form-row">
  <div class="form-group"><label class="form-label">Rate Period</label>
    <div class="radio-group" id="mortLiabRatePeriodGroup">
      <label class="radio-opt${(m.rate_period || 'annual') === 'annual' ? ' checked' : ''}" data-on-click="radioSelect(this,'mortLiabRatePeriodGroup');updateMortgageLiabCalc()"><input type="radio" name="mlrp" value="annual"/>Per Annum</label>
      <label class="radio-opt${(m.rate_period || 'annual') === 'monthly' ? ' checked' : ''}" data-on-click="radioSelect(this,'mortLiabRatePeriodGroup');updateMortgageLiabCalc()"><input type="radio" name="mlrp" value="monthly"/>Per Month</label>
    </div></div>
  <div class="form-group"><label class="form-label">Interest Type</label>
    <div class="radio-group" id="mortLiabIntTypeGroup">
      <label class="radio-opt${(m.interest_type || 'reducing') === 'reducing' ? ' checked' : ''}" data-on-click="radioSelect(this,'mortLiabIntTypeGroup')"><input type="radio" name="mlit" value="reducing"/>Reducing</label>
      <label class="radio-opt${(m.interest_type || 'reducing') === 'flat' ? ' checked' : ''}" data-on-click="radioSelect(this,'mortLiabIntTypeGroup')"><input type="radio" name="mlit" value="flat"/>Flat</label>
    </div></div>
</div>
<div class="form-row">
  <div class="form-group"><label class="form-label">Tenure (months)</label>
    <input class="form-input" id="fMortTenureL" type="number" min="1" placeholder="120" value="${m.tenure_months || ''}" data-on-input="updateMortgageLiabCalc()"/></div>
  <div class="form-group"><label class="form-label">Lender</label>
    <input class="form-input" id="fMortLenderL" placeholder="Bank or lender name" value="${m.lender_name || ''}"/></div>
</div>
<div class="form-row">
  <div class="form-group"><label class="form-label">Start Date</label>
    <input class="form-input" id="fMortStartL" type="date" value="${m.start_date || ''}"/></div>
  <div class="form-group"><label class="form-label">End Date</label>
    <input class="form-input" id="fMortEndL" type="date" value="${m.end_date || ''}"/></div>
</div>
<div class="computed-box" id="mortLiabComputed" style="display:none">
  <div class="comp-row"><span class="comp-label">Outstanding</span><span class="comp-value red" id="mortLiabOutstanding">—</span></div>
  <div class="comp-row"><span class="comp-label">EMI</span><span class="comp-value" id="mortLiabEmi">—</span></div>
</div>`;
  }

  function otherFields(m, entryType) {
    return `
<div class="form-group"><label class="form-label">Entry Name <span class="req">*</span></label>
  <input class="form-input" id="fName" placeholder="What is this?" value="${m.name || ''}"/></div>
<div class="form-group"><label class="form-label">Current Value (₹) <span class="req">*</span></label>
  <div class="prefix-wrap"><span class="inp-prefix">₹</span>
    <input class="form-input" id="fOtherValue" type="number" min="0" placeholder="0" value="${m.other_value || ''}" data-on-input="setComputed(this.value)"/></div></div>
<div class="form-row">
  <div class="form-group"><label class="form-label">Start Date</label>
    <input class="form-input" id="fOtherStart" type="date" value="${m.start_date || ''}"/></div>
  <div class="form-group"><label class="form-label">End / Maturity Date</label>
    <input class="form-input" id="fOtherEnd" type="date" value="${m.end_date || ''}"/></div>
</div>
<div class="ai-other-panel">
  <div style="display:flex;align-items:center;gap:10px;margin-bottom:12px">
    <span style="font-size:1.2rem">✨</span>
    <div><div class="ai-other-title">AI Classification</div><div style="font-size:.74rem;color:#4338ca">Describe your ${entryType} — AI will categorise it</div></div>
  </div>
  <div class="form-group"><label class="form-label">Description</label>
    <textarea class="form-textarea" id="fOtherDesc" rows="2" placeholder="e.g. I have a chit fund paying out in 6 months…">${m.description || ''}</textarea></div>
  <button class="btn-compute" type="button" data-on-click="runAiClassify()" id="btnAiClassify" style="margin-top:8px;width:100%;justify-content:center">✨ Classify with AI</button>
  <div id="aiResultBox" style="display:none"></div>
</div>`;
  }

  /* ═══════════════════════════════════════════════════════
     LIVE COMPUTE FUNCTIONS
  ═══════════════════════════════════════════════════════ */
  function updateGoldCalc() {
    const w = parseFloat(document.getElementById('fGoldWeight')?.value) || 0;
    const r = parseFloat(document.getElementById('fGoldRate')?.value) || 0;
    const box = document.getElementById('goldComputed'), el = document.getElementById('goldCalcVal');
    if (w > 0 && r > 0) { computedValue = w * r; if (el) el.textContent = fmt(w * r); if (box) box.style.display = 'block'; }
    else if (box) box.style.display = 'none';
    // Show karat only for Gold
    const metal = getRadioVal('metalTypeGroup') || 'Gold';
    const karatWrap = document.getElementById('karatGroupWrap');
    if (karatWrap) karatWrap.style.display = metal === 'Gold' ? '' : 'none';
  }
  async function updateVehicleCalc() {
    const price = parseFloat(document.getElementById('fVehPurchasePrice')?.value) || 0;
    const dateVal = document.getElementById('fVehPurchaseDate')?.value;
    const vType = getRadioVal('vehTypeGroup') || 'Car';
    if (!price || !dateVal) return;
    const fd = new FormData(); fd.append('purchase_price', price); fd.append('purchase_date', dateVal); fd.append('vehicle_type', vType);
    try { const res = await fetch(`${API}/networth/compute/vehicle`, { method: 'POST', body: fd }); const data = await res.json(); computedValue = data.current_value; document.getElementById('vehCalcVal').textContent = fmt(data.current_value); document.getElementById('vehDepNote').textContent = `${data.depreciation_rate}% p.a. depreciation`; document.getElementById('vehComputed').style.display = 'block'; } catch (e) { }
  }
  async function updateFdCalc() {
    const principal = parseFloat(document.getElementById('fFdPrincipal')?.value) || 0;
    const rate = parseFloat(document.getElementById('fFdRate')?.value) || 0;
    const compLabel = getRadioVal('compGroup') || 'Quarterly';
    const start = document.getElementById('fFdStart')?.value, mat = document.getElementById('fFdMaturity')?.value;
    if (!principal || !rate || !start || !mat) return;
    const compMap = { 'Simple': 'simple', 'Monthly': 'monthly', 'Quarterly': 'quarterly', 'Annually': 'annually' };
    const fd = new FormData(); fd.append('principal', principal); fd.append('interest_rate', rate); fd.append('compounding', compMap[compLabel] || 'quarterly'); fd.append('start_date', start); fd.append('maturity_date', mat);
    try { const res = await fetch(`${API}/networth/compute/fd`, { method: 'POST', body: fd }); const data = await res.json(); computedValue = data.current_value; document.getElementById('fdCurrentVal').textContent = fmt(data.current_value); document.getElementById('fdMaturityVal').textContent = fmt(data.maturity_value); document.getElementById('fdInterest').textContent = fmt(data.maturity_value - principal); document.getElementById('fdComputed').style.display = 'block'; } catch (e) { }
  }
  function updateInvCalc() {
    const inv = parseFloat(document.getElementById('fInvInvested')?.value) || 0;
    const cur = parseFloat(document.getElementById('fInvCurrent')?.value) || 0;
    computedValue = cur;
    if (inv > 0 && cur > 0) {
      const gain = cur - inv, pct = ((gain / inv) * 100).toFixed(2);
      const gel = document.getElementById('invGainLoss'), pel = document.getElementById('invReturnPct');
      if (gel) { gel.textContent = fmt(gain); gel.className = 'comp-value ' + (gain >= 0 ? 'green' : 'red'); }
      if (pel) { pel.textContent = pct + '%'; pel.className = 'comp-value ' + (gain >= 0 ? 'green' : 'red'); }
      document.getElementById('invComputed').style.display = 'block';
    }
  }
  async function updateLoanCalc() {
    const principal = parseFloat(document.getElementById('fLoanPrincipal')?.value) || 0;
    const rate = parseFloat(document.getElementById('fLoanRate')?.value) || 0;
    const paid = parseFloat(document.getElementById('fLoanPaid')?.value) || 0;
    const tenure = parseInt(document.getElementById('fLoanTenure')?.value) || 0;
    const rPeriod = getRadioVal('ratePeriodGroup') || 'annual';
    const intType = getRadioVal('intTypeGroup') || 'reducing';
    if (!principal || !rate) return;
    const fd = new FormData(); fd.append('principal', principal); fd.append('principal_paid', paid); fd.append('interest_rate', rate); fd.append('rate_period', rPeriod); fd.append('interest_type', intType); fd.append('tenure_months', tenure || 0);
    try { const res = await fetch(`${API}/networth/compute/loan`, { method: 'POST', body: fd }); const data = await res.json(); computedValue = data.outstanding; setCalc('loanOutstanding', data.outstanding); setCalc('loanEmi', data.emi_amount, data.emi_amount > 0 ? fmt(data.emi_amount) : '—'); document.getElementById('loanMonthlyInt').textContent = fmt(data.monthly_interest); document.getElementById('loanComputed').style.display = 'block'; } catch (e) { }
  }
  function updateEmiCalc() {
    const total = parseFloat(document.getElementById('fEmiTotal')?.value) || 0;
    const emi = parseFloat(document.getElementById('fEmiAmount')?.value) || 0;
    const months = parseInt(document.getElementById('fEmiTotalMonths')?.value) || 0;
    const paid = parseInt(document.getElementById('fEmiPaidMonths')?.value) || 0;
    if (total > 0 && emi > 0 && months > 0) { const paidAmt = emi * paid, outstanding = Math.max(total - paidAmt, 0); computedValue = outstanding; setCalc('emiOutstanding', outstanding); document.getElementById('emiPaid').textContent = fmt(paidAmt); document.getElementById('emiComputed').style.display = 'block'; }
    else if (total > 0) { computedValue = total; }
  }
  async function updateMortgageCalc() {
    const loan = parseFloat(document.getElementById('fMortLoanAmt')?.value) || 0, paid = parseFloat(document.getElementById('fMortPaid')?.value) || 0;
    const rate = parseFloat(document.getElementById('fMortRate')?.value) || 0, tenure = parseInt(document.getElementById('fMortTenure')?.value) || 0;
    const rp = getRadioVal('mortRatePeriodGroup') || 'annual', it = getRadioVal('mortIntTypeGroup') || 'reducing';
    if (!loan || !rate) return;
    const fd = new FormData(); fd.append('principal', loan); fd.append('principal_paid', paid); fd.append('interest_rate', rate); fd.append('rate_period', rp); fd.append('interest_type', it); fd.append('tenure_months', tenure || 0);
    try { const res = await fetch(`${API}/networth/compute/loan`, { method: 'POST', body: fd }); const data = await res.json(); document.getElementById('mortOutstanding').textContent = fmt(data.outstanding); document.getElementById('mortEmi').textContent = data.emi_amount > 0 ? fmt(data.emi_amount) : '—'; document.getElementById('mortMonthlyInt').textContent = fmt(data.monthly_interest); document.getElementById('mortComputed').style.display = 'block'; } catch (e) { }
  }
  async function updateMortgageLiabCalc() {
    const loan = parseFloat(document.getElementById('fMortLoanAmtL')?.value) || 0, paid = parseFloat(document.getElementById('fMortPaidL')?.value) || 0;
    const rate = parseFloat(document.getElementById('fMortRateL')?.value) || 0, tenure = parseInt(document.getElementById('fMortTenureL')?.value) || 0;
    const rp = getRadioVal('mortLiabRatePeriodGroup') || 'annual';
    if (!loan || !rate) return;
    const fd = new FormData(); fd.append('principal', loan); fd.append('principal_paid', paid); fd.append('interest_rate', rate); fd.append('rate_period', rp); fd.append('interest_type', 'reducing'); fd.append('tenure_months', tenure || 0);
    try { const res = await fetch(`${API}/networth/compute/loan`, { method: 'POST', body: fd }); const data = await res.json(); computedValue = data.outstanding; setCalc('mortLiabOutstanding', data.outstanding); setCalc('mortLiabEmi', data.emi_amount, data.emi_amount > 0 ? fmt(data.emi_amount) : '—'); document.getElementById('mortLiabComputed').style.display = 'block'; } catch (e) { }
  }
  function updateLoanPendingCalc() {
    const total = parseFloat(document.getElementById('fLoanTotalAmt')?.value) || 0, paid = parseFloat(document.getElementById('fLoanPaidAmt')?.value) || 0;
    const el = document.getElementById('fLoanPendingAmt'); if (el && total > 0) el.value = Math.max(total - paid, 0).toFixed(0);
  }
  function updateBizCalc() {
    const val = parseFloat(document.getElementById('fBizValue')?.value) || 0, own = parseFloat(document.getElementById('fBizOwnership')?.value) || 100;
    const share = val * (own / 100), el = document.getElementById('fBizShareValue');
    if (el && !el.value) el.value = share.toFixed(0);
    computedValue = parseFloat(document.getElementById('fBizShareValue')?.value) || share;
  }
  function toggleLoanStatus(status) { const s = document.getElementById('loanCurrentSection'); if (s) s.style.display = status === 'new' ? 'none' : ''; }
  function toggleLoanSection(show) { const p = document.getElementById('assetLoanPanel'); if (p) p.style.display = show ? 'block' : 'none'; }
  function toggleLoanInterest(show) { const s = document.getElementById('loanInterestSection'); if (s) s.style.display = show ? 'block' : 'none'; }

  /* ── HELPERS ── */
  function getRadioVal(groupId) { const el = document.querySelector(`#${groupId} .radio-opt.checked input`); return el ? el.value : null; }
  function radioSelect(lbl, groupId) { document.querySelectorAll(`#${groupId} .radio-opt`).forEach(l => l.classList.remove('checked')); lbl.classList.add('checked'); }
  function attachLiveEvents() {
    document.getElementById('fBizValue')?.addEventListener('input', updateBizCalc);
    document.getElementById('fBizOwnership')?.addEventListener('input', updateBizCalc);
    document.getElementById('fLoanTotalAmt')?.addEventListener('input', updateLoanPendingCalc);
    // Apply initial karat visibility for Gold & Jewellery form
    if (selCat === 'Gold & Jewellery') updateGoldCalc();
  }
  function populateComputed(item) {
    computedValue = item.current_value;
    setTimeout(() => {
      if (selCat === 'Gold & Jewellery') updateGoldCalc();
      if (selCat === 'Market Investments') updateInvCalc();
      if (selCat === 'EMI / BNPL') updateEmiCalc();
      if (selCat === 'Mortgage Asset') updateMortgageCalc();
      if (selCat === 'Mortgage Loan') updateMortgageLiabCalc();
      if (['Home Loan', 'Personal Loan', 'Vehicle Loan', 'Education Loan', 'Loan'].includes(selCat)) updateLoanCalc();
    }, 100);
  }

  /* ── AI CLASSIFY ── */
  async function runAiClassify() {
    const desc = document.getElementById('fOtherDesc')?.value.trim();
    if (!desc) { showToast('Enter a description first.', 'error'); return; }
    const btn = document.getElementById('btnAiClassify'); btn.textContent = '⏳ Classifying…'; btn.disabled = true;
    try {
      const fd = new FormData(); fd.append('description', desc);
      const res = await fetch(`${API}/networth/ai-classify`, { method: 'POST', body: fd }); const data = await res.json();
      aiClassifyResult = data;
      document.getElementById('aiResultBox').style.display = 'block';
      document.getElementById('aiResultBox').innerHTML = `<div class="ai-result-box"><div class="ai-res-row"><span class="ai-res-label">Type</span><span class="ai-res-val">${esc(data.entry_type)}</span></div><div class="ai-res-row"><span class="ai-res-label">Category</span><span class="ai-res-val">${esc(data.category)}</span></div><div class="ai-res-row"><span class="ai-res-label">Name</span><span class="ai-res-val">${esc(data.suggested_name)}</span></div><div class="ai-res-row"><span class="ai-res-label">Notes</span><span class="ai-res-val" style="font-weight:400;color:var(--sl500)">${esc(data.notes)}</span></div></div>`;
      showToast('AI classification done!', 'success');
    } catch (e) { showToast('AI classification failed.', 'error'); }
    finally { btn.textContent = '✨ Classify with AI'; btn.disabled = false; }
  }

  /* ═══════════════════════════════════════════════════════
     COLLECT META & SUBMIT
  ═══════════════════════════════════════════════════════ */
  function readLoanComputedFromDOM() {
    for (const id of ['loanOutstanding', 'mortLiabOutstanding', 'emiOutstanding']) { const v = readCalc(id); if (v > 0) return v; }
    const ccEl = document.getElementById('fCcOutstanding'); if (ccEl) return parseFloat(ccEl.value) || 0;
    return computedValue;
  }

  function collectMeta() {
    const gv = id => document.getElementById(id)?.value || '';
    const gn = id => parseFloat(document.getElementById(id)?.value) || 0;
    const gi = id => parseInt(document.getElementById(id)?.value) || 0;
    const rv = g => getRadioVal(g);
    const name = gv('fName'); let meta = { name }, startDate = '', endDate = '';

    function loanOnAssetMeta() {
      const hasLoan = rv('hasLoanGroup') === 'true';
      const loa = { has_loan: hasLoan, loan_category: rv('loanCatGroup') || 'Personal Loan', loan_total_amount: gn('fLoanTotalAmt'), loan_paid_amount: gn('fLoanPaidAmt'), loan_pending_amount: gn('fLoanPendingAmt'), loan_emi: gn('fLoanEmiAmt'), loan_has_interest: rv('loanHasIntGroup') !== 'false', loan_interest_rate: gn('fLoanIntRate'), loan_rate_period: rv('loanRatePeriodGroup') || 'annual', loan_interest_type: rv('loanIntTypeGroup') || 'reducing', loan_start_date: gv('fLoanStartDate'), loan_end_date: gv('fLoanEndDate') };
      loanWillAddLiab = hasLoan && loa.loan_pending_amount > 0; return loa;
    }

    switch (selCat) {
      case 'Gold & Jewellery': meta = { ...meta, metal_type: rv('metalTypeGroup') || 'Gold', karat: rv('karatGroup') || '22K', weight_g: gn('fGoldWeight'), rate_per_g: gn('fGoldRate'), ...loanOnAssetMeta() }; computedValue = meta.weight_g * meta.rate_per_g; break;
      case 'Real Estate': meta = { ...meta, property_type: rv('propTypeGroup') || 'Apartment/Flat', area_sqft: gn('fAreaSqft'), purchase_price: gn('fRePurchasePrice'), current_price: gn('fReCurrentPrice'), purchase_date: gv('fRePurchaseDate'), ...loanOnAssetMeta() }; computedValue = meta.current_price; startDate = meta.purchase_date; break;
      case 'Vehicle': meta = { ...meta, vehicle_type: rv('vehTypeGroup') || 'Car', make_model: gv('fVehModel'), purchase_price: gn('fVehPurchasePrice'), purchase_date: gv('fVehPurchaseDate'), depreciation_rate: 15, computed_value: computedValue, override_value: gn('fVehOverride'), ...loanOnAssetMeta() }; if (meta.override_value) computedValue = meta.override_value; startDate = meta.purchase_date; break;
      case 'Fixed Deposit': meta = { ...meta, deposit_type_label: rv('depTypeGroup') || 'FD (Fixed Deposit)', principal: gn('fFdPrincipal'), interest_rate: gn('fFdRate'), compounding_label: rv('compGroup') || 'Quarterly', compounding: { 'Simple': 'simple', 'Monthly': 'monthly', 'Quarterly': 'quarterly', 'Annually': 'annually' }[rv('compGroup')] || 'quarterly', start_date: gv('fFdStart'), maturity_date: gv('fFdMaturity') }; startDate = meta.start_date; endDate = meta.maturity_date; break;
      case 'Market Investments': meta = { ...meta, inv_type: rv('invTypeGroup') || 'Mutual Fund', payment_mode: rv('payModeGroup') || 'SIP (Monthly)', invested_amount: gn('fInvInvested'), current_value: gn('fInvCurrent'), expected_return: gn('fInvReturn'), start_date: gv('fInvStart') }; computedValue = meta.current_value; startDate = meta.start_date; break;
      case 'Retirement Fund': meta = { ...meta, fund_type: rv('retTypeGroup') || 'EPF', current_balance: gn('fRetBalance'), monthly_contribution: gn('fRetContrib'), start_date: gv('fRetStart'), end_date: gv('fRetEnd') }; computedValue = meta.current_balance; startDate = meta.start_date; endDate = meta.end_date; break;
      case 'Cash & Savings': meta = { ...meta, account_type: rv('cashTypeGroup') || 'Savings Account', current_balance: gn('fCashBalance') }; computedValue = meta.current_balance; break;
      case 'Insurance': meta = { ...meta, insurance_type: rv('insTypeGroup') || 'Endowment', surrender_value: gn('fInsSurrValue'), annual_premium: gn('fInsPremium'), start_date: gv('fInsStart'), end_date: gv('fInsEnd') }; computedValue = meta.surrender_value; startDate = meta.start_date; endDate = meta.end_date; break;
      case 'Business / Equity': meta = { ...meta, ownership_pct: gn('fBizOwnership'), business_value: gn('fBizValue'), share_value: gn('fBizShareValue') }; computedValue = meta.share_value || meta.business_value; break;
      case 'Tax Refund': meta = { ...meta, refund_amount: gn('fTaxRefundAmt'), expected_date: gv('fTaxExpDate') }; computedValue = meta.refund_amount; endDate = meta.expected_date; break;
      case 'Mortgage Asset': meta = { ...meta, collateral_type: rv('collTypeGroup') || 'Real Estate', collateral_value: gn('fCollValue'), loan_amount: gn('fMortLoanAmt'), principal_paid: gn('fMortPaid'), interest_rate: gn('fMortRate'), rate_period: rv('mortRatePeriodGroup') || 'annual', interest_type: rv('mortIntTypeGroup') || 'reducing', tenure_months: gi('fMortTenure'), lender_name: gv('fMortLender'), start_date: gv('fMortStart'), end_date: gv('fMortEnd'), has_loan: true, loan_category: 'Mortgage Loan', loan_total_amount: gn('fMortLoanAmt'), loan_paid_amount: gn('fMortPaid'), loan_pending_amount: Math.max(gn('fMortLoanAmt') - gn('fMortPaid'), 0), loan_interest_rate: gn('fMortRate'), loan_rate_period: rv('mortRatePeriodGroup') || 'annual', loan_interest_type: rv('mortIntTypeGroup') || 'reducing', loan_emi: 0, loan_start_date: gv('fMortStart'), loan_end_date: gv('fMortEnd'), loan_has_interest: true }; computedValue = meta.collateral_value; startDate = meta.start_date; endDate = meta.end_date; break;
      case 'Home Loan': case 'Personal Loan': case 'Vehicle Loan': case 'Education Loan': case 'Loan': {
        const loanDom = readCalc('loanOutstanding');
        const principalAmt = gn('fLoanPrincipal'), paidAmt = gn('fLoanPaid');
        const outstanding = loanDom > 0 ? loanDom : Math.max(principalAmt - paidAmt, 0);
        computedValue = outstanding;
        meta = { ...meta, loan_type: selCat, principal_original: principalAmt, principal_paid: paidAmt, principal_outstanding: outstanding, interest_rate: gn('fLoanRate'), rate_period: rv('ratePeriodGroup') || 'annual', interest_type: rv('intTypeGroup') || 'reducing', loan_status: rv('loanStatusGroup') || 'current', start_date: gv('fLoanStart'), end_date: gv('fLoanEnd'), tenure_months: gi('fLoanTenure'), emi_amount: readCalc('loanEmi') };
        startDate = meta.start_date; endDate = meta.end_date; break;
      }
      case 'Credit Card Due': meta = { ...meta, bank_name: gv('fCcBank'), outstanding: gn('fCcOutstanding'), min_due: gn('fCcMinDue'), due_date: gv('fCcDueDate'), interest_rate: gn('fCcRate') || 36 }; computedValue = meta.outstanding; endDate = meta.due_date; break;
      case 'EMI / BNPL': { const eTotal = gn('fEmiTotal'), eEmi = gn('fEmiAmount'), eTotalM = gi('fEmiTotalMonths'), ePaidM = gi('fEmiPaidMonths'); const ePaid = eEmi * ePaidM; computedValue = eEmi > 0 && eTotalM > 0 ? Math.max(eTotal - ePaid, 0) : eTotal; meta = { ...meta, provider: gv('fEmiProvider'), item_name: gv('fEmiItem'), total_amount: eTotal, emi_amount: eEmi, months_total: eTotalM, months_paid: ePaidM, paid_amount: ePaid, start_date: gv('fEmiStart'), end_date: gv('fEmiEnd') }; startDate = meta.start_date; endDate = meta.end_date; break; }
      case 'Mortgage Loan': { const mlDom = readCalc('mortLiabOutstanding'); const mlLoan = gn('fMortLoanAmtL'), mlPaid = gn('fMortPaidL'); computedValue = mlDom > 0 ? mlDom : Math.max(mlLoan - mlPaid, 0); meta = { ...meta, collateral_type: gv('fMortCollateral'), collateral_value: gn('fMortCollValue'), loan_amount: mlLoan, principal_paid: mlPaid, principal_outstanding: computedValue, interest_rate: gn('fMortRateL'), rate_period: rv('mortLiabRatePeriodGroup') || 'annual', interest_type: rv('mortLiabIntTypeGroup') || 'reducing', tenure_months: gi('fMortTenureL'), lender_name: gv('fMortLenderL'), start_date: gv('fMortStartL'), end_date: gv('fMortEndL'), emi_amount: readCalc('mortLiabEmi') }; startDate = meta.start_date; endDate = meta.end_date; break; }
      case 'Other Asset': case 'Other Liability': meta = { ...meta, other_value: gn('fOtherValue'), description: gv('fOtherDesc'), start_date: gv('fOtherStart'), end_date: gv('fOtherEnd'), ai_type: aiClassifyResult?.entry_type || '', ai_category: aiClassifyResult?.category || '', ai_notes: aiClassifyResult?.notes || '' }; computedValue = meta.other_value; startDate = meta.start_date; endDate = meta.end_date; break;
    }
    return { meta, name, startDate, endDate };
  }

  async function submitEntry() {
    if (!selCat) { showToast('Please select a category.', 'error'); return; }
    const { meta, name, startDate, endDate } = collectMeta();
    if (!name.trim()) { showToast('Name is required.', 'error'); return; }
    if (computedValue < 0) { showToast('Value cannot be negative.', 'error'); return; }
    const isLoanCat = LOAN_CATS.has(selCat);
    if (!computedValue && !isLoanCat && !['Other Asset', 'Other Liability'].includes(selCat)) { showToast('Please fill in the required value fields.', 'error'); return; }
    if (!computedValue && isLoanCat) { computedValue = readLoanComputedFromDOM(); if (!computedValue) { showToast('Please fill in the principal / loan amount.', 'error'); return; } }
    let finalCat = selCat;
    if ((selCat === 'Other Asset' || selCat === 'Other Liability') && aiClassifyResult) finalCat = aiClassifyResult.category || selCat;
    const btn = document.getElementById('btnSubmit'); btn.disabled = true; document.getElementById('btnSubmitTxt').textContent = editId ? 'Saving…' : 'Adding…';
    const fd = new FormData();
    fd.append('user_id', userId); fd.append('entry_type', selType); fd.append('category', finalCat); fd.append('name', name.trim());
    fd.append('current_value', computedValue); fd.append('raw_meta', JSON.stringify(meta)); fd.append('start_date', startDate || ''); fd.append('end_date', endDate || '');
    try {
      let res;
      if (editId) res = await fetch(`${API}/networth/update/${editId}`, { method: 'PUT', body: fd });
      else res = await fetch(`${API}/networth/add`, { method: 'POST', body: fd });
      let data; try { data = await res.json(); } catch (e) { data = {}; }
      if (!res.ok) { const ed = data.detail; let em = 'Server error'; if (typeof ed === 'string') em = ed; else if (Array.isArray(ed)) em = ed.map(e => e.msg || JSON.stringify(e)).join('; '); else if (ed) em = JSON.stringify(ed); throw new Error(em); }
      const prevNW = state.net_worth || 0;
      state = data; render(); closeModal();
      pushNWChangeNotif(prevNW, data.net_worth || 0, editId ? `Updated: ${name.trim()}` : `Added: ${name.trim()}`, editId ? 'update' : 'add');
      showToast(loanWillAddLiab ? 'Entry added ✓ + Loan added to Liabilities' : (editId ? 'Entry updated ✓' : 'Entry added ✓'), 'success');
    } catch (e) { showToast(e.message || 'Failed to save.', 'error'); }
    finally { btn.disabled = false; document.getElementById('btnSubmitTxt').textContent = editId ? 'Save Changes' : 'Add Entry'; }
  }

  async function deleteEntry(id) {
    if (!userId) return;
    if (!confirm('Delete this entry? Any attached loan liability will also be removed.')) return;
    try {
      const res = await fetch(`${API}/networth/delete/${id}?user_id=${userId}`, { method: 'DELETE' });
      let data; try { data = await res.json(); } catch (e) { data = {}; }
      if (!res.ok) { const ed = data.detail; let em = 'Delete failed'; if (typeof ed === 'string') em = ed; else if (Array.isArray(ed)) em = ed.map(e => e.msg || JSON.stringify(e)).join('; '); throw new Error(em); }
      const prevNW2 = state.net_worth || 0;
      state = data; render(); showToast('Entry deleted.', 'success');
      pushNWChangeNotif(prevNW2, data.net_worth || 0, 'Entry deleted', 'delete');
      dropRemindersOfDeleted([...(data.assets || []), ...(data.liabilities || [])]);
    } catch (e) { showToast(e.message || 'Delete failed.', 'error'); }
  }

  // The bell on Home shows what this device saved until the server has answered.
  function dropRemindersOfDeleted(entries) {
    const ids = new Set(entries.map(e => String(e.id)));
    try {
      const all = JSON.parse(localStorage.getItem('finace_notifs') || '[]');
      localStorage.setItem('finace_notifs', JSON.stringify(all.filter(n => n.itemId == null || String(n.userId) !== String(userId) || ids.has(String(n.itemId)))));
    } catch (_) {}
  }

  function showToast(msg, type = 'success') {
    if (typeof msg !== 'string') msg = JSON.stringify(msg);
    const t = document.createElement('div'); t.className = `toast toast-${type}`;
    t.innerHTML = (type === 'success' ? '✅' : '❌') + ' ' + msg;
    document.body.appendChild(t); setTimeout(() => t.remove(), 3400);
  }

  ['entryModal', 'listModal', 'detailModal'].forEach(id => {
    document.getElementById(id)?.addEventListener('click', function (e) { if (e.target === this) this.classList.remove('open'); });
  });
  document.addEventListener('keydown', e => {
    if (e.key === 'Escape') ['entryModal', 'listModal', 'detailModal'].forEach(id => document.getElementById(id)?.classList.remove('open'));
  });

  // ── NET WORTH CHANGE NOTIFICATIONS ──────────────────────────────────────
  // Pushes a nw_update notification to localStorage so Notifications.html picks it up.
  function pushNWChangeNotif(prevNW, newNW, label, action) {
    const diff = newNW - prevNW;
    if (Math.abs(diff) < 1) return; // no meaningful change
    try {
      const u = JSON.parse(localStorage.getItem('ft_user') || 'null');
      const NS = 'finace_notifs';
      const all = JSON.parse(localStorage.getItem(NS) || '[]');
      const now = new Date();
      const notif = {
        id: `nw_${Date.now()}`,
        userId: u ? u.id : null,
        type: 'nw_update',
        action,       // 'add' | 'update' | 'delete' | 'payment'
        label,
        prevNW,
        newNW,
        diff,
        isRead: false,
        status: 'info',
        createdAt: now.toISOString(),
        updatedAt: now.toISOString(),
      };
      all.push(notif);
      localStorage.setItem(NS, JSON.stringify(all));
      // bump unread badge
      const unreadNow = all.filter(n => !n.isRead && n.status !== 'paid' && n.status !== 'dismissed').length;
      localStorage.setItem('finace_notif_count', unreadNow);
    } catch(e) { console.warn('[NW notif]', e); }
  }

// What the page's data-on-* attributes may call.
FinaceActions.expose({
  closeDetailModal, closeListModal, closeModal, deleteEntry, goListPage, logout, openAddModal,
  openDetailModal, openEditModal, openListModal, radioSelect, renderListModal, runAiClassify,
  selectCat, setComputed, setComputedIfTyped, setEntryType, submitEntry, toggleLoanInterest,
  toggleLoanSection, toggleLoanStatus, updateBizCalc, updateEmiCalc, updateFdCalc, updateGoldCalc,
  updateInvCalc, updateLoanCalc, updateLoanPendingCalc, updateMortgageCalc, updateMortgageLiabCalc,
  updateVehicleCalc
});

/* The script of investment-detail.html. */
const DATA = {
  gold: {
    name: 'Gold', icon: '🪙', risk: 'Low', riskClass: 'risk-low',
    returnRange: 'About 8–12% a year over long periods', returnNote: 'Some years it falls 10% or more', lockIn: 'None', taxInfo: 'LTCG 12.5% after 24 months (ETFs: 12 months)',
    intro: 'Gold has been India\'s most cherished asset for centuries — both culturally and financially. It serves as a powerful hedge against inflation, currency depreciation, and economic uncertainty.',
    howItWorks: '• **Physical Gold** — Jewellery, coins, bars from banks/jewellers.\n• **Gold ETFs** — Traded on stock exchanges, backed by physical gold. Minimum 1 unit (~0.01g).\n• **Sovereign Gold Bonds (SGBs)** — Government bonds in grams that pay 2.5% a year. No new ones have been issued since early 2024; older ones can be bought from other investors on NSE and BSE.\n• **Digital Gold** — Buy fractional gold online via apps (Paytm, PhonePe, Google Pay).',
    advantages: ['Excellent hedge against inflation', 'High liquidity — easily convertible to cash', 'Gold ETFs need no locker and no making charges', 'No counterparty risk for physical gold', 'Culturally significant in India'],
    risks: ['No regular income from physical gold', 'Storage and security costs for physical gold', 'Gold ETFs have expense ratios', 'Price can be volatile in short term', 'Making charges on jewellery (10-25%)'],
    taxation: '• **Physical & digital gold**: held more than 24 months = long-term, taxed at 12.5% without indexation. Held for less = taxed at your income-tax slab rate.\n• **Gold ETFs**: long-term after 12 months, taxed at 12.5%; shorter holdings at slab rate.\n• **SGBs**: interest is taxed at slab rate. Since 1 April 2026 gains at maturity are tax-free only if you bought the bond when it was issued and kept it. Bonds bought on an exchange are taxed on the gain.',
    example: 'You buy a gold ETF for ₹1,00,000. If gold rises 50% over five years it is worth ₹1,50,000, which is about 8.4% a year. Jewellery bought for the same money starts 10–25% behind, because making charges do not come back when you sell.'
  },
  silver: {
    name: 'Silver', icon: '⬜', risk: 'Medium', riskClass: 'risk-med',
    returnRange: 'About 6–14% a year over long periods', returnNote: 'Swings much more than gold', lockIn: 'None', taxInfo: 'LTCG 12.5% after 24 months (ETFs: 12 months)',
    intro: 'Silver is a dual-purpose metal — it\'s both a precious metal and an industrial commodity used in electronics, solar panels, and medical equipment. This industrial demand makes silver more volatile than gold.',
    howItWorks: '• **Physical Silver** — Bars, coins, utensils from bullion dealers.\n• **Silver ETFs** — Recently launched in India (2022), traded on exchanges.\n• **Commodity Futures** — MCX silver contracts for experienced traders.\n• **Silver Mutual Funds** — Fund-of-funds investing in silver ETFs.',
    advantages: ['Lower entry price than gold', 'Strong industrial demand (electronics, solar)', 'Portfolio diversification benefits', 'Silver ETFs provide easy access', 'Tends to outperform gold in bull markets'],
    risks: ['Higher volatility than gold', 'Industrial demand fluctuates with economy', 'Storage is bulkier for physical silver', 'GST of 3% on physical silver', 'Less liquid than gold in India'],
    taxation: '• **Physical silver**: held more than 24 months = long-term, taxed at 12.5% without indexation; otherwise at your slab rate.\n• **Silver ETFs**: long-term after 12 months, taxed at 12.5%; shorter holdings at slab rate.',
    example: 'If silver doubles in four years, ₹1,00,000 becomes ₹2,00,000. If it then falls by 40%, which has happened before, you are left with ₹1,20,000. That is why silver is best kept to a small part of your savings.'
  },
  bitcoin: {
    name: 'Bitcoin', icon: '₿', risk: 'High', riskClass: 'risk-high',
    returnRange: 'No usual range', returnNote: 'Fell by more than 70% in 2018', lockIn: 'None', taxInfo: '30% flat tax on gains + 1% TDS',
    intro: 'Bitcoin is the world\'s first decentralized cryptocurrency, created in 2009. In India, it operates in a regulated environment with a flat 30% tax on gains. It\'s considered a high-risk, high-reward asset.',
    howItWorks: '• **Crypto Exchanges** — Buy/sell on WazirX, CoinDCX, ZebPay, CoinSwitch.\n• **P2P Trading** — Direct peer-to-peer transactions.\n• **Bitcoin SIP** — Some platforms allow recurring purchases.\n• **HODLing** — Long-term holding strategy.\n• **₹100 minimum** — Start with as little as ₹100 on most Indian exchanges.',
    advantages: ['Potentially very high returns', '24/7 market — trade anytime', 'Decentralized, no central authority', 'Limited supply (21 million cap)', 'Global acceptance growing rapidly'],
    risks: ['Extreme price volatility (50%+ swings)', '30% flat tax on ALL gains in India', '1% TDS on crypto transfers', 'No loss set-off against other income', 'Regulatory uncertainty in India', 'Cyber security and wallet risks'],
    taxation: '• **30% flat tax** on all crypto gains — no distinction between short-term and long-term.\n• **1% TDS** on transfers above ₹50,000/year for most individuals (₹10,000 for others).\n• **No deductions** allowed except cost of acquisition.\n• **Cannot offset losses** against other income or carry forward crypto losses.',
    example: 'You put in ₹10,000 and it grows to ₹30,000. The 30% tax on the ₹20,000 gain is ₹6,000 (plus 4% cess), so about ₹23,760 is left. If it falls to ₹4,000 instead, the ₹6,000 loss cannot be set off against any other income.'
  },
  'mutual-funds': {
    name: 'Mutual Funds', icon: '📊', risk: 'Medium', riskClass: 'risk-med',
    returnRange: 'Equity funds: about 8–15% a year over 10+ years', returnNote: 'Fell by a third or more in early 2020', lockIn: 'None (ELSS: 3yr)', taxInfo: 'Equity: LTCG 12.5% above ₹1.25L; STCG 20%',
    intro: 'Mutual Funds are professionally managed investment pools that collect money from various investors to invest in stocks, bonds, money market instruments, and other assets. SEBI regulates all mutual funds in India.',
    howItWorks: '• **Equity Funds** — Invest in stocks. Categories: Large-cap, Mid-cap, Small-cap, Multi-cap, Sectoral.\n• **Debt Funds** — Invest in bonds, T-bills, corporate deposits. Lower risk.\n• **Hybrid Funds** — Mix of equity and debt. Balanced advantage, aggressive hybrid.\n• **Index Funds** — Track market indices (Nifty 50, Sensex). Low expense ratio.\n• **ELSS** — Tax-saving equity funds with 3-year lock-in. Section 80C deduction.',
    advantages: ['Professional fund management', 'Diversification across stocks/bonds', 'Start with as low as ₹100 SIP', 'Highly regulated by SEBI', 'Wide variety of fund categories', 'Easy to track and manage online'],
    risks: ['Market risk — NAV fluctuates daily', 'No guaranteed returns', 'Exit loads may apply', 'Fund manager risk', 'Over-diversification can dilute returns'],
    taxation: '• **Equity Funds**: gains on units held more than 12 months are taxed at 12.5% above ₹1.25 lakh a year; shorter holdings at 20%.\n• **Debt Funds** (post Apr 2023): All gains taxed per income slab regardless of holding period.\n• **ELSS**: Same as equity funds + Section 80C benefit up to ₹1.5 lakh (old tax regime only).\n• **Dividends**: Taxed per income slab + 10% TDS if dividends exceed ₹10,000/year.',
    example: 'A monthly SIP of ₹5,000 in a Nifty 50 index fund for 10 years puts in ₹6 lakh. At a steady 12% a year it grows to about ₹11.6 lakh; at 8% it is about ₹9.2 lakh. Real markets are never steady.'
  },
  fd: {
    name: 'Fixed Deposit', icon: '🏦', risk: 'Low', riskClass: 'risk-low',
    returnRange: 'About 6–7.5% a year, fixed when you deposit', returnNote: 'Check your bank: rates change often', lockIn: 'Flexible (Tax-saver: 5yr)', taxInfo: 'Interest taxed per slab; TDS applies',
    intro: 'Fixed Deposits (FDs) are the most popular and safest investment option in India. You deposit a lump sum for a fixed tenure at a predetermined interest rate. Banks, post offices, and NBFCs offer FDs.',
    howItWorks: '• **Regular FDs** — Choose tenure (7 days to 10 years). Interest rate fixed at time of deposit.\n• **Tax-Saver FDs** — 5-year lock-in. Up to ₹1.5 lakh qualifies for Section 80C.\n• **Senior Citizen FDs** — 0.25-0.75% higher interest rate for those 60+.\n• **Cumulative vs Non-cumulative** — Cumulative: interest reinvested. Non-cumulative: periodic payouts.\n• **FD Ladder Strategy** — Spread deposits across different tenures for liquidity + returns.',
    advantages: ['Guaranteed, assured returns', 'Capital protection — zero market risk', 'Flexible tenures (7 days to 10 years)', 'Senior citizens get higher rates', 'Easy to open — online or at branch', 'Loan against FD available (up to 90%)'],
    risks: ['Returns may not beat inflation', 'Interest is fully taxable', 'Premature withdrawal penalty (0.5-1%)', 'TDS deducted if interest exceeds ₹50,000/year', 'Opportunity cost vs equity investments'],
    taxation: '• Interest earned is **fully taxable** at your income-tax slab rate.\n• **TDS**: banks deduct 10% TDS when interest exceeds ₹50,000 a year (₹1,00,000 for senior citizens).\n• **Tax-saver FD**: the deposit qualifies for the 80C deduction (up to ₹1.5 lakh, old tax regime only); the interest is still taxable.\n• Submit Form 15G/15H to avoid TDS if your total income is below the taxable limit.',
    example: '₹5,00,000 FD at 7% for 5 years (cumulative) = ₹7,01,276 at maturity. Interest earned: ₹2,01,276. If you\'re in 30% tax bracket, tax on interest = ~₹60,383. Effective post-tax return: ~5% per annum.'
  },
  insurance: {
    name: 'Insurance', icon: '🛡️', risk: 'Low', riskClass: 'risk-low',
    returnRange: 'Endowment plans: about 4–6% a year', returnNote: 'Term and health cover are protection, not an investment', lockIn: 'Policy term', taxInfo: '80C / 80D deductions (old regime only)',
    intro: 'Insurance is a financial safety net that protects you and your family against unforeseen events. In India, insurance is categorized into Life Insurance (LIC, private insurers) and General Insurance (health, motor, travel).',
    howItWorks: '• **Term Life Insurance** — Pure protection, no maturity benefit. Cheapest. ₹1 crore cover for ~₹10,000-15,000/year (age 25-30).\n• **Endowment Plans** — Savings + insurance. Returns 4-6%. Maturity benefit guaranteed.\n• **ULIPs** — Market-linked returns + insurance. 5-year lock-in. Flexible fund switching.\n• **Health Insurance** — Covers hospitalization, surgery, critical illness. Family floater plans available.\n• **Riders** — Add-ons like accidental death, critical illness, waiver of premium.',
    advantages: ['Financial protection for family', 'Tax benefits under 80C and 80D', 'Term plans are very affordable', 'Health insurance covers rising medical costs', 'Loan facility on endowment policies', 'Group insurance through employers'],
    risks: ['Endowment plans give low returns vs mutual funds', 'Complex policy terms and conditions', 'Claim rejection if non-disclosure', 'ULIPs have high initial charges', 'Over-insurance can strain budget'],
    taxation: '• **Section 80C**: Premium paid on life insurance (up to ₹1.5 lakh deduction).\n• **Section 80D**: Health insurance premium (₹25,000 self + ₹25,000 parents; ₹50,000 if senior citizen).\n• **Section 10(10D)**: Maturity proceeds are tax-free if premium <10% of sum assured.\n• **Term insurance**: Death benefit is completely tax-free for nominee.',
    example: 'A 25-year-old buying ₹1 crore term insurance for 30 years pays ~₹12,000/year. Total premium over 30 years: ₹3,60,000. Family gets ₹1 crore if anything happens — a 28x return on investment for pure protection.'
  },
  sip: {
    name: 'SIP (Systematic Investment Plan)', icon: '📈', risk: 'Medium', riskClass: 'risk-med',
    returnRange: 'Equity SIPs: about 8–15% a year over 10+ years', returnNote: 'Can be negative after 3 to 5 bad years', lockIn: 'None (ELSS: 3yr)', taxInfo: 'Same as mutual fund taxation',
    intro: 'SIP is a method of investing in mutual funds where you invest a fixed amount at regular intervals (usually monthly). It harnesses two powerful concepts: rupee cost averaging and the power of compounding.',
    howItWorks: '• **How it works**: You set a fixed amount (min ₹100-500) to be auto-debited monthly from your bank account.\n• **Rupee Cost Averaging**: When markets are down, you buy more units. When up, you buy fewer. This averages out your purchase cost.\n• **Step-up SIP**: Increase SIP amount annually (e.g., 10% every year) to accelerate wealth creation.\n• **Flexi SIP**: Vary amounts based on market conditions.\n• **SIP Top-up**: Add lump sum amounts on top of regular SIP.',
    advantages: ['Start with as low as ₹100/month', 'No need to time the market', 'Rupee cost averaging reduces risk', 'Compounding creates exponential growth', 'Fully flexible — pause, stop, increase anytime', 'Automated — set once and forget'],
    risks: ['Returns not guaranteed — market-linked', 'Long-term commitment needed for best results', 'Stopping SIP during market dips locks in losses', 'Over-diversification across too many SIPs', 'ELSS SIPs have 3-year lock-in per installment'],
    taxation: '• Same as mutual fund taxation based on fund type (equity/debt).\n• **Equity SIP**: Each installment has its own 1-year holding period for LTCG.\n• **ELSS SIP**: Each installment locked for 3 years from investment date.\n• **Step-up SIP**: Higher investments may increase tax liability on gains.',
    example: '₹10,000 a month for 20 years (you put in ₹24 lakh):\n• At 8% a year: about ₹59 lakh\n• At 12% a year: about ₹1 crore\n\nNobody can tell you in advance which one it will be, so plan with the lower figure.'
  },
  swp: {
    name: 'SWP (Systematic Withdrawal Plan)', icon: '💸', risk: 'Medium', riskClass: 'risk-med',
    returnRange: 'Depends on the fund: about 6–12% a year', returnNote: 'In bad years the withdrawals eat the corpus faster', lockIn: 'None', taxInfo: 'Gains taxed per fund type',
    intro: 'SWP is the opposite of SIP — instead of investing regularly, you withdraw a fixed amount from your mutual fund at regular intervals. It creates a steady income stream, making it ideal for retirees or anyone seeking passive income.',
    howItWorks: '• **How it works**: Invest a lump sum in a mutual fund, then set up regular withdrawals (monthly/quarterly).\n• **Corpus continues to grow**: The remaining amount stays invested and earns returns.\n• **Capital preservation**: If withdrawal rate < fund returns, your corpus grows even while withdrawing.\n• **Fund selection**: Typically done from balanced/hybrid or debt funds for stability.\n• **Tax efficiency**: Only the gain portion of each withdrawal is taxed, not the full amount.',
    advantages: ['Regular income stream — ideal for retirees', 'Tax-efficient vs FD interest', 'Remaining corpus keeps earning returns', 'Flexible — change withdrawal amount anytime', 'Better post-tax returns than traditional pensions', 'Capital can outlast you if managed well'],
    risks: ['If withdrawal rate > returns, corpus depletes', 'Market downturns can accelerate depletion', 'Requires careful planning of withdrawal rate', 'Not suitable for very short-term needs', 'Fund selection is critical'],
    taxation: '• Each withdrawal is split into capital (return of investment) and gain.\n• **Only the gain portion** is taxed, making SWP very tax-efficient.\n• **Equity funds**: gains held more than 12 months taxed at 12.5% above ₹1.25 lakh a year; shorter holdings at 20%.\n• **Debt funds**: All gains taxed per income slab (post Apr 2023).\n• Much more tax-efficient than FD interest which is fully taxable.',
    example: '₹50,00,000 in a balanced fund, taking out ₹30,000 a month.\n• If it earns a steady 10% a year, after 15 years you have taken out ₹54 lakh and about ₹89 lakh is left.\n• If it earns 6%, about ₹34 lakh is left.\n• A bad first few years can leave much less.'
  }
};

const TAX_NOTE = 'Tax rules as of FY 2026-27 (Budget 2024 rates). The Income-tax Act, 2025 renumbered sections from 1 April 2026 — confirm with a tax professional before filing.';
function loadPage() {
  const params = new URLSearchParams(window.location.search);
  const type = params.get('type');
  const d = DATA[type];
  if (!d) {
    document.getElementById('detail-content').innerHTML = '<p style="text-align:center;padding:60px;color:var(--text-muted)">Investment type not found. <a href="investment.html" style="color:var(--teal)">← Go back</a></p>';
    return;
  }

  document.title = d.name + ' — Finace';
  document.getElementById('page-title').textContent = d.name + ' Details';

  document.getElementById('detail-content').innerHTML = `
    <div class="detail-hero card">
      <div class="detail-hero-icon">${d.icon}</div>
      <div>
        <h1>${d.name}</h1>
        <p>${d.intro}</p>
      </div>
    </div>

    <div class="detail-info-strip">
      <div class="detail-info-box card"><div class="label">Past returns</div><div class="val" style="font-size:.85rem">${d.returnRange}</div><div class="label" style="margin-top:6px;text-transform:none;letter-spacing:0">${d.returnNote}. Past returns don't promise future ones.</div></div>
      <div class="detail-info-box card"><div class="label">Lock-in</div><div class="val">${d.lockIn}</div></div>
      <div class="detail-info-box card"><div class="label">Risk</div><div class="val"><span class="inv-risk ${d.riskClass}">${d.risk}</span></div></div>
      <div class="detail-info-box card"><div class="label">Tax Benefit</div><div class="val" style="font-size:.78rem">${d.taxInfo}</div></div>
    </div>

    <div class="detail-section card">
      <h2><span>⚙️</span> How It Works</h2>
      <div>${formatText(d.howItWorks)}</div>
    </div>

    <div class="detail-section card">
      <h2><span>✅</span> Advantages</h2>
      <ul>${d.advantages.map(a => '<li>' + a + '</li>').join('')}</ul>
    </div>

    <div class="detail-section card">
      <h2><span>⚠️</span> Risks & Considerations</h2>
      <ul>${d.risks.map(r => '<li>' + r + '</li>').join('')}</ul>
    </div>

    <div class="detail-section card">
      <h2><span>💰</span> Taxation Details</h2>
      <div>${formatText(d.taxation)}</div>
      <p style="margin-top:12px;color:var(--text-muted);font-size:.76rem;line-height:1.5">${TAX_NOTE}</p>
    </div>

    <div class="detail-section card">
      <h2><span>📌</span> Real-World Example</h2>
      <div class="example-box">
        <h4>Example Scenario</h4>
        <p>${formatText(d.example)}</p>
      </div>
    </div>`;
}

function formatText(t) {
  return t.replace(/\n/g, '<br>').replace(/\*\*(.*?)\*\*/g, '<strong>$1</strong>').replace(/• /g, '<br>• ');
}

function loadSession() {
  const user = window.finaceAuth.getUser();
  if (!user) return;
  document.getElementById('sb-av').textContent = user.initials || (user.fullName || user.name || 'U')[0].toUpperCase();
  document.getElementById('sb-uname').textContent = user.fullName || user.name || 'User';
  document.getElementById('sb-uemail').textContent = user.email || '—';
  document.getElementById('sb-logout-btn').style.display = '';
}

function doLogout() {
  window.finaceAuth.logout();
}

document.addEventListener('DOMContentLoaded', () => { loadSession(); loadPage(); });

// What the page's data-on-* attributes may call.
FinaceActions.expose({
  doLogout
});

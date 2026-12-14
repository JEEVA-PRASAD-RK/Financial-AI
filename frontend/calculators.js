/* The script of calculators.html. */
(function () {
  'use strict';
  const $ = id => document.getElementById(id);
  const num = id => { const v = parseFloat($(id).value); return isFinite(v) ? v : 0; };
  const radio = name => (document.querySelector('input[name="' + name + '"]:checked') || {}).value;
  const inr = n => '₹' + Math.round(Number(n) || 0).toLocaleString('en-IN');
  const box = (label, value) => '<div><small>' + label + '</small><b>' + value + '</b></div>';

  // Reducing balance: EMI = P·r·(1+r)^n / ((1+r)^n − 1), r = monthly rate.
  function emiReducing(p, yearly, n) {
    const r = yearly / 1200;
    return r ? p * r * Math.pow(1 + r, n) / (Math.pow(1 + r, n) - 1) : p / n;
  }
  // The reducing rate whose EMI equals a flat-rate EMI (bisection).
  function reducingRateFor(p, emi, n) {
    let lo = 0, hi = 200;
    for (let i = 0; i < 60; i++) { const mid = (lo + hi) / 2; if (emiReducing(p, mid, n) > emi) hi = mid; else lo = mid; }
    return (lo + hi) / 2;
  }
  function loan() {
    const p = num('cl-amt'), rate = num('cl-rate'), n = Math.round(num('cl-months'));
    if (!(p > 0 && n > 0 && rate >= 0)) { $('cl-out').innerHTML = ''; $('cl-tip').textContent = ''; return; }
    const flat = radio('cl-type') === 'flat';
    const interest = flat ? p * rate / 100 * n / 12 : emiReducing(p, rate, n) * n - p;
    const emi = (p + interest) / n;
    $('cl-out').innerHTML = box('Monthly EMI', inr(emi)) + box('Total interest', inr(interest)) + box('You pay in all', inr(p + interest));
    if (flat && rate > 0) {
      $('cl-tip').textContent = 'A ' + rate + '% flat rate costs the same as about ' + reducingRateFor(p, emi, n).toFixed(1) + '% on a reducing balance. Compare that number with bank offers.';
    } else if (rate > 0) {
      const flatInterest = p * rate / 100 * n / 12;
      $('cl-tip').textContent = 'If this were ' + rate + '% flat, you would pay ' + inr(flatInterest - interest) + ' more interest.';
    } else { $('cl-tip').textContent = ''; }
  }
  function left() {
    const p = num('ll-amt'), rate = num('ll-rate'), n = Math.round(num('ll-months')), paid = Math.min(Math.max(0, Math.round(num('ll-paid'))), n);
    if (!(p > 0 && n > 0 && rate >= 0)) { $('ll-out').innerHTML = ''; $('ll-tip').textContent = ''; return; }
    const r = rate / 1200, emi = emiReducing(p, rate, n);
    // Balance after k payments: P(1+r)^k − EMI·((1+r)^k − 1)/r
    const owed = r ? p * Math.pow(1 + r, paid) - emi * (Math.pow(1 + r, paid) - 1) / r : p - emi * paid;
    const paidInterest = emi * paid - (p - owed);
    const futureInterest = emi * (n - paid) - owed;
    $('ll-out').innerHTML = box('Still to pay (principal)', inr(Math.max(0, owed))) + box('EMIs left', String(n - paid)) +
      box('Interest paid so far', inr(paidInterest)) + box('Interest still to come', inr(Math.max(0, futureInterest)));
    $('ll-tip').textContent = paid < n
      ? 'Your EMI is ' + inr(emi) + '. ' + Math.round(100 * (p - owed) / p) + '% of the loan is repaid. Paying extra early on cuts the interest still to come the most.'
      : 'This loan is fully repaid.';
  }
  function fd() {
    const p = num('fd-amt'), rate = num('fd-rate'), years = num('fd-years'), m = parseInt($('fd-comp').value, 10);
    if (!(p > 0 && years > 0 && rate >= 0)) { $('fd-out').innerHTML = ''; return; }
    const value = m ? p * Math.pow(1 + rate / 100 / m, m * years) : p * (1 + rate / 100 * years);
    const yearlyYield = m ? (Math.pow(1 + rate / 100 / m, m) - 1) * 100 : rate;
    $('fd-out').innerHTML = box('At maturity', inr(value)) + box('Interest earned', inr(value - p)) + box('Effective yearly return', yearlyYield.toFixed(2) + '%');
  }
  function sip() {
    const a = num('sp-amt'), rate = num('sp-rate'), years = num('sp-years'), monthly = radio('sp-type') === 'sip';
    if (!(a > 0 && years > 0 && rate >= 0)) { $('sp-out').innerHTML = ''; return; }
    let invested, value;
    if (monthly) {
      const r = rate / 1200, n = Math.round(years * 12);
      invested = a * n;
      value = r ? a * ((Math.pow(1 + r, n) - 1) / r) * (1 + r) : invested;
    } else {
      invested = a; value = a * Math.pow(1 + rate / 100, years);
    }
    $('sp-out').innerHTML = box('You put in', inr(invested)) + box('Could grow to', inr(value)) + box('Gain', inr(value - invested));
  }
  const all = { 'c-loan': loan, 'c-left': left, 'c-fd': fd, 'c-sip': sip };
  document.addEventListener('DOMContentLoaded', () => {
    Object.keys(all).forEach(id => { $(id).addEventListener('input', all[id]); $(id).addEventListener('change', all[id]); $(id).addEventListener('submit', e => e.preventDefault()); all[id](); });
  });
})();

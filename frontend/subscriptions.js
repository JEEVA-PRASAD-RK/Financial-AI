/**
 * subscriptions.js — the lower half of "Bills & subscriptions" on the
 * Dashboard: what subscriptions cost in a year, prices that went up, and free
 * trials with the day they start to cost money (Finace reminds you before).
 */
(function () {
  'use strict';
  const API = window.FINACE_API_BASE;
  const box = document.getElementById('subs-body');
  const esc = v => String(v ?? '').replace(/[&<>"']/g, c => '&#' + c.charCodeAt(0) + ';');
  const inr = n => '₹' + Math.round(Number(n) || 0).toLocaleString('en-IN');
  const day = iso => new Date(iso + 'T00:00:00').toLocaleDateString('en-IN', { day: 'numeric', month: 'short' });
  const user = window.finaceAuth.getUser();

  async function call(path, method, body) {
    const res = await fetch(API + path, method ? { method, headers: { 'Content-Type': 'application/json' }, body: body ? JSON.stringify(body) : undefined } : undefined);
    const out = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(typeof out.detail === 'string' ? out.detail : 'Something went wrong. Please try again.');
    return out;
  }
  function trialWhen(t) {
    return t.days_left < 0 ? 'Ended ' + day(t.ends_on) : t.days_left === 0 ? 'Ends today' : t.days_left === 1 ? 'Ends tomorrow' : `Ends ${day(t.ends_on)}, ${t.days_left} days left`;
  }
  const row = (cls, title, text, button) => `<div class="sb-row ${cls}"><div><b>${title}</b><small>${text}</small></div>${button}</div>`;

  function render(d) {
    box.hidden = false;
    box.innerHTML = (d.subscriptions.length ? `<div class="sb-year"><span>Subscriptions cost you</span><b>${inr(d.per_year)} a year</b></div>` : '') +
      d.subscriptions.filter(s => s.price_up).map(s => row('up', `${esc(s.name)} costs more now`, `${inr(s.old_amount)} became ${inr(s.amount)}, ${inr(s.extra_per_year)} more a year`, '')).join('') +
      d.trials.map(t => row(t.days_left <= 3 ? 'soon' : '', `${esc(t.name)} free trial`, `${esc(trialWhen(t))}${t.price ? `, then ${inr(t.price)} a ${esc(t.cycle)}` : ''}`,
        `<button class="edit-btn" type="button" data-remove="${t.id}">${t.days_left < 0 ? 'Clear' : 'I cancelled it'}</button>`)).join('') +
      d.trial_hints.map(h => row('', `Is ${esc(h.name)} a free trial?`, `It took ${inr(h.amount)} on ${esc(day(h.date))}. Trials often start like that.`,
        `<button class="edit-btn" type="button" data-hint="${esc(h.name)}">Remind me</button>`)).join('') +
      `<details class="sb-add"><summary>Add a free trial</summary><form id="sb-form">
        <label>What is it?<input class="be-input" name="name" maxlength="60" required minlength="2" placeholder="Spotify" /></label>
        <label>Trial ends on<input class="be-input" name="ends_on" type="date" required min="${new Date().toLocaleDateString('en-CA')}" /></label>
        <label>Then costs (₹)<input class="be-input" name="price" type="number" min="0" step="1" inputmode="numeric" placeholder="119" /></label>
        <label>Every<select class="be-input" name="cycle"><option value="month">month</option><option value="year">year</option></select></label>
        <button class="upload-btn" type="submit">Remind me before it ends</button></form></details><p class="sr-msg" role="alert"></p>`;
  }
  async function change(run) {
    try { render(await run()); if (window.finaceHaptics) window.finaceHaptics.tap(); }
    catch (err) { box.querySelector('.sr-msg').textContent = err.message; }
  }
  box.addEventListener('click', event => {
    const b = event.target.closest('button');
    if (!b) return;
    if (b.dataset.remove) change(() => call('/subscriptions/trials/' + encodeURIComponent(b.dataset.remove), 'DELETE'));
    if (b.dataset.hint) {
      box.querySelector('.sb-add').open = true;
      const form = document.getElementById('sb-form');
      form.elements.name.value = b.dataset.hint;
      form.elements.ends_on.focus();
    }
  });
  box.addEventListener('submit', event => {
    event.preventDefault();
    const f = event.target.elements;
    change(() => call('/subscriptions/trials', 'POST', { name: f.name.value.trim(), ends_on: f.ends_on.value, price: Number(f.price.value) || 0, cycle: f.cycle.value }));
  });
  function load() { if (user && user.id != null) call('/subscriptions').then(render).catch(err => console.warn('Subscriptions:', err.message)); }
  window.addEventListener('finace:saved', load);
  load();
})();

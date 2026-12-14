/**
 * statement-read.js — reading a statement on the Dashboard.
 *
 *   finaceStatement.read(file, { password, columns, onProgress })
 *       sends the file, then asks how far the server is until it is read.
 *       Resolves to the result, or { locked: 'required' | 'wrong' } for a PDF
 *       that needs its password.
 *   finaceStatement.showCheck(result, { rows, onChange, onColumns })
 *       "24 rows read. Every balance matches your bank", the rows to look at,
 *       and "Fix the columns" (remembered for this bank's files).
 *   finaceStatement.hide()
 */
(function () {
  'use strict';
  const API = window.FINACE_API_BASE;
  const $ = id => document.getElementById(id);
  const esc = v => String(v ?? '').replace(/[&<>"']/g, c => '&#' + c.charCodeAt(0) + ';');
  const day = iso => { const d = new Date(iso + 'T00:00:00'); return isNaN(d) ? iso : d.toLocaleDateString('en-IN', { day: 'numeric', month: 'short' }); };
  const pause = ms => new Promise(done => setTimeout(done, ms));
  const PARTS = [['', 'Not needed'], ['date', 'Date'], ['desc', 'Details'], ['debit', 'Money out'], ['credit', 'Money in'],
    ['amount', 'Amount'], ['drcr', 'Dr or Cr'], ['balance', 'Balance']];

  async function answer(res) {
    const out = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(typeof out.detail === 'string' ? out.detail : `The server answered with an error (${res.status}).`);
    return out;
  }

  async function read(file, { password = '', columns = null, onProgress = () => {} } = {}) {
    const form = new FormData();
    form.append('file', file);
    if (password) form.append('password', password);
    if (columns) form.append('columns', JSON.stringify(columns));
    const res = await fetch(`${API}/statement/read`, { method: 'POST', body: form });
    const locked = res.headers.get('X-Pdf-Password');
    if (locked) return { locked };
    let job = await answer(res), misses = 0;
    while (job.state === 'reading') {
      onProgress(job);
      await pause(900);
      try { job = await answer(await fetch(`${API}/statement/read/${job.id}`)); misses = 0; }
      catch (err) { if (err.message !== 'Failed to fetch' || ++misses > 5) throw err; } // one lost answer is no reason to stop
    }
    if (job.state === 'failed') throw new Error(job.detail || "That statement couldn't be read.");
    return { ...job.result, detail: job.detail };
  }

  /* ── The check ─────────────────────────────────────── */
  const LOOK = { matched: ['good', 'Checked'], check: ['warn', 'Please check'], unknown: ['', 'Not checked'] };
  function hide() { $('pp-check').hidden = true; $('pp-check').replaceChildren(); }

  function showCheck(result, { rows, onChange, onColumns }) {
    const box = $('pp-check'), trust = result.trust, layout = result.layout;
    box.hidden = !trust && !layout;
    if (box.hidden) return;
    const [tone, title] = LOOK[trust ? trust.status : 'check'];
    const doubtful = ((trust && trust.doubtful) || []).filter(d => rows[d.index]);
    box.innerHTML = (trust ? `<div class="sr-trust ${tone}"><b>${title}</b><span>${esc(trust.message)}</span>${result.bank ? `<small>${esc(result.bank)}</small>` : ''}</div>` : '') +
      (doubtful.length ? `<ul class="sr-doubt">${doubtful.map(d => {
        const t = rows[d.index];
        return `<li data-row="${d.index}"><div><b>${esc(t.desc || 'No description')}</b><small>${esc(day(t.date))} · ${esc(d.reason)}</small></div>
          <label>${t.amount < 0 ? 'Money out' : 'Money in'} (₹)<input class="be-input" type="number" min="0" step="0.01" inputmode="decimal" value="${esc(t.raw_amount)}" /></label>
          <button type="button" class="edit-btn" data-drop>Remove</button></li>`;
      }).join('')}</ul>` : '') + (layout && layout.rows && layout.rows.length ? columnsHtml(layout, !trust) : '');

    const kept = () => rows.filter(r => !r.dropped);
    box.oninput = event => {
      const li = event.target.closest('li[data-row]');
      if (!li) return;
      const t = rows[li.dataset.row], value = Math.round(Number(event.target.value) * 100) / 100;
      if (!(value > 0)) return;
      t.raw_amount = value;
      t.amount = t.amount < 0 ? -value : value;
      onChange(kept());
    };
    box.onclick = event => {
      const drop = event.target.closest('[data-drop]'), again = event.target.closest('[data-again]');
      if (drop) {
        const li = drop.closest('li'), t = rows[li.dataset.row];
        t.dropped = !t.dropped;
        li.classList.toggle('gone', t.dropped);
        drop.textContent = t.dropped ? 'Put back' : 'Remove';
        li.querySelector('input').disabled = t.dropped;
        onChange(kept());
      }
      if (again) {
        const columns = { signature: layout.signature }, picks = [];
        box.querySelectorAll('select[data-col]').forEach(s => { if (s.value) { columns[s.value] = Number(s.dataset.col); picks.push(s.value); } });
        const problem = columns.date === undefined || columns.desc === undefined ? 'Choose which column is the date and which has the details.'
          : columns.debit === undefined && columns.credit === undefined && columns.amount === undefined ? 'Choose the column with the money.'
          : new Set(picks).size !== picks.length ? 'Each choice can be used once.' : '';
        box.querySelector('.sr-msg').textContent = problem;
        if (!problem) onColumns(columns);
      }
    };
  }

  function columnsHtml(layout, open) {
    const at = {};
    Object.entries(layout.columns || {}).forEach(([part, i]) => { if (i >= 0) at[i] = part; });
    const width = Math.max(layout.header.length, ...layout.rows.map(r => r.length));
    const cells = [...Array(width).keys()];
    const options = i => PARTS.map(([v, l]) => `<option value="${v}"${(at[i] || '') === v ? ' selected' : ''}>${l}</option>`).join('');
    return `<details class="sr-cols"${open ? ' open' : ''}><summary>${open ? 'Show Finace what each column is' : 'Something in the wrong column?'}</summary>
      <p>${layout.remembered ? 'These are the columns you chose last time for this bank.' : 'Choose once. Finace remembers it for the next file from this bank.'}</p>
      <div class="sr-table"><table><thead><tr>${cells.map(i => `<th><select class="be-input" data-col="${i}" aria-label="Column ${i + 1}">${options(i)}</select></th>`).join('')}</tr>
      <tr>${cells.map(i => `<th>${esc(layout.header[i] || '')}</th>`).join('')}</tr></thead>
      <tbody>${layout.rows.slice(0, 4).map(r => `<tr>${cells.map(i => `<td>${esc(r[i] || '')}</td>`).join('')}</tr>`).join('')}</tbody></table></div>
      <p class="sr-msg" role="alert"></p><button type="button" class="edit-btn" data-again>Read again with these columns</button></details>`;
  }

  window.finaceStatement = { read, showCheck, hide };
})();

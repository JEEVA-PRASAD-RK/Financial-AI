/* The script of wrapped.html. */
(function () {
  'use strict';
  const API = window.FINACE_API_BASE;
  const $ = id => document.getElementById(id);
  const W = 1080, H = 1350;
  let wrap = null, E, ui, esc;

  function toast(icon, text) {
    $('toast-icon').textContent = icon; $('toast-text').textContent = text;
    $('toast').classList.add('show'); clearTimeout(toast.t); toast.t = setTimeout(() => $('toast').classList.remove('show'), 2800);
  }

  function roundRect(ctx, x, y, w, h, r) {
    ctx.beginPath(); ctx.moveTo(x + r, y); ctx.arcTo(x + w, y, x + w, y + h, r); ctx.arcTo(x + w, y + h, x, y + h, r);
    ctx.arcTo(x, y + h, x, y, r); ctx.arcTo(x, y, x + w, y, r); ctx.closePath();
  }
  function wrapText(ctx, text, x, y, maxWidth, lineHeight) {
    const words = String(text).split(' '); let line = '', lines = [];
    words.forEach(w => { const test = line ? line + ' ' + w : w; if (ctx.measureText(test).width > maxWidth && line) { lines.push(line); line = w; } else line = test; });
    lines.push(line);
    lines.slice(0, 2).forEach((l, i) => ctx.fillText(l, x, y + i * lineHeight));
  }

  // The share image: percentages and counts only, never rupee amounts.
  function draw(canvas, w) {
    const ctx = canvas.getContext('2d');
    canvas.width = W; canvas.height = H;
    const bg = ctx.createLinearGradient(0, 0, W, H);
    bg.addColorStop(0, '#0E0C24'); bg.addColorStop(.55, '#231C66'); bg.addColorStop(1, '#4F3FD6');
    ctx.fillStyle = bg; ctx.fillRect(0, 0, W, H);
    [[880, 200, 420, 'rgba(169,166,255,.35)'], [140, 1180, 380, 'rgba(233,182,92,.22)'], [960, 1150, 300, 'rgba(95,196,154,.18)']].forEach(([x, y, r, c]) => {
      const g = ctx.createRadialGradient(x, y, 0, x, y, r); g.addColorStop(0, c); g.addColorStop(1, 'rgba(0,0,0,0)');
      ctx.fillStyle = g; ctx.fillRect(0, 0, W, H);
    });
    ctx.fillStyle = 'rgba(255,255,255,.06)';
    for (let i = 0; i < 26; i++) ctx.fillRect(80 + i * 36, 0, 1, H);

    ctx.fillStyle = 'rgba(255,255,255,.72)'; ctx.font = '600 30px Outfit, sans-serif';
    ctx.fillText('FINACE WRAPPED', 80, 130);
    ctx.fillStyle = '#FFFFFF'; ctx.font = '700 92px Outfit, sans-serif';
    ctx.fillText(w.label.split(' ')[0], 80, 240);
    ctx.fillStyle = 'rgba(255,255,255,.55)'; ctx.font = '600 92px Outfit, sans-serif';
    ctx.fillText(w.label.split(' ')[1] || '', 80 + ctx.measureText(w.label.split(' ')[0] + ' ').width + 0, 240);
    ctx.fillStyle = '#C9C7FF'; ctx.font = '500 40px Outfit, sans-serif';
    ctx.fillText((w.name ? w.name + "'s month: " : 'My month: ') + w.headline.toLowerCase(), 80, 312);

    const stats = w.stats.length ? w.stats : [{ big: '1', text: 'month of tracking' }];
    const cols = 2, gap = 28, tileW = (W - 160 - gap) / cols, tileH = 330, top = 380;
    stats.slice(0, 4).forEach((s, i) => {
      const x = 80 + (i % cols) * (tileW + gap), y = top + Math.floor(i / cols) * (tileH + gap);
      roundRect(ctx, x, y, tileW, tileH, 36);
      ctx.fillStyle = 'rgba(255,255,255,.09)'; ctx.fill();
      ctx.strokeStyle = 'rgba(255,255,255,.16)'; ctx.lineWidth = 2; ctx.stroke();
      const g = ctx.createLinearGradient(x, y, x + tileW, y + tileH); g.addColorStop(0, '#FFFFFF'); g.addColorStop(1, '#BAB8FF');
      ctx.fillStyle = g; ctx.font = '700 128px "Space Grotesk", sans-serif';
      ctx.fillText(s.big, x + 40, y + 160);
      ctx.fillStyle = 'rgba(255,255,255,.82)'; ctx.font = '500 38px Outfit, sans-serif';
      wrapText(ctx, s.text, x + 40, y + 232, tileW - 80, 46);
    });

    const fy = H - 150;
    roundRect(ctx, 80, fy, W - 160, 96, 48);
    ctx.fillStyle = 'rgba(255,255,255,.95)'; ctx.fill();
    ctx.fillStyle = '#1B1A3A'; ctx.font = '600 34px Outfit, sans-serif';
    ctx.fillText('Track yours on Finace', 128, fy + 60);
    ctx.fillStyle = '#4F46E5'; ctx.font = '700 34px "Space Grotesk", sans-serif';
    const code = 'Code ' + w.invite_code; ctx.fillText(code, W - 128 - ctx.measureText(code).width, fy + 60);
  }

  function shareText(w) {
    const best = w.stats[0];
    return `My ${w.label} on Finace: ${best ? best.big + ' ' + best.text : 'tracking my money'}. Join me and we both get a streak freeze:`;
  }

  async function shareImage() {
    const canvas = $('wr-canvas');
    const blob = await new Promise(r => canvas.toBlob(r, 'image/png'));
    const file = new File([blob], `finace-wrapped-${wrap.month}.png`, { type: 'image/png' });
    const link = E.inviteLink(wrap.invite_code);
    if (navigator.canShare && navigator.canShare({ files: [file] })) {
      try { await navigator.share({ files: [file], title: 'My Finace Wrapped', text: shareText(wrap) + ' ' + link }); } catch (_) {}
      return;
    }
    download(blob);
    try { await navigator.clipboard.writeText(shareText(wrap) + ' ' + link); } catch (_) {}
    toast('📸', 'Image saved and caption copied. Post it on Instagram or WhatsApp.');
  }
  function download(blob) {
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob); a.download = `finace-wrapped-${wrap.month}.png`;
    document.body.appendChild(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(a.href), 1500);
  }

  function render() {
    const link = E.inviteLink(wrap.invite_code);
    $('wr-content').innerHTML = `
      <div class="wr-layout">
        <div class="wr-canvas-wrap"><canvas id="wr-canvas" width="${W}" height="${H}" role="img" aria-label="Finace Wrapped image for ${esc(wrap.label)}"></canvas></div>
        <div class="wr-panel card">
          <h2>${esc(wrap.label)}, wrapped</h2>
          <p>Your month in a picture. It shows percentages and counts only, never amounts, so it is safe to post.</p>
          <div class="wr-row"><label for="wr-month" class="wr-note">Month</label>
            <select class="wr-select" id="wr-month">${wrap.months.slice().reverse().map(m => `<option value="${m}"${m === wrap.month ? ' selected' : ''}>${new Date(m + '-01T00:00:00').toLocaleDateString('en-IN', { month: 'long', year: 'numeric' })}</option>`).join('')}</select></div>
          <ul class="wr-list">${wrap.stats.map(s => `<li><b>${esc(s.big)}</b>${esc(s.text)}</li>`).join('') || '<li>Add more statement data for a fuller Wrapped.</li>'}</ul>
          <div class="wr-row">
            <button class="upload-btn" type="button" id="wr-share">Share image</button>
            <button class="edit-btn" type="button" id="wr-download">Download</button>
            <a class="edit-btn" target="_blank" rel="noopener" href="https://wa.me/?text=${encodeURIComponent(shareText(wrap) + ' ' + link)}">WhatsApp</a>
          </div>
          <p class="wr-note">Your invite link is included. Friends who join with it start with a savings challenge, and you both get a ❄️ streak freeze.</p>
        </div>
      </div>`;
    (document.fonts ? document.fonts.ready : Promise.resolve()).then(() => draw($('wr-canvas'), wrap));
    $('wr-share').addEventListener('click', () => shareImage().catch(err => toast('⚠️', err.message)));
    $('wr-download').addEventListener('click', () => $('wr-canvas').toBlob(download, 'image/png'));
    $('wr-month').addEventListener('change', e => load(e.target.value));
  }

  async function load(month) {
    const res = await fetch(API + '/wrapped' + (month ? '?month=' + encodeURIComponent(month) : ''));
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'Could not build your Wrapped.');
    if (!data.available) {
      $('wr-content').innerHTML = `<div class="card">${ui.emptyState('chart', 'Nothing to wrap yet', 'Add a bank statement on the <a href="dashboard.html">Dashboard</a>. At the end of each month your Wrapped is ready to share.')}</div>`;
      return;
    }
    wrap = data; render();
  }

  document.addEventListener('DOMContentLoaded', () => {
    E = window.finaceEngage; ui = window.finaceUI; esc = ui.escapeHtml;
    const user = window.finaceAuth.getUser();
    if (!user || user.id == null) {
      ui.showGuestBanner('Sign in to see and share your monthly Wrapped.');
      $('wr-content').innerHTML = `<div class="card">${ui.emptyState('chart', 'Finace Wrapped', '<a href="auth.html">Sign in</a> to get your month as a shareable picture.')}</div>`;
      return;
    }
    load().catch(err => { $('wr-content').innerHTML = `<div class="card">${ui.emptyState('chart', "Can't load your Wrapped", esc(err.message))}</div>`; });
  });
})();

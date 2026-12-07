/*! Finace – finance-themed animated canvas background
 *  Adapted from the supplied teammate implementation for auth.html palettes.
 *  Usage: <script src="finace-bg.js"></script> before </body>
 *  Theme: follows the existing data-theme controller and legacy storage/channel keys.
 */
(function () {
  'use strict';
  if (window.__finaceBg) return;
  window.__finaceBg = true;

  var PAL = {
    dark:  { bg: '#090D13', fg: '226,232,240' },
    light: { bg: '#D5DAE1', fg: '71,85,105' }
  };
  var theme = 'dark', fg = PAL.dark.fg;
  function readTheme() {
    var t = document.documentElement.getAttribute('data-theme');
    try { t = t || localStorage.getItem('finace_theme'); } catch (e) {}
    if (!t) t = matchMedia('(prefers-color-scheme: light)').matches ? 'light' : 'dark';
    return t === 'light' ? 'light' : 'dark';
  }
  function applyTheme(t) {
    theme = t === 'light' ? 'light' : 'dark';
    fg = PAL[theme].fg;
    document.documentElement.style.setProperty('--fb-bg', PAL[theme].bg);
  }

  var st = document.createElement('style');
  st.textContent =
    'html{background:var(--fb-bg,#090D13)}' +
    '#finace-bg{position:fixed;inset:0;width:100%;height:100%;z-index:-1;pointer-events:none}';
  document.head.appendChild(st);

  var cv = document.createElement('canvas');
  cv.id = 'finace-bg';
  cv.setAttribute('aria-hidden', 'true');
  document.body.prepend(cv);
  var ctx = cv.getContext('2d'), W = 0, H = 0, dpr = 1;
  if (!ctx) { cv.remove(); return; }

  var rnd = Math.random;
  function Line(o) {
    this.o = o; this.pts = []; this.off = 0; this.v = 0;
    for (var i = 0, n = Math.ceil(2600 / o.step) + 4; i < n; i++) this.push();
  }
  Line.prototype.push = function () {
    var o = this.o;
    this.v = this.v * 0.992 + (rnd() - 0.5) * o.vol + o.drift;
    this.v = Math.max(-1, Math.min(1, this.v));
    this.pts.push(this.v);
  };
  Line.prototype.draw = function () {
    var o = this.o, top = H * o.top, h = H * o.h, base = top + h / 2;
    this.off += o.speed;
    while (this.off >= o.step) { this.off -= o.step; this.pts.shift(); this.push(); }
    var n = Math.ceil(W / o.step) + 2, i, x, y;
    ctx.beginPath();
    for (i = 0; i < n; i++) {
      x = i * o.step - this.off; y = base - this.pts[i] * h / 2;
      i ? ctx.lineTo(x, y) : ctx.moveTo(x, y);
    }
    ctx.strokeStyle = 'rgba(' + fg + ',' + o.alpha + ')';
    ctx.lineWidth = o.lw; ctx.lineJoin = 'round'; ctx.stroke();
    if (o.fill) {
      ctx.lineTo(x, top + h); ctx.lineTo(-this.off, top + h); ctx.closePath();
      var g = ctx.createLinearGradient(0, top, 0, top + h);
      g.addColorStop(0, 'rgba(' + fg + ',' + o.fill + ')');
      g.addColorStop(1, 'rgba(' + fg + ',0)');
      ctx.fillStyle = g; ctx.fill();
    }
    if (o.dot) { // pulsing live marker on the right
      var k = n - 6; x = k * o.step - this.off; y = base - this.pts[k] * h / 2;
      var p = (performance.now() % 1800) / 1800;
      ctx.beginPath(); ctx.arc(x, y, 4 + p * 16, 0, 6.283);
      ctx.strokeStyle = 'rgba(' + fg + ',' + (0.35 * (1 - p)) + ')'; ctx.lineWidth = 1; ctx.stroke();
      ctx.beginPath(); ctx.arc(x, y, 3.5, 0, 6.283);
      ctx.fillStyle = 'rgba(' + fg + ',.95)'; ctx.fill();
    }
  };

  var lines = [
    new Line({ step: 10, vol: 0.16, drift: 0.006, top: 0.08, h: 0.46, speed: 0.55, alpha: 0.85, lw: 1.8, fill: 0.16, dot: true }),
    new Line({ step: 14, vol: 0.22, drift: 0.003, top: 0.16, h: 0.5,  speed: 0.3,  alpha: 0.22, lw: 1.2, fill: 0.05 }),
    new Line({ step: 18, vol: 0.26, drift: 0.000, top: 0.3,  h: 0.5,  speed: 0.18, alpha: 0.12, lw: 1 })
  ];

  // Candlesticks: filled = up, hollow = down
  var CW = 12, candles = [], coff = 0, last = 0;
  function newCandle() {
    var o = last, c = o + (rnd() - 0.46) * 0.5;
    c = Math.max(-1, Math.min(1, c));
    var hi = Math.max(o, c) + rnd() * 0.22, lo = Math.min(o, c) - rnd() * 0.22;
    last = c; return { o: o, c: c, h: hi, l: lo };
  }
  for (var i = 0; i < 160; i++) candles.push(newCandle());
  function drawCandles() {
    coff += 0.35;
    while (coff >= CW) { coff -= CW; candles.shift(); candles.push(newCandle()); }
    var top = H * 0.6, h = H * 0.26, mid = top + h / 2, s = h / 2.6, n = Math.ceil(W / CW) + 2;
    for (var i = 0; i < n; i++) {
      var d = candles[i], x = i * CW - coff + CW / 2, up = d.c >= d.o;
      var yo = mid - d.o * s, yc = mid - d.c * s;
      ctx.strokeStyle = 'rgba(' + fg + ',.3)'; ctx.lineWidth = 1;
      ctx.beginPath(); ctx.moveTo(x, mid - d.h * s); ctx.lineTo(x, mid - d.l * s); ctx.stroke();
      var by = Math.min(yo, yc), bh = Math.max(2, Math.abs(yo - yc));
      if (up) { ctx.fillStyle = 'rgba(' + fg + ',.28)'; ctx.fillRect(x - 3.5, by, 7, bh); }
      else { ctx.strokeRect(x - 3.5, by, 7, bh); }
    }
  }

  var goff = 0;
  function drawGrid() {
    goff = (goff + 0.25) % 80;
    ctx.strokeStyle = 'rgba(' + fg + ',.055)'; ctx.lineWidth = 1; ctx.beginPath();
    for (var x = -goff; x < W; x += 80) { ctx.moveTo(x, 0); ctx.lineTo(x, H); }
    for (var y = 40; y < H; y += 80) { ctx.moveTo(0, y); ctx.lineTo(W, y); }
    ctx.stroke();
  }

  var TICK = ['NIFTY 50 \u25B2 0.82%', 'SENSEX \u25B2 0.64%', 'GOLD 22K \u25B2 0.31%', 'SILVER \u25BC 0.12%',
    'USD/INR \u25BC 0.05%', 'BANKNIFTY \u25B2 1.10%', 'SAVINGS RATE \u25B2', 'NET WORTH \u25B2', 'BUDGET ON TRACK'];
  var tx = 0, tw = 0;
  function drawTicker() {
    ctx.font = '500 12px Outfit, system-ui, sans-serif'; ctx.textBaseline = 'middle';
    if (!tw) { TICK.forEach(function (t) { tw += ctx.measureText(t).width + 56; }); }
    tx = (tx + 0.5) % tw;
    ctx.fillStyle = 'rgba(' + fg + ',.38)';
    for (var rep = -1; rep * tw - tx < W; rep++) {
      var x = rep * tw - tx;
      TICK.forEach(function (t) { ctx.fillText(t, x, H - 22); x += ctx.measureText(t).width + 56; });
    }
    ctx.fillStyle = 'rgba(' + fg + ',.08)'; ctx.fillRect(0, H - 42, W, 1);
  }

  function vignette() { // keeps the left-hand headline readable
    var g = ctx.createLinearGradient(0, 0, W * 0.55, 0);
    var bg = PAL[theme].bg;
    g.addColorStop(0, bg + 'dd'); g.addColorStop(1, bg + '00');
    ctx.fillStyle = g; ctx.fillRect(0, 0, W * 0.55, H);
  }

  function frame() {
    ctx.clearRect(0, 0, W, H);
    drawGrid(); lines[2].draw(); lines[1].draw(); drawCandles(); lines[0].draw(); drawTicker(); vignette();
  }

  var motionPreference = matchMedia('(prefers-reduced-motion: reduce)');
  var still = motionPreference.matches, animationFrame = 0;
  // Phones: half the frame rate and 1x pixels, so the sign-in page stays light.
  var lowPower = matchMedia('(max-width: 640px), (pointer: coarse)').matches;
  var minGap = lowPower ? 1000 / 30 : 0, lastDraw = 0;
  function loop(now) {
    animationFrame = 0;
    if (document.hidden) return; // resumed by visibilitychange
    if (!minGap || !now || now - lastDraw >= minGap) { lastDraw = now || 0; frame(); }
    if (!still) animationFrame = requestAnimationFrame(loop);
  }
  document.addEventListener('visibilitychange', function () {
    if (!document.hidden && !still && !animationFrame) loop();
  });
  function updateMotionPreference(event) {
    still = event.matches;
    if (still) {
      if (animationFrame) cancelAnimationFrame(animationFrame);
      animationFrame = 0;
      frame();
    } else if (!animationFrame) loop();
  }
  function resize() {
    dpr = lowPower ? 1 : Math.min(window.devicePixelRatio || 1, 2);
    W = innerWidth; H = innerHeight;
    cv.width = W * dpr; cv.height = H * dpr; ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    if (still) frame();
  }

  applyTheme(readTheme());
  new MutationObserver(function () { applyTheme(readTheme()); if (still) frame(); })
    .observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme'] });
  try {
    new BroadcastChannel('finace_theme_sync').onmessage = function (e) {
      applyTheme(e.data && e.data.theme ? e.data.theme : readTheme()); if (still) frame();
    };
  } catch (e) {}
  addEventListener('resize', resize);
  if (motionPreference.addEventListener) motionPreference.addEventListener('change', updateMotionPreference);
  else motionPreference.addListener(updateMotionPreference);
  resize(); loop();
})();

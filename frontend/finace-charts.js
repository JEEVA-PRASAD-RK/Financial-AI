/**
 * finace-charts.js — two small, dependency-free SVG charts that use the
 * app's theme tokens (so they follow light/dark automatically).
 *
 *   finaceCharts.bars(el, rows, opts)   rows: [{ label, value, tip }]
 *   finaceCharts.line(el, points, opts) points: [{ label, value, tip }]
 *
 * Single series only: the card title names the series, so there is no
 * legend. Each chart has a hover/focus tooltip and a visually hidden table
 * for screen readers.
 */
(function () {
  'use strict';
  var NS = 'http://www.w3.org/2000/svg';
  var STYLE_ID = 'finace-charts-style';

  function injectStyle() {
    if (document.getElementById(STYLE_ID)) return;
    var css = [
      '.fc-wrap{position:relative;width:100%}',
      '.fc-svg{display:block;width:100%;height:auto;overflow:visible}',
      '.fc-grid{stroke:var(--border);stroke-width:1}',
      '.fc-axis{fill:var(--tx-muted);font:500 10.5px "Space Grotesk",sans-serif}',
      '.fc-bar{fill:var(--teal);opacity:.82;transition:opacity .15s ease}',
      '.fc-bar.is-active{opacity:1}',
      '.fc-hit{fill:transparent;cursor:default;outline:none}',
      '.fc-line{fill:none;stroke:var(--teal);stroke-width:2;stroke-linejoin:round;stroke-linecap:round}',
      '.fc-area{fill:var(--teal);opacity:.08}',
      '.fc-dot{fill:var(--teal);stroke:var(--bg-card,#11151C);stroke-width:2}',
      '.fc-cross{stroke:var(--tx-muted);stroke-width:1;stroke-dasharray:3 3}',
      '.fc-tip{position:absolute;z-index:5;min-width:120px;padding:8px 10px;border:1px solid var(--border2);border-radius:10px;',
      'background:var(--bg-card2,#161B24);box-shadow:var(--sh-hover);color:var(--tx-pri);font-size:.72rem;line-height:1.45;',
      'pointer-events:none;opacity:0;transform:translate(-50%,calc(-100% - 10px));transition:opacity .12s ease;white-space:nowrap}',
      '.fc-tip.show{opacity:1}',
      '.fc-tip b{display:block;margin-bottom:2px;color:var(--tx-sec);font-weight:600}',
      '.fc-sr{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap}',
      '.fc-empty{padding:28px 12px;color:var(--tx-sec);font-size:.78rem;text-align:center}'
    ].join('');
    var style = document.createElement('style');
    style.id = STYLE_ID;
    style.textContent = css;
    document.head.appendChild(style);
  }

  function el(name, attrs, parent) {
    var node = document.createElementNS(NS, name);
    Object.keys(attrs || {}).forEach(function (k) { node.setAttribute(k, attrs[k]); });
    if (parent) parent.appendChild(node);
    return node;
  }

  function compact(n) {
    var a = Math.abs(n), sign = n < 0 ? '−' : '';
    if (a >= 1e7) return sign + '₹' + (a / 1e7).toFixed(a >= 1e8 ? 0 : 1).replace(/\.0$/, '') + 'Cr';
    if (a >= 1e5) return sign + '₹' + (a / 1e5).toFixed(a >= 1e6 ? 0 : 1).replace(/\.0$/, '') + 'L';
    if (a >= 1e3) return sign + '₹' + (a / 1e3).toFixed(a >= 1e4 ? 0 : 1).replace(/\.0$/, '') + 'k';
    return sign + '₹' + Math.round(a);
  }

  // 4 "nice" gridline values spanning [min, max].
  function ticks(min, max, whole) {
    if (max === min) { max = min + 1; }
    var span = max - min, raw = span / 4;
    if (whole) raw = Math.max(1, raw);  // counts: no 0.5 of a person
    var mag = Math.pow(10, Math.floor(Math.log10(raw)));
    var step = [1, 2, 2.5, 5, 10].map(function (m) { return m * mag; }).find(function (s) { return s >= raw; });
    var lo = Math.floor(min / step) * step, out = [];
    for (var v = lo; v <= max + step * 0.001; v += step) out.push(+v.toFixed(6));
    if (out[out.length - 1] < max) out.push(out[out.length - 1] + step);
    return out;
  }

  function frame(container, rows, opts) {
    injectStyle();
    container.innerHTML = '';
    if (!rows || !rows.length) {
      container.innerHTML = '<div class="fc-empty">' + (opts.empty || 'No data yet.') + '</div>';
      return null;
    }
    var wrap = document.createElement('div');
    wrap.className = 'fc-wrap';
    container.appendChild(wrap);
    var width = Math.max(280, container.clientWidth || 560);
    var height = opts.height || 220;
    var svg = el('svg', { class: 'fc-svg', viewBox: '0 0 ' + width + ' ' + height, role: 'img', 'aria-label': opts.label || 'Chart' }, wrap);
    var tip = document.createElement('div');
    tip.className = 'fc-tip';
    tip.setAttribute('aria-hidden', 'true');
    wrap.appendChild(tip);

    var table = document.createElement('table');
    table.className = 'fc-sr';
    table.innerHTML = '<caption>' + (opts.label || 'Chart data') + '</caption><tr><th scope="col">Period</th><th scope="col">Value</th></tr>' +
      rows.map(function (r) { return '<tr><td>' + r.label + '</td><td>' + (r.tipText || compact(r.value)) + '</td></tr>'; }).join('');
    wrap.appendChild(table);
    return { wrap: wrap, svg: svg, tip: tip, width: width, height: height };
  }

  function showTip(f, x, y, html) {
    f.tip.innerHTML = html;
    var left = Math.min(Math.max(x, 70), f.wrap.clientWidth - 70);
    f.tip.style.left = left + 'px';
    f.tip.style.top = Math.max(y, 40) + 'px';
    f.tip.classList.add('show');
  }
  function hideTip(f) { f.tip.classList.remove('show'); }

  function axisText(v, opts) {
    return opts && opts.count ? Math.round(v).toLocaleString('en-IN') : compact(v);
  }

  function axes(f, pad, tickVals, scaleY, opts) {
    tickVals.forEach(function (t) {
      var y = scaleY(t);
      el('line', { class: 'fc-grid', x1: pad.l, x2: f.width - pad.r, y1: y, y2: y }, f.svg);
      var label = el('text', { class: 'fc-axis', x: pad.l - 8, y: y + 3.5, 'text-anchor': 'end' }, f.svg);
      label.textContent = axisText(t, opts);
    });
  }

  function bars(container, rows, opts) {
    opts = opts || {};
    var f = frame(container, rows, opts);
    if (!f) return;
    var pad = { t: 12, r: 8, b: 26, l: 48 };
    var max = Math.max.apply(null, rows.map(function (r) { return r.value; }).concat([0]));
    var tv = ticks(0, max || 1, opts.count);
    var top = tv[tv.length - 1];
    var plotH = f.height - pad.t - pad.b;
    var scaleY = function (v) { return pad.t + plotH - (v / top) * plotH; };
    axes(f, pad, tv, scaleY, opts);

    var slot = (f.width - pad.l - pad.r) / rows.length;
    var bw = Math.max(8, Math.min(36, slot * 0.56));
    rows.forEach(function (r, i) {
      var cx = pad.l + slot * i + slot / 2;
      var y = scaleY(Math.max(0, r.value));
      var h = Math.max(0, pad.t + plotH - y);
      var rad = Math.min(4, bw / 2, h);
      // Rounded top, square base anchored on the axis.
      var x0 = cx - bw / 2, x1 = cx + bw / 2, base = pad.t + plotH;
      var d = h > 0
        ? 'M' + x0 + ',' + base + 'V' + (y + rad) + 'Q' + x0 + ',' + y + ' ' + (x0 + rad) + ',' + y + 'H' + (x1 - rad) + 'Q' + x1 + ',' + y + ' ' + x1 + ',' + (y + rad) + 'V' + base + 'Z'
        : '';
      var bar = d ? el('path', { class: 'fc-bar', d: d }, f.svg) : null;
      var lbl = el('text', { class: 'fc-axis', x: cx, y: f.height - 8, 'text-anchor': 'middle' }, f.svg);
      var every = Math.max(1, Math.ceil(46 / slot));
      lbl.textContent = (rows.length - 1 - i) % every === 0 ? (r.short || r.label) : '';  // newest always labelled
      var hit = el('rect', { class: 'fc-hit', x: pad.l + slot * i, y: pad.t, width: slot, height: plotH, tabindex: 0, 'aria-label': r.label + ': ' + (r.tipText || compact(r.value)) }, f.svg);
      var enter = function () {
        if (bar) bar.classList.add('is-active');
        var scale = f.wrap.clientWidth / f.width;
        showTip(f, cx * scale, y * scale, r.tip || ('<b>' + r.label + '</b>' + compact(r.value)));
      };
      var leave = function () { if (bar) bar.classList.remove('is-active'); hideTip(f); };
      hit.addEventListener('mouseenter', enter); hit.addEventListener('focus', enter);
      hit.addEventListener('mouseleave', leave); hit.addEventListener('blur', leave);
    });
  }

  function line(container, points, opts) {
    opts = opts || {};
    var f = frame(container, points, opts);
    if (!f) return;
    var pad = { t: 14, r: 12, b: 26, l: 52 };
    var vals = points.map(function (p) { return p.value; });
    var min = Math.min.apply(null, vals), max = Math.max.apply(null, vals);
    if (min > 0 && (max - min) / max < 0.05) min = min * 0.95; // keep a flat line off the floor
    if (min > 0 && min < max * 0.4) min = 0;
    var tv = ticks(min, max, opts.count);
    var lo = tv[0], hi = tv[tv.length - 1];
    var plotH = f.height - pad.t - pad.b, plotW = f.width - pad.l - pad.r;
    var scaleY = function (v) { return pad.t + plotH - ((v - lo) / (hi - lo || 1)) * plotH; };
    // Points with a timestamp (t) sit at their real time; otherwise evenly spaced.
    var timed = points.length > 1 && points.every(function (p) { return typeof p.t === 'number'; });
    var t0 = timed ? points[0].t : 0, tSpan = timed ? (points[points.length - 1].t - t0) || 1 : 1;
    var scaleX = function (i) {
      if (points.length === 1) return pad.l + plotW / 2;
      return pad.l + (timed ? (points[i].t - t0) / tSpan : i / (points.length - 1)) * plotW;
    };
    axes(f, pad, tv, scaleY, opts);

    var coords = points.map(function (p, i) { return [scaleX(i), scaleY(p.value)]; });
    var path = coords.map(function (c, i) { return (i ? 'L' : 'M') + c[0].toFixed(1) + ',' + c[1].toFixed(1); }).join('');
    var base = pad.t + plotH;
    if (coords.length > 1) {
      el('path', { class: 'fc-area', d: path + 'L' + coords[coords.length - 1][0] + ',' + base + 'L' + coords[0][0] + ',' + base + 'Z' }, f.svg);
    }
    el('path', { class: 'fc-line', d: path }, f.svg);

    // A handful of x labels: first, last and evenly spaced in between.
    var want = Math.min(points.length, Math.max(2, Math.floor(plotW / 90)));
    var shown = {};
    for (var k = 0; k < want; k++) shown[Math.round(k * (points.length - 1) / Math.max(1, want - 1))] = true;
    // Place labels from the newest backwards so the latest date always shows.
    var nextX = Infinity;
    Object.keys(shown).map(Number).sort(function (a, b) { return b - a; }).forEach(function (i) {
      if (nextX - scaleX(i) < 56) return;
      nextX = scaleX(i);
      var t = el('text', { class: 'fc-axis', x: scaleX(i), y: f.height - 8, 'text-anchor': i === 0 && points.length > 1 ? 'start' : i === points.length - 1 && points.length > 1 ? 'end' : 'middle' }, f.svg);
      t.textContent = points[i].short || points[i].label;
    });

    var last = coords[coords.length - 1];
    el('circle', { class: 'fc-dot', cx: last[0], cy: last[1], r: 4 }, f.svg);
    var cross = el('line', { class: 'fc-cross', x1: 0, x2: 0, y1: pad.t, y2: base, visibility: 'hidden' }, f.svg);
    var dot = el('circle', { class: 'fc-dot', r: 4.5, visibility: 'hidden' }, f.svg);
    var hit = el('rect', { class: 'fc-hit', x: pad.l, y: pad.t, width: plotW, height: plotH, tabindex: 0, 'aria-label': (opts.label || 'Chart') + '. Use left and right arrow keys to read values.' }, f.svg);
    var active = points.length - 1;

    function focusPoint(i) {
      active = Math.max(0, Math.min(points.length - 1, i));
      var c = coords[active];
      cross.setAttribute('x1', c[0]); cross.setAttribute('x2', c[0]); cross.setAttribute('visibility', 'visible');
      dot.setAttribute('cx', c[0]); dot.setAttribute('cy', c[1]); dot.setAttribute('visibility', 'visible');
      var scale = f.wrap.clientWidth / f.width;
      var p = points[active];
      showTip(f, c[0] * scale, c[1] * scale, p.tip || ('<b>' + p.label + '</b>' + compact(p.value)));
    }
    function clear() { cross.setAttribute('visibility', 'hidden'); dot.setAttribute('visibility', 'hidden'); hideTip(f); }
    hit.addEventListener('mousemove', function (e) {
      var rect = f.svg.getBoundingClientRect();
      var x = (e.clientX - rect.left) * (f.width / rect.width);
      var best = 0, dist = Infinity;
      coords.forEach(function (c, i) { var d = Math.abs(c[0] - x); if (d < dist) { dist = d; best = i; } });
      focusPoint(best);
    });
    hit.addEventListener('mouseleave', clear);
    hit.addEventListener('focus', function () { focusPoint(active); });
    hit.addEventListener('blur', clear);
    hit.addEventListener('keydown', function (e) {
      if (e.key === 'ArrowLeft') { e.preventDefault(); focusPoint(active - 1); }
      if (e.key === 'ArrowRight') { e.preventDefault(); focusPoint(active + 1); }
    });
  }

  // Redraw on resize (charts are sized to their container).
  var registry = [];
  function track(fn, container, data, opts) {
    fn(container, data, opts);
    var entry = registry.find(function (r) { return r.container === container; });
    if (entry) { entry.fn = fn; entry.data = data; entry.opts = opts; }
    else registry.push({ fn: fn, container: container, data: data, opts: opts, w: container.clientWidth });
  }
  var resizeTimer;
  window.addEventListener('resize', function () {
    clearTimeout(resizeTimer);
    resizeTimer = setTimeout(function () {
      registry.forEach(function (r) {
        if (!r.container.isConnected || Math.abs(r.container.clientWidth - r.w) < 8) return;
        r.w = r.container.clientWidth;
        r.fn(r.container, r.data, r.opts);
      });
    }, 150);
  });

  window.finaceCharts = {
    bars: function (c, d, o) { track(bars, c, d, o); },
    line: function (c, d, o) { track(line, c, d, o); },
    compact: compact
  };
})();

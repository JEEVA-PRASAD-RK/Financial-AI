/**
 * finace-actions.js — click, typing and other handlers without inline code, so
 * the Content-Security-Policy can refuse every inline script.
 *
 * Markup says which of the page's functions to call:
 *
 *   <button data-on-click="openUploadModal()">
 *   <input data-on-input="calcSIP()" data-on-change="saveWeekly(this.checked)">
 *   <button data-on-click="radioSelect(this,'karatGroup');updateGoldCalc()">
 *
 * and the page's script lists the functions markup may name:
 *
 *   FinaceActions.expose({ openUploadModal, calcSIP });
 *
 * This is not eval: only calls to listed functions are understood, and their
 * arguments can only be text, numbers, true/false/null, this, this.value,
 * this.checked, event, or another listed function. Anything else is ignored.
 *
 * It also makes clickable cards (a <div> with data-on-click) work from the
 * keyboard: they can be reached with Tab and pressed with Enter or Space.
 */
(function () {
  'use strict';

  var EVENTS = ['click', 'input', 'change', 'dragover', 'dragleave', 'drop', 'error'];
  var SELECTOR = EVENTS.map(function (type) { return '[data-on-' + type + ']'; }).join(',');
  var NATIVE = 'a[href],button,input,select,textarea,summary,label';
  var TOKEN = /\s*(?:'((?:[^'\\]|\\.)*)'|"((?:[^"\\]|\\.)*)"|(-?\d+(?:\.\d+)?)|([A-Za-z_$][\w$]*(?:\.(?:value|checked))?)|([(),;]))/y;
  var exposed = Object.create(null);
  var parsed = Object.create(null);
  var bound = new WeakMap();

  function tokens(text) {
    var list = [], at = 0, m;
    while (at < text.length && /\S/.test(text.slice(at))) {
      TOKEN.lastIndex = at;
      m = TOKEN.exec(text);
      if (!m) return null;
      at = TOKEN.lastIndex;
      if (m[1] !== undefined || m[2] !== undefined) list.push({ text: (m[1] !== undefined ? m[1] : m[2]).replace(/\\(.)/g, '$1') });
      else if (m[3] !== undefined) list.push({ number: Number(m[3]) });
      else if (m[4] !== undefined) list.push({ name: m[4] });
      else list.push({ mark: m[5] });
    }
    return list;
  }

  /** "a(1);b(this)" -> [{ name: 'a', args: [...] }, ...], or null when it isn't a list of calls. */
  function parse(text) {
    if (text in parsed) return parsed[text];
    var list = tokens(text), calls = [], i = 0;
    while (list && i < list.length) {
      if (list[i].mark === ';') { i++; continue; }
      var call = { name: list[i].name, args: [] };
      if (!call.name || !list[i + 1] || list[i + 1].mark !== '(') { list = null; break; }
      i += 2;
      while (list[i] && list[i].mark !== ')') {
        if (list[i].mark) { list = null; break; }
        call.args.push(list[i++]);
        if (list[i] && list[i].mark === ',') i++;
      }
      if (!list || !list[i]) { list = null; break; }
      i++;
      calls.push(call);
    }
    return (parsed[text] = list ? calls : null);
  }

  function value(token, el, event) {
    if (token.text !== undefined) return token.text;
    if (token.number !== undefined) return token.number;
    switch (token.name) {
      case 'this': return el;
      case 'this.value': return el.value;
      case 'this.checked': return el.checked;
      case 'event': return event;
      case 'true': return true;
      case 'false': return false;
      case 'null': return null;
      default: return exposed[token.name];
    }
  }

  function run(el, type, event) {
    var text = el.getAttribute('data-on-' + type);
    var calls = text && parse(text);
    if (!calls) { if (text) console.warn('Finace: cannot read the ' + type + ' action "' + text + '".'); return; }
    calls.forEach(function (call) {
      var action = exposed[call.name];
      if (!action) { console.warn('Finace: no action named "' + call.name + '" for ' + type + '.'); return; }
      action.apply(el, call.args.map(function (token) { return value(token, el, event); }));
    });
  }

  function bindElement(el) {
    var done = bound.get(el);
    if (!done) { done = {}; bound.set(el, done); }
    EVENTS.forEach(function (type) {
      if (done[type] || !el.hasAttribute('data-on-' + type)) return;
      done[type] = true;
      el.addEventListener(type, function (event) { run(el, type, event); });
      // An image that failed before its listener existed still gets its error handled.
      if (type === 'error' && el.tagName === 'IMG' && el.complete && !el.naturalWidth && el.getAttribute('src')) {
        run(el, type, new Event('error'));
      }
    });
    if (done.click && !done.keys && !el.matches(NATIVE) && !/^\s*stop\(event\)\s*;?\s*$/.test(el.getAttribute('data-on-click') || '')) {
      done.keys = true;
      if (!el.hasAttribute('tabindex')) el.tabIndex = 0;
      // A card that holds its own buttons can't be announced as a button itself.
      if (!el.hasAttribute('role') && !el.querySelector('button,a[href],input,select')) el.setAttribute('role', 'button');
      el.addEventListener('keydown', function (event) {
        if (event.target !== el || (event.key !== 'Enter' && event.key !== ' ')) return;
        event.preventDefault();
        el.click();
      });
    }
  }

  function bind(root) {
    if (!root || root.nodeType !== 1) return;
    if (root.matches(SELECTOR)) bindElement(root);
    root.querySelectorAll(SELECTOR).forEach(bindElement);
  }

  window.FinaceActions = {
    expose: function (map) { Object.keys(map).forEach(function (name) { exposed[name] = map[name]; }); },
    /** Names an element's actions would call that the page never listed (used by the tests). */
    missing: function (text) {
      var calls = parse(text);
      return calls ? calls.map(function (c) { return c.name; }).filter(function (n) { return !exposed[n]; }) : [text];
    }
  };

  window.FinaceActions.expose({
    /** Open another page of this site. */
    go: function (page) { if (/^[\w-]+\.html(?:[?#][^\s]*)?$/.test(page)) window.location.href = page; },
    stop: function (event) { event.stopPropagation(); },
    clickOn: function (id) { var el = document.getElementById(id); if (el) el.click(); },
    /** The logo didn't load: show a picture character in its place. */
    imageFallback: function (img, text) {
      img.style.display = 'none';
      if (img.parentElement) img.parentElement.textContent = text;
    },
    /** The logo didn't load: ask again a few times, and only then show its name instead. */
    logoFallback: function (img) {
      var source = img.getAttribute('src');
      var tries = img.dataset.triedFor === source ? Number(img.dataset.tries) + 1 : 1;
      img.dataset.triedFor = source;
      img.dataset.tries = tries;
      if (tries > 4) return; // the alt text ("Finace") stays in its place
      setTimeout(function () {
        if (img.getAttribute('src') !== source) return; // the theme changed meanwhile
        img.removeAttribute('src');
        img.setAttribute('src', source);
      }, tries * 400);
    }
  });

  new MutationObserver(function (records) {
    records.forEach(function (record) { record.addedNodes.forEach(bind); });
  }).observe(document.documentElement, { childList: true, subtree: true });
  bind(document.documentElement);
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', function () { bind(document.documentElement); });
  }
})();

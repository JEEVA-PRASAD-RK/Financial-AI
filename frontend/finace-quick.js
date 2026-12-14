/**
 * finace-quick.js — add a spend from any page in a few seconds.
 *
 *  - Ctrl+K (or the + in the header) opens one line: "spent 200 on auto".
 *    Finace shows what it understood before it saves.
 *  - The microphone button turns speech into that line (where the browser can).
 *  - Without internet the line waits on this device and is added by itself
 *    when the connection is back. Every line has its own id, so it is never
 *    added twice.
 *  - The app icon shows how many alerts are waiting.
 *
 * Pages can listen for "finace:saved" on window to refresh their numbers.
 * Loaded by layout.js on every page that has the menu.
 */
(function () {
  'use strict';
  var auth = window.finaceAuth;
  var API = window.FINACE_API_BASE;
  var user = auth && auth.getUser();
  var signedIn = !!(user && user.id != null);
  var buzz = window.finaceHaptics || { tap: function () {}, double: function () {}, long: function () {} };
  var tr = function (text) { return window.finaceI18n ? window.finaceI18n.t(text) : text; };
  var inr = function (n) { return '₹' + Math.abs(Number(n) || 0).toLocaleString('en-IN', { maximumFractionDigits: 2 }); };
  var AMOUNT = /\d/;

  function post(path, body) {
    return fetch(API + path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })
      .then(function (r) {
        return r.json().catch(function () { return {}; }).then(function (d) {
          if (r.ok) return d;
          var err = new Error(typeof d.detail === 'string' ? d.detail : 'Something went wrong. Please try again.');
          err.status = r.status;
          throw err;
        });
      });
  }
  function isoDay(d) { return d.toLocaleDateString('en-CA'); }
  function newId() {
    var bytes = crypto.getRandomValues(new Uint8Array(12));
    return Array.prototype.map.call(bytes, function (b) { return ('0' + b.toString(16)).slice(-2); }).join('');
  }

  /* ── Waiting lines (no internet) ───────────────────── */
  function queueKey() { return auth.userKey('finace_waiting'); }
  function readQueue() {
    try { var list = JSON.parse(localStorage.getItem(queueKey()) || '[]'); return Array.isArray(list) ? list : []; } catch (_) { return []; }
  }
  function writeQueue(list) {
    try { if (list.length) localStorage.setItem(queueKey(), JSON.stringify(list)); else localStorage.removeItem(queueKey()); } catch (_) {}
  }
  function save(draft, id) {
    return post('/transactions/manual', { date: draft.date, description: draft.description, amount: draft.amount, kind: draft.kind, category: draft.category, source: 'manual', client_id: id });
  }
  // "Yesterday" meant the day before it was written, not the day before it was sent.
  function shifted(date, written) {
    var days = Math.round((new Date(isoDay(new Date()) + 'T00:00:00') - new Date(written + 'T00:00:00')) / 86400000);
    var d = new Date(date + 'T00:00:00');
    d.setDate(d.getDate() - days);
    return isoDay(d);
  }
  var sending = false;
  function sendWaiting() {
    if (!signedIn || sending || !navigator.onLine || !readQueue().length) return Promise.resolve();
    sending = true;
    var added = 0, refused = [];
    function next() {
      var item = readQueue()[0];
      if (!item) return Promise.resolve();
      return post('/transactions/quick', { text: item.text }).then(function (draft) {
        draft.date = shifted(draft.date, item.day);
        return save(draft, item.id);
      }).then(function () { added++; }, function (err) {
        // 4xx: this line will never work, so hand it back. Anything else: try again later.
        if (!err.status || err.status >= 500 || err.status === 401 || err.status === 429) throw err;
        refused.push(item.text);
      }).then(function () {
        writeQueue(readQueue().filter(function (q) { return q.id !== item.id; }));
        return next();
      });
    }
    return next().catch(function () {}).then(function () {
      sending = false;
      if (added) { toast(added === 1 ? 'Added the spend you wrote offline.' : 'Added ' + added + ' spends you wrote offline.'); changed(); }
      if (refused.length) toast('Couldn\'t read "' + refused[0].slice(0, 40) + '". Please add it again.');
    });
  }
  function changed(detail) { window.dispatchEvent(new CustomEvent('finace:saved', { detail: detail || null })); }

  /* ── A short message ───────────────────────────────── */
  var note, noteTimer;
  function toast(text) {
    if (!note) {
      note = document.createElement('div');
      note.className = 'qa-toast';
      note.setAttribute('role', 'status');
      document.body.appendChild(note);
    }
    note.textContent = text;
    note.classList.add('on');
    clearTimeout(noteTimer);
    noteTimer = setTimeout(function () { note.classList.remove('on'); }, 4200);
  }

  /* ── The dialog ────────────────────────────────────── */
  var box, input, seen, hint, go, mic, draft = null, draftText = '', timer, asked = 0;
  var EXAMPLE = 'Say it or type it: "spent 200 on auto", "120 chai yesterday", "got 5000 from Ravi".';
  var MIC = '<svg viewBox="0 0 20 20" aria-hidden="true"><rect x="7.5" y="2.5" width="5" height="9" rx="2.5"/><path d="M4.5 9.5a5.5 5.5 0 0 0 11 0M10 15v2.5"/></svg>';
  var PLUS = '<svg viewBox="0 0 20 20" aria-hidden="true"><path d="M10 4v12M4 10h12"/></svg>';

  function build() {
    box = document.createElement('dialog');
    box.className = 'qa';
    box.setAttribute('aria-labelledby', 'qa-title');
    box.innerHTML = '<form class="qa-in" method="dialog" novalidate><h2 id="qa-title">Add a spend</h2>' +
      '<div class="qa-line"><input id="qa-text" type="text" maxlength="300" autocomplete="off" enterkeyhint="done" aria-label="What did you spend?" placeholder="spent 200 on auto" />' +
      '<button class="qa-mic" type="button" aria-label="Speak" title="Speak" hidden>' + MIC + '</button></div>' +
      '<p class="qa-seen" aria-live="polite" hidden></p><p class="qa-hint"></p>' +
      '<div class="qa-foot"><button class="qa-cancel" type="button">Cancel</button><button class="qa-go" type="submit" disabled>Save</button></div></form>';
    document.body.appendChild(box);
    input = box.querySelector('#qa-text'); seen = box.querySelector('.qa-seen'); hint = box.querySelector('.qa-hint');
    go = box.querySelector('.qa-go'); mic = box.querySelector('.qa-mic');
    input.addEventListener('input', function () { clearTimeout(timer); showDraft(null); timer = setTimeout(understand, 280); });
    box.querySelector('form').addEventListener('submit', function (event) { event.preventDefault(); submit(); });
    box.querySelector('.qa-cancel').addEventListener('click', function () { box.close(); });
    box.addEventListener('click', function (event) { if (event.target === box) box.close(); });
    box.addEventListener('close', stopListening);
    if (Speech) { mic.hidden = false; mic.addEventListener('click', listen); }
  }
  function say(text, bad) { hint.textContent = text; hint.classList.toggle('bad', !!bad); }
  function showDraft(d) {
    draft = d;
    seen.hidden = !d;
    go.disabled = !AMOUNT.test(input.value);
    if (!d) return;
    var today = isoDay(new Date()), y = new Date(); y.setDate(y.getDate() - 1);
    var day = d.date === today ? tr('today') : d.date === isoDay(y) ? tr('yesterday') : new Date(d.date + 'T00:00:00').toLocaleDateString('en-IN', { day: 'numeric', month: 'short' });
    seen.replaceChildren();
    [['b', (d.kind === 'credit' ? '+' : '') + inr(d.amount)], ['span', d.description], ['span', tr(d.category)], ['span', day]].forEach(function (p) {
      var el = document.createElement(p[0]); el.textContent = p[1]; seen.appendChild(el);
    });
  }
  function understand() {
    var text = input.value.trim(), mine = ++asked;
    if (!AMOUNT.test(text)) { say(text ? 'Add the amount too, like "auto 200".' : EXAMPLE); return Promise.resolve(null); }
    if (!navigator.onLine) { say('No internet. It waits here and is added when you are back online.'); return Promise.resolve(null); }
    return post('/transactions/quick', { text: text }).then(function (d) {
      if (mine !== asked) return null;
      draftText = text; showDraft(d); say('Press Enter to save.');
      return d;
    }, function (err) {
      if (mine === asked) say(err.status ? err.message : 'Can\'t reach Finace. Press Save and it is added later.', !!err.status);
      if (err.status) throw err;
      return null;
    });
  }
  function keepForLater(text) {
    writeQueue(readQueue().concat({ id: newId(), text: text, day: isoDay(new Date()) }));
    box.close(); buzz.tap(); badge();
    toast('Saved on this device. Finace adds it when you are back online.');
  }
  function submit() {
    var text = input.value.trim();
    if (!AMOUNT.test(text) || go.classList.contains('busy')) return;
    clearTimeout(timer);
    go.classList.add('busy'); go.disabled = true;
    (draft && draftText === text ? Promise.resolve(draft) : understand()).then(function (d) {
      if (!d) { keepForLater(text); return null; }
      return save(d, newId()).then(function (res) {
        box.close();
        var left = res.left;
        toast(!left ? 'Saved ' + inr(d.amount) + '.' : left.left >= 0 ? 'Saved ' + inr(d.amount) + '. ' + inr(left.left) + ' left for ' + left.category + ' this month.'
          : 'Saved ' + inr(d.amount) + '. ' + left.category + ' is ' + inr(left.left) + ' over its budget.');
        if (left && left.pct >= 100) buzz.long(note); else buzz.tap(note);
        changed(res);
      }, function (err) { if (err.status) throw err; keepForLater(text); });
    }).catch(function (err) { say(err.message, true); }).then(function () { go.classList.remove('busy'); go.disabled = !AMOUNT.test(input.value); });
  }
  function open() {
    if (!signedIn) { location.href = 'auth.html'; return; }
    if (!box) build();
    if (box.open) return;
    input.value = ''; showDraft(null); say(navigator.onLine ? EXAMPLE : 'No internet. It waits here and is added when you are back online.');
    box.showModal();
    input.focus();
  }

  /* ── Voice ─────────────────────────────────────────── */
  var Speech = window.SpeechRecognition || window.webkitSpeechRecognition;
  var listening = null;
  function stopListening() { if (listening) { var l = listening; listening = null; mic.classList.remove('on'); try { l.abort(); } catch (_) {} } }
  function listen() {
    if (listening) { stopListening(); return; }
    var rec = new Speech();
    rec.lang = { hi: 'hi-IN', ta: 'ta-IN' }[window.finaceI18n ? window.finaceI18n.lang() : 'en'] || 'en-IN';
    rec.interimResults = true;
    rec.onresult = function (event) {
      input.value = Array.prototype.map.call(event.results, function (r) { return r[0].transcript; }).join('').slice(0, 300);
      showDraft(null);
    };
    rec.onerror = function (event) {
      if (listening !== rec) return;
      say(event.error === 'not-allowed' || event.error === 'service-not-allowed' ? 'The microphone is blocked. Allow it in your browser, or type.'
        : event.error === 'network' ? 'Speech needs the internet. Please type it.' : 'Didn\'t hear anything. Try again, or type it.', true);
    };
    rec.onend = function () {
      if (listening !== rec) return;
      listening = null; mic.classList.remove('on'); mic.setAttribute('aria-label', 'Speak');
      if (input.value.trim()) understand().catch(function () {});
      input.focus();
    };
    listening = rec;
    mic.classList.add('on'); mic.setAttribute('aria-label', 'Stop listening');
    say('Listening… Your browser turns your voice into text. Finace gets only the text.');
    try { rec.start(); } catch (_) { stopListening(); }
  }

  /* ── Number on the app icon ────────────────────────── */
  function badge() {
    if (!navigator.setAppBadge) return;
    var n = 0;
    if (signedIn) {
      try {
        n = (JSON.parse(localStorage.getItem('finace_notifs') || '[]') || []).filter(function (x) {
          return String(x.userId || '') === String(user.id) && !x.isRead && x.status !== 'paid' && x.status !== 'dismissed';
        }).length;
      } catch (_) {}
      n += readQueue().length;
    }
    (n ? navigator.setAppBadge(n) : navigator.clearAppBadge()).catch(function () {});
  }

  /* ── Start ─────────────────────────────────────────── */
  function addButton() {
    var right = document.querySelector('.top-nav-right');
    if (!right || !signedIn) return;
    var b = document.createElement('button');
    b.type = 'button'; b.className = 'qa-open'; b.title = 'Add a spend (Ctrl+K)';
    b.setAttribute('aria-label', 'Add a spend'); b.setAttribute('aria-keyshortcuts', 'Control+K');
    b.innerHTML = PLUS;
    b.addEventListener('click', open);
    right.insertBefore(b, right.firstChild);
  }
  document.addEventListener('keydown', function (event) {
    if ((event.ctrlKey || event.metaKey) && !event.altKey && !event.shiftKey && event.key.toLowerCase() === 'k') { event.preventDefault(); open(); }
  });
  window.addEventListener('online', sendWaiting);
  window.addEventListener('storage', function (event) { if (event.key === 'finace_notifs') badge(); });
  document.addEventListener('visibilitychange', badge);
  addButton(); badge(); sendWaiting();
  if (new URLSearchParams(location.search).get('add') === '1') open();
  window.finaceQuick = { open: open, sendWaiting: sendWaiting, toast: toast, badge: badge };
})();

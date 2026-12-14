/**
 * finace-haptics.js — small vibrations that make the app answer back.
 *
 *   finaceHaptics.tap(el)     light tap: something was saved
 *   finaceHaptics.double(el)  two taps: a challenge, goal or badge is done
 *   finaceHaptics.long(el)    longer buzz: a budget is used up
 *   finaceHaptics.on() / set(true|false)   the switch in Profile
 *
 * iPhones don't let websites vibrate, and computers can't, so the element
 * passed in also makes a small movement. That part follows "reduce motion".
 */
(function () {
  'use strict';
  var KEY = 'finace_haptics';
  var PATTERNS = { tap: 14, double: [18, 70, 22], long: 260 };
  var canVibrate = typeof navigator.vibrate === 'function' && navigator.maxTouchPoints > 0;

  function on() {
    try { return localStorage.getItem(KEY) !== 'off'; } catch (_) { return true; }
  }
  function set(value) {
    try { localStorage.setItem(KEY, value ? 'on' : 'off'); } catch (_) {}
    if (value) play('tap');
  }
  function play(kind, el) {
    if (!on()) return;
    if (canVibrate) { try { navigator.vibrate(PATTERNS[kind]); } catch (_) {} }
    if (!el) return;
    var cls = 'fa-buzz-' + kind;
    el.classList.remove(cls);
    void el.offsetWidth; // starts the movement again when it is still running
    el.classList.add(cls);
    setTimeout(function () { el.classList.remove(cls); }, 700);
  }

  window.finaceHaptics = {
    canVibrate: canVibrate, on: on, set: set,
    tap: function (el) { play('tap', el); }, double: function (el) { play('double', el); }, long: function (el) { play('long', el); }
  };
})();

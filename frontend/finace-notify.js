/**
 * finace-notify.js — turn phone/desktop notifications on and off.
 *
 *   finaceNotify.supported()  → true when this browser can receive them
 *   finaceNotify.state()      → Promise<'on' | 'off' | 'blocked' | 'unsupported' | 'not-configured'>
 *   finaceNotify.enable()     → asks permission, subscribes, sends a test
 *   finaceNotify.disable()
 *
 * On iPhone, notifications work only after "Add to Home Screen" (iOS 16.4+).
 */
(function () {
  'use strict';
  var API = window.FINACE_API_BASE;

  function supported() {
    return 'serviceWorker' in navigator && 'PushManager' in window && 'Notification' in window && window.isSecureContext;
  }

  function keyBytes(base64) {
    var padded = (base64 + '===='.slice((base64.length % 4) || 4)).replace(/-/g, '+').replace(/_/g, '/');
    var raw = atob(padded), out = new Uint8Array(raw.length);
    for (var i = 0; i < raw.length; i++) out[i] = raw.charCodeAt(i);
    return out;
  }

  function registration() {
    return navigator.serviceWorker.register('sw.js').then(function () { return navigator.serviceWorker.ready; });
  }

  function serverKey() {
    return fetch(API + '/push/key').then(function (r) { return r.json(); });
  }

  function state() {
    if (!supported()) return Promise.resolve(/iPhone|iPad/.test(navigator.userAgent) ? 'needs-install' : 'unsupported');
    if (Notification.permission === 'denied') return Promise.resolve('blocked');
    return serverKey().then(function (k) {
      if (!k.configured) return 'not-configured';
      return registration().then(function (reg) { return reg.pushManager.getSubscription(); })
        .then(function (sub) { return sub ? 'on' : 'off'; });
    }).catch(function () { return 'off'; });
  }

  function post(path, body) {
    return fetch(API + path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body || {}) })
      .then(function (r) { return r.json().catch(function () { return {}; }).then(function (d) { if (!r.ok) throw new Error(d.detail || 'Request failed'); return d; }); });
  }

  function enable() {
    if (!supported()) return Promise.reject(new Error('This browser can\'t receive notifications. On iPhone, add Finace to your Home Screen first.'));
    return Notification.requestPermission().then(function (permission) {
      if (permission !== 'granted') throw new Error('Notifications are blocked. Allow them for this site in your browser settings.');
      return Promise.all([serverKey(), registration()]);
    }).then(function (res) {
      var key = res[0], reg = res[1];
      if (!key.configured) throw new Error('Notifications aren\'t set up on the server yet.');
      return reg.pushManager.getSubscription().then(function (existing) {
        return existing || reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: keyBytes(key.public_key) });
      });
    }).then(function (sub) {
      var json = sub.toJSON();
      return post('/push/subscribe', { endpoint: json.endpoint, keys: json.keys });
    }).then(function () { return post('/push/test').catch(function () {}); });
  }

  function disable() {
    if (!supported()) return Promise.resolve();
    return registration().then(function (reg) { return reg.pushManager.getSubscription(); }).then(function (sub) {
      if (!sub) return null;
      var endpoint = sub.endpoint;
      return sub.unsubscribe().then(function () { return post('/push/unsubscribe', { endpoint: endpoint }); });
    });
  }

  window.finaceNotify = { supported: supported, state: state, enable: enable, disable: disable };
})();

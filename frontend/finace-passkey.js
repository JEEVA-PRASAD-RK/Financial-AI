/**
 * finace-passkey.js — sign in with the fingerprint, face or PIN of this device.
 *
 *   finacePasskey.supported()        this browser can, on this address
 *   finacePasskey.signIn()           → the same answer as a normal sign-in
 *   finacePasskey.add(name)          → saves one for the signed-in person
 *   finacePasskey.list() / remove(id)
 *
 * The private half never leaves the device; Finace keeps only the public half.
 */
(function () {
  'use strict';
  var API = window.FINACE_API_BASE;

  function supported() {
    // Passkeys belong to a website name, so an address like 127.0.0.1 can't have one.
    return !!(window.PublicKeyCredential && navigator.credentials && window.isSecureContext) && !/^[\d.]+$|^\[/.test(location.hostname);
  }
  function toBytes(text) {
    var raw = atob(text.replace(/-/g, '+').replace(/_/g, '/'));
    return Uint8Array.from(raw, function (c) { return c.charCodeAt(0); });
  }
  function toText(buffer) {
    return btoa(String.fromCharCode.apply(null, new Uint8Array(buffer))).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
  }
  function call(path, method, body) {
    return fetch(API + path, method ? { method: method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body || {}) } : undefined)
      .then(function (r) {
        return r.json().catch(function () { return {}; }).then(function (d) {
          if (!r.ok) throw new Error(typeof d.detail === 'string' ? d.detail : 'Something went wrong. Please try again.');
          return d;
        });
      });
  }
  // Closing the fingerprint window is not an error worth shouting about.
  function plain(err) {
    if (err && err.name === 'NotAllowedError') { var stopped = new Error('Cancelled. Try again when you are ready.'); stopped.cancelled = true; throw stopped; }
    if (err && err.name === 'InvalidStateError') throw new Error('This device already has a passkey for Finace.');
    throw err;
  }
  function descriptors(list) { return (list || []).map(function (c) { return { type: c.type, id: toBytes(c.id), transports: c.transports }; }); }

  function signIn() {
    return call('/auth/passkey/options', 'POST').then(function (o) {
      return navigator.credentials.get({ publicKey: { challenge: toBytes(o.challenge), timeout: o.timeout, rpId: o.rpId, userVerification: o.userVerification, allowCredentials: descriptors(o.allowCredentials) } });
    }).then(function (c) {
      var r = c.response;
      return call('/auth/passkey/verify', 'POST', { credential: { id: c.id, rawId: toText(c.rawId), type: c.type, clientExtensionResults: {},
        response: { clientDataJSON: toText(r.clientDataJSON), authenticatorData: toText(r.authenticatorData), signature: toText(r.signature), userHandle: r.userHandle ? toText(r.userHandle) : null } } });
    }).catch(plain);
  }

  function add(name) {
    return call('/auth/passkey/register/options', 'POST').then(function (o) {
      return navigator.credentials.create({ publicKey: Object.assign({}, o, { challenge: toBytes(o.challenge),
        user: Object.assign({}, o.user, { id: toBytes(o.user.id) }), excludeCredentials: descriptors(o.excludeCredentials) }) });
    }).then(function (c) {
      var r = c.response;
      return call('/auth/passkey/register', 'POST', { name: name || '', credential: { id: c.id, rawId: toText(c.rawId), type: c.type, clientExtensionResults: {},
        response: { clientDataJSON: toText(r.clientDataJSON), attestationObject: toText(r.attestationObject), transports: r.getTransports ? r.getTransports() : [] } } });
    }).catch(plain);
  }

  window.finacePasskey = {
    supported: supported, signIn: signIn, add: add,
    list: function () { return call('/auth/passkeys'); },
    remove: function (id) { return call('/auth/passkeys/' + encodeURIComponent(id), 'DELETE'); }
  };
})();

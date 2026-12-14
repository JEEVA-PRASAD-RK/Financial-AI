/**
 * sw.js — makes Finace installable and keeps the app shell usable on a
 * flaky connection.
 *
 *  - Pages, scripts and styles from this site: network first, cached copy
 *    when offline. Always revalidated, so a deploy is picked up on the next visit.
 *  - Images and fonts: cache first.
 *  - Anything else (the API, other sites, non-GET requests) is never touched,
 *    so financial data is never stored by the service worker.
 */
const VERSION = 'finace-v12';
const SHARED = 'finace-shared'; // one shared file, until the page takes it
const SHELL = [
  'Home.html', 'dashboard.html', 'transactions.html', 'index.html', 'auth.html',
  'app-shell.css', 'theme-common.css', 'auth-session.js', 'finace-actions.js', 'finace-i18n.js', 'layout.js', 'finace-haptics.js', 'finace-quick.js', 'finace-motion.js', 'finace-engage.js', 'finace-notify.js', 'theme-controller.js', 'finace-accent.css', 'home.css', 'home.js',
  'assets/brand/icon-192.png', 'assets/brand/tab-icon.png',
  'assets/brand/finace-logo-dark.png', 'assets/brand/finace-logo-light.png'
];

self.addEventListener('install', event => {
  event.waitUntil(caches.open(VERSION).then(cache => cache.addAll(SHELL)).catch(() => {}));
  self.skipWaiting();
});

self.addEventListener('activate', event => {
  event.waitUntil(
    caches.keys()
      .then(keys => Promise.all(keys.filter(key => key !== VERSION && key !== SHARED).map(key => caches.delete(key))))
      .then(() => self.clients.claim())
  );
});

// "Share → Finace" on a phone. The file goes straight to the page that reads
// it; nothing is sent anywhere until that page shows it.
async function takeShare(request) {
  const go = page => Response.redirect(new URL(page, self.registration.scope).href, 303);
  try {
    const form = await request.formData(), file = form.get('file'), cache = await caches.open(SHARED);
    await Promise.all([cache.delete('shared-file'), cache.delete('shared-text')]);
    if (file && file.size) {
      await cache.put('shared-file', new Response(file, { headers: { 'Content-Type': file.type || 'application/octet-stream', 'X-File-Name': encodeURIComponent(file.name || 'shared') } }));
      return go(file.type.startsWith('image/') ? 'transactions.html?shared=photo' : 'dashboard.html?shared=1');
    }
    const text = ['title', 'text', 'url'].map(k => form.get(k)).filter(Boolean).join('\n');
    if (text) { await cache.put('shared-text', new Response(text)); return go('transactions.html?shared=text'); }
  } catch (_) { /* fall through to Home */ }
  return go('Home.html');
}

self.addEventListener('fetch', event => {
  const request = event.request;
  if (request.method === 'POST' && request.url === new URL('share-target', self.registration.scope).href) {
    event.respondWith(takeShare(request));
    return;
  }
  if (request.method !== 'GET') return;
  const url = new URL(request.url);
  if (url.origin !== self.location.origin || url.pathname.startsWith('/api/')) return;

  const isAsset = /\.(png|jpe?g|svg|webp|gif|ico|woff2?)$/i.test(url.pathname);
  if (isAsset) {
    event.respondWith(
      caches.match(request).then(hit => hit || fetch(request).then(response => {
        if (response.ok) {
          const copy = response.clone();
          caches.open(VERSION).then(cache => cache.put(request, copy));
        }
        return response;
      }))
    );
    return;
  }

  // cache: 'no-cache' makes the browser ask the server whether the page or
  // script changed, so an update shows up on the next load instead of hours later.
  event.respondWith(
    fetch(request, { cache: 'no-cache' }).then(response => {
      if (response.ok && response.type === 'basic') {
        const copy = response.clone();
        caches.open(VERSION).then(cache => cache.put(request, copy));
      }
      return response;
    }).catch(() => caches.match(request, { ignoreSearch: true })
      .then(hit => hit || (request.mode === 'navigate' ? caches.match('Home.html') : Response.error())))
  );
});

// ── Phone / desktop notifications ──
self.addEventListener('push', event => {
  let data = {};
  try { data = event.data ? event.data.json() : {}; } catch (_) { data = { title: 'Finace', body: event.data && event.data.text() }; }
  if (self.navigator.setAppBadge) self.navigator.setAppBadge().catch(() => {}); // a dot; the open app shows the number
  event.waitUntil(self.registration.showNotification(data.title || 'Finace', {
    body: data.body || '',
    icon: 'assets/brand/icon-192.png',
    badge: 'assets/brand/icon-maskable-192.png',
    tag: data.tag || 'finace',
    data: { url: data.url || 'Home.html' }
  }));
});

self.addEventListener('notificationclick', event => {
  event.notification.close();
  const target = new URL((event.notification.data && event.notification.data.url) || 'Home.html', self.registration.scope).href;
  event.waitUntil(self.clients.matchAll({ type: 'window', includeUncontrolled: true }).then(list => {
    const open = list.find(c => c.url.startsWith(self.registration.scope));
    if (open) { open.navigate(target).catch(() => {}); return open.focus(); }
    return self.clients.openWindow(target);
  }));
});

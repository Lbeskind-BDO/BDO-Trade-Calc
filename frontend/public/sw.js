// 네트워크 우선, 실패 시 캐시 (앱 셸만 캐시. /api, 외부 요청은 건드리지 않음)
const CACHE = 'bdo-shell-v1'
self.addEventListener('install', (e) => self.skipWaiting())
self.addEventListener('activate', (e) => e.waitUntil(caches.keys().then((ks) => Promise.all(ks.filter((k) => k !== CACHE).map((k) => caches.delete(k)))).then(() => self.clients.claim())))
self.addEventListener('fetch', (e) => {
  const u = new URL(e.request.url)
  if (e.request.method !== 'GET' || u.origin !== location.origin || u.pathname.startsWith('/api/') || u.pathname.startsWith('/i/') || u.pathname.startsWith('/admin')) return
  e.respondWith(fetch(e.request).then((r) => {
    if (r.ok && r.type === 'basic') { const c = r.clone(); caches.open(CACHE).then((x) => x.put(e.request, c)) }
    return r
  }).catch(() => caches.match(e.request).then((m) => m || caches.match('/'))))
})

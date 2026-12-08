// AgentX service worker. It does one thing: when the AgentX server is not running, opening a page shows a short
// "AgentX is not running" page instead of the browser's error. Everything else goes straight to the network
// (no caching of the app or the API), so an update is never hidden behind an old copy.
const CACHE = 'agentx-offline-v1'
const OFFLINE = ['/offline.html', '/icon-192.png', '/favicon.svg']

self.addEventListener('install', (event) => {
  event.waitUntil(caches.open(CACHE).then((c) => c.addAll(OFFLINE)).then(() => self.skipWaiting()))
})

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys().then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
      .then(() => self.clients.claim()),
  )
})

self.addEventListener('fetch', (event) => {
  const req = event.request
  if (req.method !== 'GET') return
  const url = new URL(req.url)
  if (url.origin !== self.location.origin) return
  if (req.mode === 'navigate') {
    event.respondWith(fetch(req).catch(() => caches.match('/offline.html')))
  } else if (OFFLINE.includes(url.pathname)) {
    event.respondWith(fetch(req).catch(() => caches.match(url.pathname)))
  }
})

// Notifications pushed by the AgentX server (turned on in Kênh > Thông báo đẩy). The server encrypts each one for
// this browser; the browser decrypts it before this runs.
self.addEventListener('push', (event) => {
  let data = {}
  try { data = event.data ? event.data.json() : {} } catch { data = { title: 'AgentX', body: event.data ? event.data.text() : '' } }
  event.waitUntil(self.registration.showNotification(data.title || 'AgentX', {
    body: data.body || '', icon: '/icon-192.png', badge: '/icon-192.png', data: { url: data.url || '/' },
  }))
})

self.addEventListener('notificationclick', (event) => {
  event.notification.close()
  const url = new URL((event.notification.data && event.notification.data.url) || '/', self.location.origin).href
  event.waitUntil(self.clients.matchAll({ type: 'window', includeUncontrolled: true }).then((wins) => {
    const open = wins.find((w) => w.url.startsWith(self.location.origin))
    if (open) return open.focus().then((w) => (w && w.url !== url && 'navigate' in w ? w.navigate(url) : w))
    return self.clients.openWindow(url)
  }))
})

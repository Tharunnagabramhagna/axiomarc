/* global self, caches, fetch, URL */
/* AxiomArc safe PWA Service Worker:
 * - Caches ONLY the public shell & public curated formula library (/api/formulas/public).
 * - NEVER caches authenticated API responses, exam answer keys, session cookies, or private notebooks.
 */
const CACHE_NAME = 'axiomarc-public-v1'
const PUBLIC_ASSETS = [
  '/',
  '/manifest.webmanifest',
  '/icons/favicon-192x192.png',
]

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches
      .open(CACHE_NAME)
      .then((cache) => cache.addAll(PUBLIC_ASSETS))
      .then(() => self.skipWaiting()),
  )
})

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) =>
        Promise.all(
          keys.filter((k) => k !== CACHE_NAME).map((k) => caches.delete(k)),
        ),
      )
      .then(() => self.clients.claim()),
  )
})

self.addEventListener('fetch', (event) => {
  const req = event.request
  if (req.method !== 'GET') return
  const url = new URL(req.url)
  if (url.origin !== self.location.origin) return

  // Strictly allow offline caching ONLY for the public curated Formula Vault endpoint
  if (url.pathname === '/api/formulas/public') {
    event.respondWith(
      fetch(req)
        .then((res) => {
          if (res.ok) {
            const copy = res.clone()
            caches.open(CACHE_NAME).then((c) => c.put(req, copy))
          }
          return res
        })
        .catch(() => caches.match(req)),
    )
    return
  }

  // Never intercept or cache any other /api/* requests!
  if (url.pathname.startsWith('/api/')) return

  // Network-first for navigation/static shell with safe cache fallback
  event.respondWith(
    fetch(req)
      .then((res) => {
        if (
          res.ok &&
          (url.pathname.startsWith('/assets/') ||
            url.pathname.startsWith('/icons/'))
        ) {
          const copy = res.clone()
          caches.open(CACHE_NAME).then((c) => c.put(req, copy))
        }
        return res
      })
      .catch(() => caches.match(req).then((hit) => hit || caches.match('/'))),
  )
})

// App shell cache: network first, cache as fallback. GitHub API calls are never cached.
const CACHE = "crateboy-pocket-v15";
const SHELL = ["./", "./index.html", "./manifest.webmanifest", "./app.js?v=14", "./fonts/press-start-2p.woff2", "./fonts/vt323.woff2", "./icons/icon-192.png", "./icons/icon-512.png"];
self.addEventListener("install", e => { e.waitUntil(caches.open(CACHE).then(c => c.addAll(SHELL))); self.skipWaiting(); });
self.addEventListener("activate", e => {
  e.waitUntil(caches.keys().then(ks => Promise.all(ks.filter(k => k.startsWith("crateboy-") && k !== CACHE).map(k => caches.delete(k)))));
  self.clients.claim();
});
self.addEventListener("fetch", e => {
  const u = new URL(e.request.url);
  if (e.request.method !== "GET" || u.origin !== location.origin) return;
  const net = fetch(e.request).then(r => { if (r.ok){ const copy = r.clone(); caches.open(CACHE).then(c => c.put(e.request, copy)); } return r; });
  const saved = () => caches.match(e.request);
  // a weak signal must not leave you waiting: after 4 seconds the saved copy opens
  const slow = new Promise(ok => setTimeout(ok, 4000)).then(saved).then(r => r || net);
  e.respondWith(Promise.race([net, slow]).catch(() => saved().then(r => r || caches.match("./index.html"))));
});

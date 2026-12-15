// Tanakh Quiz – offline support. Bump V when you upload a new version.
const V = "tanakh-v19";
const CORE = ["./", "./index.html", "./questions.js", "./manifest.webmanifest", "./icon-192.png", "./icon-512.png", "./apple-touch-icon.png"];
const CDN = /^fonts\.(googleapis|gstatic)\.com$/;

self.addEventListener("install", e => {
  // fresh copies from the server, not from the browser's HTTP cache
  e.waitUntil(caches.open(V).then(c => c.addAll(CORE.map(u => new Request(u, { cache: "reload" })))));
  self.skipWaiting();
});
self.addEventListener("activate", e => {
  e.waitUntil(caches.keys()
    .then(keys => Promise.all(keys.filter(k => k !== V).map(k => caches.delete(k))))
    .then(() => self.clients.claim()));
});
self.addEventListener("fetch", e => {
  const req = e.request;
  if (req.method !== "GET") return;
  const url = new URL(req.url);
  const keep = (res, key) => { if (res && (res.ok || res.type === "opaque")) { const copy = res.clone(); caches.open(V).then(c => c.put(key || req, copy)); } return res; };
  if (url.origin === location.origin) {
    // the game itself (index.html, questions, manifest, icons): always checked with the server when online
    // (cache: "no-cache" revalidates instead of trusting the browser's HTTP cache); the saved copy only when offline.
    // Challenge links (?c=, ?r=) load the same page: it is saved once, without the query, so links never pile up in the cache.
    const key = url.search ? url.origin + url.pathname : req;
    e.respondWith(fetch(req.url, { cache: "no-cache", credentials: "same-origin" }).then(r => keep(r, key)).catch(() =>
      caches.match(req, { ignoreSearch: true }).then(m => m || caches.match("./index.html"))));
  } else if (CDN.test(url.hostname)) {
    // fonts: cached after the first online visit
    e.respondWith(caches.match(req).then(m => m || fetch(req).then(keep)));
  }
});

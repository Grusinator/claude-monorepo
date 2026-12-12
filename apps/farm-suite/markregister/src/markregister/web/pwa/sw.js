// Markregister service worker.
// Pages with farm data are not cached (they are private and must be fresh), with two exceptions:
// the Drift page, so field work can be started with no network, and the camera page (which holds
// no farm data; notekoe.js also fetches it ahead). They are always fetched from the network first;
// the copies are only used offline, and deleted when the login page is shown (see app.js). Orthophoto tiles that have been shown are kept for the map.
// Without network, other page loads fall back to /offline.
const CACHE = "markregister-v5"; // a new name clears the old cache on the phones
const DRIFT = "markregister-drift-v1";
const TILES = "markregister-tiles-v1";
const MAX_TILES = 3000;
const SHELL = ["/offline", "/static/app.css", "/static/icons/icon-192.png"];
// What the Drift page needs; cached when it is used with network.
const DRIFT_FILES = ["/static/app.js", "/static/soegeliste.js", "/static/opdater.js", "/static/drift.js", "/static/notekoe.js", "/static/kamera.js", "/static/vejr.js", "/static/vendor/leaflet/leaflet.js", "/static/vendor/leaflet/leaflet.css"];

self.addEventListener("install", (event) => {
  event.waitUntil(caches.open(CACHE).then((c) => c.addAll(SHELL)).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (event) => {
  const keep = [CACHE, DRIFT, TILES];
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((k) => !keep.includes(k)).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

// Network first; keep a copy in the cache; the copy only when there is no network.
function networkFirst(req, cacheName, key) {
  return fetch(req)
    .then((resp) => {
      if (resp.ok) {
        const copy = resp.clone();
        caches.open(cacheName).then((c) => c.put(key || req, copy));
      }
      return resp;
    })
    .catch(() => caches.open(cacheName).then((c) => c.match(key || req)).then((r) => r || Response.error()));
}

let tilesAdded = 0;
async function trimTiles() {
  const c = await caches.open(TILES);
  const keys = await c.keys();
  for (const k of keys.slice(0, Math.max(0, keys.length - MAX_TILES))) await c.delete(k);
}

self.addEventListener("fetch", (event) => {
  const req = event.request;
  if (req.method !== "GET") return;
  const url = new URL(req.url);
  if (url.origin !== location.origin) return;
  if (req.mode === "navigate") {
    if (url.pathname === "/drift" || url.pathname === "/kamera") {
      // one copy, whatever the year in the address: the last one opened with network
      event.respondWith(
        fetch(req)
          .then((resp) => {
            // only a real Drift page (not a redirect to the login page)
            if (resp.ok && !resp.redirected) {
              const copy = resp.clone();
              caches.open(DRIFT).then((c) => c.put(url.pathname, copy));
            }
            return resp;
          })
          .catch(() => caches.open(DRIFT).then((c) => c.match(url.pathname)).then((r) => r || caches.match("/offline")))
      );
      return;
    }
    event.respondWith(fetch(req).catch(() => caches.match("/offline")));
    return;
  }
  if (SHELL.includes(url.pathname)) {
    // Network first, so a new app.css reaches the phone at once; the cached copy is for offline.
    event.respondWith(networkFirst(req, CACHE));
  } else if (DRIFT_FILES.includes(url.pathname)) {
    event.respondWith(networkFirst(req, DRIFT, url.pathname));
  } else if (url.pathname.startsWith("/kort/luftfoto/")) {
    event.respondWith(
      networkFirst(req, TILES).then((resp) => {  // Response.error() offline when not cached
        if (++tilesAdded % 100 === 0) trimTiles();
        return resp || new Response("", { status: 504 });
      })
    );
  }
});

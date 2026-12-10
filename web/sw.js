// Service worker: makes the web page installable and lets it open offline.
// Network first (so new versions arrive right away); the cache is only used offline or if the site is gone.
const CACHE = "nixie-v1";
const FILES = ["./", "index.html", "manifest.webmanifest", "icon-192.png", "icon-512.png", "icon-maskable-512.png"];

self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(CACHE).then((c) => c.addAll(FILES)));
  self.skipWaiting();
});

self.addEventListener("activate", (e) => {
  e.waitUntil(
    caches.keys().then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
  );
  self.clients.claim();
});

self.addEventListener("fetch", (e) => {
  if (e.request.method !== "GET" || new URL(e.request.url).origin !== location.origin) return;
  // Only good answers replace the cached copy. If the site is gone (404) or the server fails,
  // the cached copy is used, so the installed app keeps working without the web page.
  e.respondWith((async () => {
    const cached = () => caches.match(e.request, { ignoreSearch: true });
    let res;
    try {
      // "no-cache" asks GitHub Pages whether the file has changed (it otherwise lets the browser keep it
      // for 10 minutes), so a new version shows up the first time the app is opened after publishing.
      res = await fetch(e.request, { cache: "no-cache" });
    } catch (err) {
      const c = await cached();
      if (c) return c;
      throw err;
    }
    if (res.ok) {
      const copy = res.clone();
      caches.open(CACHE).then((c) => c.put(e.request, copy));
      return res;
    }
    return (await cached()) || res;
  })());
});

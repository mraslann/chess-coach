/* ChessCoach Minimal Production Service Worker
 *
 * Security & freshness invariants:
 * - Strictly NEVER caches /api or /api/* (100% network-only bypass).
 * - Network-first for HTML navigations; falls back to /offline.html when unreachable.
 * - Cache-first only for immutable Vite /assets/* and static /icons/*.
 */

const SHELL_CACHE = "chesscoach-shell-v1";
const PRECACHE_URLS = [
  "/offline.html",
  "/icons/icon-192.png",
  "/icons/sightline-knight.svg",
];

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches
      .open(SHELL_CACHE)
      .then((cache) => cache.addAll(PRECACHE_URLS))
      .then(() => self.skipWaiting())
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) =>
        Promise.all(
          keys
            .filter((key) => key !== SHELL_CACHE)
            .map((staleKey) => caches.delete(staleKey))
        )
      )
      .then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", (event) => {
  const { request } = event;
  if (request.method !== "GET") {
    return;
  }

  const url = new URL(request.url);
  if (url.origin !== self.location.origin) {
    return;
  }

  // Hard security rule: never intercept or cache /api or /api/* requests.
  if (url.pathname === "/api" || url.pathname.startsWith("/api/")) {
    return;
  }

  // Navigation requests: network-first, warm offline page fallback on network failure.
  if (request.mode === "navigate") {
    event.respondWith(
      fetch(request).catch(async () => {
        const cached = await caches.match("/offline.html");
        return (
          cached ||
          new Response("You're offline — reconnect to reach your ChessCoach server.", {
            status: 503,
            headers: { "Content-Type": "text/plain; charset=utf-8" },
          })
        );
      })
    );
    return;
  }

  // Immutable Vite hashed assets and static icons: cache-first with network populate.
  if (url.pathname.startsWith("/assets/") || url.pathname.startsWith("/icons/")) {
    event.respondWith(
      caches.open(SHELL_CACHE).then(async (cache) => {
        const hit = await cache.match(request);
        if (hit) {
          return hit;
        }
        const response = await fetch(request);
        if (response.ok && response.type === "basic") {
          cache.put(request, response.clone());
        }
        return response;
      })
    );
  }
});

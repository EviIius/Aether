/* Generated with a content-based build ID. No private/API data is cached. */
const CACHE = "workbench-shell-__BUILD__";
const PRECACHE = __PRECACHE__;
self.addEventListener("install", event => {
  event.waitUntil(caches.open(CACHE).then(cache => cache.addAll(PRECACHE)));
});
self.addEventListener("activate", event => {
  event.waitUntil((async () => {
    for (const key of await caches.keys()) {
      if (key.startsWith("workbench-shell-") && key !== CACHE) await caches.delete(key);
    }
    await self.clients.claim();
  })());
});
self.addEventListener("message", event => {
  if (event.data?.type === "SKIP_WAITING") self.skipWaiting();
});
self.addEventListener("fetch", event => {
  const request = event.request;
  const url = new URL(request.url);
  if (request.method !== "GET" || url.origin !== self.location.origin || url.pathname === "/api" || url.pathname.startsWith("/api/") || url.pathname.startsWith("/craft/")) return;
  if (request.mode === "navigate") {
    // Never store navigation responses: a network index can belong to the next
    // build. Offline documents must match this worker's installed asset set.
    event.respondWith(fetch(request).catch(async () => (await caches.open(CACHE)).match("/index.html")));
    return;
  }
  const hashed = /^\/assets\/[^/]+[-.][\w-]{8,}\.(js|css|woff2?)$/.test(url.pathname);
  if (!hashed && !PRECACHE.includes(url.pathname)) return;
  event.respondWith((async () => {
    const cache = await caches.open(CACHE);
    const cached = await cache.match(request);
    if (cached) return cached;
    const response = await fetch(request);
    if (response.ok && response.type === "basic" && !response.redirected) await cache.put(request, response.clone());
    return response;
  })());
});
// Phone notifications. The payload is encrypted for this device; only a same-site
// path is ever opened from one, and a button only calls this app's own /api/.
const call = value =>
  value && (value.method === "POST" || value.method === "DELETE") && typeof value.path === "string" &&
  value.path.startsWith("/api/") && !value.path.includes("..") && !value.path.includes("//")
    ? { method: value.method, path: value.path }
    : null;
// The count on the app icon: how many things wait for you (Home Screen apps on iPhone too).
const badge = async count => {
  try {
    if (count > 0) await self.navigator.setAppBadge?.(count);
    else await self.navigator.clearAppBadge?.();
  } catch {
    /* Not allowed or not supported: the notification still shows. */
  }
};
self.addEventListener("push", event => {
  let data = {};
  try {
    data = event.data ? event.data.json() : {};
  } catch {
    data = {};
  }
  const path = typeof data.url === "string" && data.url.startsWith("/") && !data.url.startsWith("//") ? data.url : "/";
  const calls = {};
  for (const [name, value] of Object.entries(data.calls && typeof data.calls === "object" ? data.calls : {})) {
    if (call(value)) calls[name] = call(value);
  }
  const actions = (Array.isArray(data.actions) ? data.actions : [])
    .filter(action => action && typeof action.title === "string" && calls[action.action])
    .slice(0, 2)
    .map(action => ({ action: action.action, title: action.title }));
  event.waitUntil(Promise.all([
    self.registration.showNotification(typeof data.title === "string" && data.title ? data.title : "Aether", {
      body: typeof data.body === "string" ? data.body : "",
      tag: typeof data.tag === "string" ? data.tag : undefined,
      icon: "/icons/icon-192.png",
      actions,
      data: { url: path, calls, badge: typeof data.badge === "number" },
    }),
    typeof data.badge === "number" ? badge(data.badge) : Promise.resolve(),
  ]));
});
self.addEventListener("notificationclick", event => {
  event.notification.close();
  const data = event.notification.data || {};
  const path = data.url || "/";
  const pressed = event.action && data.calls ? call(data.calls[event.action]) : null;
  event.waitUntil((async () => {
    if (pressed) {
      try {
        const response = await fetch(pressed.path, {
          method: pressed.method,
          credentials: "same-origin",
          headers: pressed.method === "POST" ? { "content-type": "application/json" } : {},
          body: pressed.method === "POST" ? "{}" : undefined,
        });
        if (response.ok) {
          if (data.badge) {
            const inbox = await fetch("/api/inbox", { credentials: "same-origin" });
            if (inbox.ok) await badge((await inbox.json()).count);
          }
          return;
        }
      } catch {
        /* Offline or refused: open the item instead, so nothing is lost. */
      }
    }
    const windows = await self.clients.matchAll({ type: "window", includeUncontrolled: true });
    const open = windows.find(client => new URL(client.url).origin === self.location.origin);
    if (open) {
      await open.focus();
      open.postMessage({ type: "OPEN", url: path });
      return;
    }
    await self.clients.openWindow(path);
  })());
});

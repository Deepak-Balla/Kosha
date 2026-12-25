{% load static %}// Only the shell (styles, scripts, font, icons) is stored on the device. Pages with money in them never are.
const CACHE = "kosha-{{ stamp }}";
const SHELL = ["{% url 'offline' %}", "{% static 'css/kosha.css' %}", "{% static 'js/kosha.js' %}", "{% static 'js/early.js' %}", "{% static 'fonts/anek-latin.woff2' %}", "{% static 'img/icons.svg' %}"];
self.addEventListener("install", (e) => e.waitUntil(caches.open(CACHE).then((c) => c.addAll(SHELL)).then(() => self.skipWaiting())));
self.addEventListener("activate", (e) => e.waitUntil(caches.keys().then((ks) => Promise.all(ks.filter((k) => k !== CACHE).map((k) => caches.delete(k)))).then(() => self.clients.claim())));
self.addEventListener("fetch", (e) => {
  if (e.request.method !== "GET") return;
  if (e.request.mode === "navigate") e.respondWith(fetch(e.request).catch(() => caches.match("{% url 'offline' %}")));
  else if (new URL(e.request.url).pathname.startsWith("/static/")) e.respondWith(fetch(e.request).catch(() => caches.match(e.request)));
});
// Alerts sent by companion/devices.py. They never carry amounts.
self.addEventListener("push", (e) => {
  let m = {};
  try { m = e.data.json(); } catch { /* an empty push */ }
  e.waitUntil(self.registration.showNotification(m.title || "Kosha", { body: m.body || "", tag: m.tag || "kosha", icon: "{% static 'img/icon-192.png' %}", badge: "{% static 'img/icon-192.png' %}", data: { url: m.url || "/" } }));
});
self.addEventListener("notificationclick", (e) => {
  e.notification.close();
  const url = new URL(e.notification.data?.url || "/", location.origin), target = url.origin === location.origin ? url.href : location.origin + "/";
  e.waitUntil(self.clients.matchAll({ type: "window", includeUncontrolled: true }).then((open) => {
    const tab = open.find((c) => !new URL(c.url).pathname.startsWith("/widget/"));
    return tab ? tab.focus().then((t) => t.navigate(target)).catch(() => self.clients.openWindow(target)) : self.clients.openWindow(target);
  }));
});

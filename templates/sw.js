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

// Service worker mínimo para habilitar la instalación PWA de Parley.
// No cachea respuestas: Parley necesita el servidor local activo para funcionar.
self.addEventListener("install", () => {
  self.skipWaiting();
});

self.addEventListener("activate", (event) => {
  event.waitUntil(self.clients.claim());
});

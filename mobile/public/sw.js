// The web app's service worker: shows the tickets the server pushes (Web Push,
// the declarative format of followapp/server/webpush.py) and opens the ticket on
// a tap. iOS 18.4+ shows a declarative message even without this worker.

self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (event) => event.waitUntil(self.clients.claim()));

self.addEventListener("push", (event) => {
  let message = {};
  try {
    message = event.data ? event.data.json() : {};
  } catch (error) {
    message = {};
  }
  const notification = message.notification || {};
  // Chinese on purpose: the app's name, shown when a message carries no title
  event.waitUntil(self.registration.showNotification(notification.title || "跟仓助手", {
    body: notification.body || "",
    tag: notification.tag,
    icon: "/icon-192.png",
    badge: "/icon-192.png",
    data: { url: notification.navigate || "/" },
  }));
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const url = (event.notification.data && event.notification.data.url) || "/";
  event.waitUntil(self.clients.matchAll({ type: "window", includeUncontrolled: true }).then((windows) => {
    for (const client of windows) {
      if ("navigate" in client) {
        return client.navigate(url).then((opened) => (opened || client).focus());
      }
    }
    return self.clients.openWindow(url);
  }));
});

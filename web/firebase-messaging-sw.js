// 푸시 알림을 받는 서비스 워커.
// Firebase SDK 를 넣지 않고 push 이벤트를 직접 받아 알림을 띄운다.
// (iOS 는 push 를 받고 알림을 띄우지 않으면 권한을 거둘 수 있어서, 받은 push 는 항상 알림으로 표시)
// 실제 아이폰 홈 화면 앱에서 동작하는지는 기기에서 확인 필요.
self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (e) => e.waitUntil(self.clients.claim()));

self.addEventListener("push", (event) => {
  let payload = {};
  try { payload = event.data ? event.data.json() : {}; } catch { payload = { notification: { body: event.data?.text() } }; }
  const n = payload.notification || {};
  const data = payload.data || {};
  const title = n.title || data.title || "봉원이 취뽀 도우미♥";
  const link = payload.fcmOptions?.link || data.link || "/";
  event.waitUntil(self.registration.showNotification(title, {
    body: n.body || data.body || "",
    icon: n.icon || "/icons/icon-192.png",
    data: { link },
  }));
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const link = event.notification.data?.link || "/";
  event.waitUntil(clients.matchAll({ type: "window", includeUncontrolled: true }).then((list) => {
    for (const c of list) { if ("focus" in c) return c.focus(); }
    return clients.openWindow(link);
  }));
});

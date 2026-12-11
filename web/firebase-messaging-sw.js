// 푸시 알림을 받는 서비스 워커.
// Firebase SDK 를 넣지 않고 push 이벤트를 직접 받아 알림을 띄운다.
// (iOS 는 push 를 받고 알림을 띄우지 않으면 권한을 거둘 수 있어서, 받은 push 는 항상 알림으로 표시)
//
// 알림 버튼(❤️ 찜 / 🙅 관심없음): 안드로이드·PC 크롬에서는 알림에 버튼이 보인다.
// 아이폰(iOS) 웹 알림은 버튼을 지원하지 않아서, 알림을 누르면 그 공고 화면이 열리고 거기서 고른다.
// sw.js 가 importScripts 로 이 파일을 불러온다(설치·캐시는 sw.js 담당).

self.addEventListener("push", (event) => {
  let payload = {};
  try { payload = event.data ? event.data.json() : {}; } catch { payload = { notification: { body: event.data?.text() } }; }
  const n = payload.notification || {};
  const data = payload.data || {};
  const title = data.title || n.title || "봉원이 취뽀 도우미❤️";
  const pid = data.posting_id || "";
  const link = pid ? `/?p=${encodeURIComponent(pid)}` : (payload.fcmOptions?.link || data.link || "/");
  event.waitUntil(self.registration.showNotification(title, {
    body: data.body || n.body || "",
    icon: "/icons/icon-192.png",
    badge: "/icons/icon-192.png",
    tag: pid ? `p-${pid}` : undefined,
    data: { link, pid },
    actions: pid ? [{ action: "like", title: "❤️ 찜" }, { action: "skip", title: "🙅 관심없음" }] : [],
  }));
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const d = event.notification.data || {};
  let link = d.link || "/";
  if (d.pid && (event.action === "like" || event.action === "skip")) link += `&act=${event.action}`;
  const url = new URL(link, self.location.origin).href;
  event.waitUntil(clients.matchAll({ type: "window", includeUncontrolled: true }).then(async (list) => {
    for (const c of list) {
      if ("focus" in c) {
        try { if ("navigate" in c) await c.navigate(url); } catch {}
        return c.focus();
      }
    }
    return clients.openWindow(url);
  }));
});

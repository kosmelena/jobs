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
  // 공고 알림은 제목을 비우고 본문에 '공고 제목 / 회사·소재지·적합도'를 담아 보낸다(아이폰이 제목을 한 줄로 잘라서)
  const title = "title" in data ? data.title : (n.title || "봉원이 취뽀 도우미❤️");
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

// 아이폰은 이미 열린 앱을 '앞으로 가져오기'만 하고 주소를 바꾸지 않는 경우가 있다.
// 그래서 (1) 열려 있는 앱에 직접 메시지로 알려 주고 (2) 열어 둘 공고 ID를 캐시에 적어 둬서
// 앱이 켜지거나 화면에 돌아올 때 꺼내 쓰게 한다. 주소(/?p=)도 함께 쓴다.
const PENDING_CACHE = "pending-open";
async function rememberPending(pid, act) {
  const c = await caches.open(PENDING_CACHE);
  await c.put("/__pending", new Response(JSON.stringify({ pid, act, at: Date.now() })));
}

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const n = event.notification;
  const d = n.data || {};
  const pid = d.pid || (n.tag && n.tag.startsWith("p-") ? n.tag.slice(2) : "");
  const act = event.action === "like" || event.action === "skip" ? event.action : "";
  const url = new URL(pid ? `/?p=${encodeURIComponent(pid)}${act ? `&act=${act}` : ""}` : (d.link || "/"), self.location.origin).href;
  event.waitUntil((async () => {
    if (pid) await rememberPending(pid, act);
    const list = await clients.matchAll({ type: "window", includeUncontrolled: true });
    for (const c of list) {
      if ("focus" in c) {
        if (pid) c.postMessage({ type: "open-posting", pid, act });
        return c.focus();
      }
    }
    return clients.openWindow(url);
  })());
});

// 앱 화면 파일 캐시(오프라인에서도 껍데기는 열리게). 공고 데이터는 캐시하지 않는다.
// 같은 주소 범위(/)에는 서비스 워커가 하나만 살 수 있어서, 푸시 알림 처리도 여기서 함께 불러온다.
importScripts("/firebase-messaging-sw.js");
const CACHE = "shell-v25";
const SHELL = ["/", "/index.html", "/style.css", "/app.js", "/manifest.webmanifest", "/icons/icon-192.png"];
self.addEventListener("install", (e) => { e.waitUntil(caches.open(CACHE).then((c) => c.addAll(SHELL))); self.skipWaiting(); });
self.addEventListener("activate", (e) => {
  e.waitUntil(caches.keys().then((keys) => Promise.all(keys.filter((k) => k !== CACHE && k !== "pending-open").map((k) => caches.delete(k)))));
  self.clients.claim();
});
self.addEventListener("fetch", (e) => {
  const url = new URL(e.request.url);
  if (e.request.method !== "GET" || url.origin !== location.origin) return;
  // 네트워크 우선, 실패 시 캐시
  e.respondWith(fetch(e.request).then((r) => {
    const copy = r.clone(); caches.open(CACHE).then((c) => c.put(e.request, copy)); return r;
  }).catch(() => caches.match(e.request)));
});

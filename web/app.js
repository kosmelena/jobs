// 봉원이 취뽀 도우미♥ PWA — 1단계(시험 단계)
// Firebase SDK 는 공식 CDN(gstatic)에서 불러온다. 버전은 SDK_VERSION 한 곳에서 관리.
const SDK_VERSION = "13.5.0";
const sdk = (name) => `https://www.gstatic.com/firebasejs/${SDK_VERSION}/firebase-${name}.js`;

const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const show = (id, on = true) => { $(id).hidden = !on; };

const TAB_NOTICE = {
  candidate: "🧪 시험 단계: 지역·키워드로만 1차로 거른 후보예요. 실제 전기 기술직인지 AI 판정(2단계)은 아직 하지 않아요.",
  needs_review: "🔍 근무지나 직무를 알 수 없어서 원문 확인이 필요한 공고예요. 통합공채는 첨부 모집표를 확인해 주세요.",
  excluded: "🙅 1차에서 제외된 공고예요. 잘못 제외된 게 있는지 점검용으로 보여줘요.",
};
const CHEERS = ["좋은 소식이 곧 올 거예요 🍀", "봉원이의 빛나는 커리어를 응원해요 ✨", "차근차근, 반드시 붙을 거예요 🔌", "오늘의 공고, 꼼꼼히 챙겨볼게요 📋", "합격 소식 기다릴게요 🎉"];
const SUM_TITLE = { candidate: "봉원이님의 새 공고", needs_review: "확인이 필요한 공고", excluded: "1차에서 제외된 공고" };
const PUBLIC_SOURCES = new Set(["alio", "cleaneye", "gojobs", "gyeongnam"]);
const REGION_LABEL = { core: "핵심지역", adjacent: "인접지역", unknown: "근무지 확인 필요", out: "대상 외" };
const SOURCE_LABEL = { alio: "잡알리오", cleaneye: "클린아이", gojobs: "나라일터", gyeongnam: "경남 일자리정보", saramin: "사람인", giba: "경남일자리포털", work24: "고용24" };

// 채용 사이트가 알려 준 등록·수정 시각 → "12/11 16시08분 수정" (사이트가 날짜만 주면 "12/11 등록")
function fmtKst(t, withTime) {
  const d = new Date(t); if (isNaN(d)) return "";
  const p = Object.fromEntries(new Intl.DateTimeFormat("ko-KR", { timeZone: "Asia/Seoul", month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit", hourCycle: "h23" }).formatToParts(d).map((x) => [x.type, x.value]));
  return withTime ? `${p.month}/${p.day} ${p.hour}시${p.minute}분` : `${p.month}/${p.day}`;
}
function siteUpdated(r) {
  const t = r.site_updated; if (!t) return "";
  const hasTime = t.includes("T");
  const txt = hasTime ? fmtKst(t + ":00+09:00", true) : `${Number(t.slice(5, 7))}/${Number(t.slice(8, 10))}`;
  return `${txt}${r.site_updated_kind ? " " + r.site_updated_kind : ""}`;
}

let fb = {}; let cfg; let user = null; let current = "candidate"; let rows = [];

async function boot() {
  try {
    cfg = await import("./firebase-config.js");
    if (!cfg.firebaseConfig?.apiKey) throw new Error("empty");
  } catch {
    show("setup-needed"); return;
  }
  const [{ initializeApp }, auth, fs] = await Promise.all([import(sdk("app")), import(sdk("auth")), import(sdk("firestore"))]);
  fb.app = initializeApp(cfg.firebaseConfig);
  fb.auth = auth; fb.fs = fs;
  fb.authInst = auth.getAuth(fb.app);
  fb.db = fs.getFirestore(fb.app);

  if ("serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js").catch(() => {});

  auth.onAuthStateChanged(fb.authInst, (u) => {
    user = u;
    show("login", !u); show("app", !!u);
    if (u) { selectTab("candidate"); }
  });

  $("login-form").addEventListener("submit", async (e) => {
    e.preventDefault(); $("login-error").textContent = "";
    try { await auth.signInWithEmailAndPassword(fb.authInst, $("email").value, $("password").value); }
    catch (err) {
      const why = {
        "auth/invalid-credential": "이메일 또는 비밀번호가 맞지 않아요(또는 Firebase에 등록되지 않은 계정).",
        "auth/wrong-password": "비밀번호가 맞지 않아요.",
        "auth/user-not-found": "Firebase에 등록되지 않은 이메일이에요.",
        "auth/operation-not-allowed": "Firebase에서 이메일/비밀번호 로그인이 꺼져 있어요.",
        "auth/too-many-requests": "시도가 너무 많아 잠시 막혔어요. 몇 분 뒤 다시 해 주세요.",
        "auth/unauthorized-domain": "이 주소가 Firebase 승인 도메인에 없어요.",
      }[err.code] || "";
      $("login-error").textContent = `로그인 실패 (${err.code || err.message}) ${why}`;
    }
  });
  $("logout").addEventListener("click", () => auth.signOut(fb.authInst));
  document.querySelectorAll(".tabs button").forEach((b) => b.addEventListener("click", () => selectTab(b.dataset.tab)));
  $("sort").addEventListener("change", render);
  $("region").addEventListener("change", render);
  $("push-enable").addEventListener("click", enablePush);
}

function selectTab(tab) {
  current = tab;
  document.querySelectorAll(".tabs button").forEach((b) => b.classList.toggle("active", b.dataset.tab === tab));
  show("detail", false);
  const isSettings = tab === "settings";
  show("list-view", !isSettings); show("settings", isSettings);
  if (isSettings) { loadSettings(); return; }
  $("tab-notice").textContent = TAB_NOTICE[tab];
  loadList(tab);
}

async function loadList(status) {
  const { collection, query, where, orderBy, limit, getDocs } = fb.fs;
  $("list").innerHTML = '<li class="muted center">불러오는 중…</li>';
  try {
    const q = query(collection(fb.db, "postings"), where("filter_status", "==", status), orderBy("first_seen", "desc"), limit(200));
    const snap = await getDocs(q);
    rows = snap.docs.map((d) => ({ id: d.id, ...d.data() }));
    render();
  } catch (err) {
    $("list").innerHTML = `<li class="error">불러오기 실패: ${esc(err.code || err.message)}<br><span class="small">권한이 없다면 README의 'allowedUsers 등록'을 확인해 주세요.</span></li>`;
  }
}

function daysLeft(deadline) {
  if (!deadline) return null;
  const end = new Date(deadline + "T23:59:59+09:00");
  return Math.ceil((end - Date.now()) / 86400000);
}

function render() {
  const sort = $("sort").value; const region = $("region").value;
  let list = rows.filter((r) => !region || r.region_status === region);
  if (sort === "deadline") list = [...list].sort((a, b) => (a.deadline || "9999").localeCompare(b.deadline || "9999"));
  show("empty", list.length === 0);
  const today = new Intl.DateTimeFormat("sv-SE", { timeZone: "Asia/Seoul" }).format(new Date());
  const isToday = (t) => t && new Intl.DateTimeFormat("sv-SE", { timeZone: "Asia/Seoul" }).format(new Date(t)) === today;
  const fresh = list.filter((r) => isToday(r.first_seen)).length;
  const soon = list.filter((r) => { const d = daysLeft(r.deadline); return d !== null && d >= 0 && d <= 3; }).length;
  $("sum-title").textContent = SUM_TITLE[current] || "공고";
  $("sum-count").textContent = `${list.length}건`;
  $("sum-delta").innerHTML = current === "candidate"
    ? `<span class="up">▲ 오늘 ${fresh}건 새로 찾았어요</span>${soon ? ` <span class="soon">⏰ 마감 임박 ${soon}건</span>` : ""}`
    : `<span class="muted">${current === "needs_review" ? "원문을 한 번 확인해 주세요 🙏" : "혹시 잘못 빠진 공고가 있는지 점검용이에요 👀"}</span>`;
  show("banner", current === "candidate");
  $("hero-cheer").textContent = CHEERS[new Date().getDate() % CHEERS.length];
  $("sec-title").textContent = { candidate: "✨ 새로 들어온 공고", needs_review: "🔍 확인이 필요한 공고", excluded: "🙅 제외된 공고" }[current] || "공고";
  $("list").innerHTML = list.map((r) => {
    const d = daysLeft(r.deadline);
    const dl = r.deadline ? `<span class="chip ${d !== null && d <= 2 ? "hot" : ""}">⏰ ${esc(r.deadline.slice(5).replace("-", "/"))} 마감${d !== null && d >= 0 ? ` · D-${d}` : d < 0 ? " · 마감됨" : ""}</span>` : '<span class="chip">⏰ 마감일 미기재</span>';
    const reg = r.matched_region ? esc(r.matched_region) : REGION_LABEL[r.region_status] || "근무지 확인 필요";
    const kws = (r.matched_keywords || []).slice(0, 2).map((k) => `<span class="chip ok">⚡ ${esc(k)}</span>`).join("");
    const pill = d === null ? '<span class="pill gray">상시</span>' : d < 0 ? '<span class="pill gray">마감</span>' : `<span class="pill ${d <= 3 ? "sun" : "mint"}">D-${d}</span>`;
    const av = PUBLIC_SOURCES.has(r.sources?.[0]?.source) ? "🏛️" : "🏢";
    return `<li class="item" data-id="${esc(r.id)}">
      <div class="row"><span class="avatar">${av}</span><div class="body"><div class="co">${esc(r.company || "기관명 미기재")} · ${esc((r.sources || []).map((s) => SOURCE_LABEL[s.source] || s.source).join(", "))}${siteUpdated(r) ? ` · ${esc(siteUpdated(r))}` : ""}</div>
      <div class="ti">${esc(r.title)}</div></div>${pill}</div>
      <div class="meta"><span class="chip ${r.region_status === "unknown" ? "warn" : "region"}">📍 ${reg}</span>${dl}${kws}${r.is_unified_recruit ? '<span class="chip warn">📎 통합공채·첨부 확인</span>' : ""}</div>
    </li>`;
  }).join("");
  document.querySelectorAll(".item").forEach((li) => li.addEventListener("click", () => openDetail(li.dataset.id)));
}

function openDetail(id) {
  const r = rows.find((x) => x.id === id); if (!r) return;
  const v = (x) => (x ? esc(x) : '<span class="muted">미기재</span>');
  const links = (r.sources || []).filter((s) => s.url);
  const main = r.url || links[0]?.url;
  $("detail").innerHTML = `
    <button class="secondary" id="back">← 목록으로</button>
    <h2 style="margin-top:12px">${esc(r.title)}</h2>
    <dl>
      <dt>기관·회사</dt><dd>${v(r.company)}</dd>
      <dt>모집분야</dt><dd>${v(r.job_field)}</dd>
      <dt>근무지</dt><dd>${v(r.work_region)}${r.region_basis && r.region_basis !== "근무지" ? ` <span class="chip">${esc(r.region_basis)} 판단</span>` : ""} ${r.region_status === "unknown" ? '<span class="chip warn">확인 필요</span>' : ""}</dd>
      <dt>마감일</dt><dd>${v(r.deadline)}</dd>
      <dt>경력</dt><dd>${v(r.career)}</dd>
      <dt>고용형태</dt><dd>${v(r.employment_type)}</dd>
      <dt>급여</dt><dd>${v(r.salary)}</dd>
      <dt>1차 결과</dt><dd>${v(r.filter_reason)}</dd>
      <dt>직무 판정</dt><dd><span class="muted">미판정 (2단계에서 AI 판정 예정)</span></dd>
      <dt>출처</dt><dd>${(r.sources || []).map((s) => esc(SOURCE_LABEL[s.source] || s.source)).join(", ")}</dd>
      <dt>사이트 날짜</dt><dd>${siteUpdated(r) ? esc(siteUpdated(r)) : '<span class="muted">사이트가 날짜를 주지 않음</span>'}</dd>
      <dt>앱이 찾은 때</dt><dd>${r.first_seen ? esc(fmtKst(r.first_seen, true)) : "-"}</dd>
    </dl>
    ${r.summary ? `<details><summary>출처가 제공한 내용</summary><p class="small" style="white-space:pre-wrap">${esc(r.summary)}</p></details>` : ""}
    ${main ? `<a class="button" href="${esc(main)}" target="_blank" rel="noopener noreferrer">채용공고 확인하기 👉</a>` : '<p class="notice">원문 링크가 없어요. 원문 확인 필요.</p>'}
    ${links.length > 1 ? links.map((s) => `<a href="${esc(s.url)}" target="_blank" rel="noopener noreferrer" class="small">${esc(SOURCE_LABEL[s.source] || s.source)}에서 보기</a>`).join(" · ") : ""}
  `;
  show("list-view", false); show("detail", true);
  $("back").addEventListener("click", () => { show("detail", false); show("list-view", true); });
  window.scrollTo(0, 0);
}

async function loadSettings() {
  updatePushStatus();
  const { collection, getDocs } = fb.fs;
  try {
    const snap = await getDocs(collection(fb.db, "source_state"));
    $("source-state").innerHTML = snap.docs.map((d) => {
      const s = d.data();
      const st = { ok: "정상", error: "실패", disabled: "비활성" }[s.last_status] || s.last_status || "-";
      return `<li><b>${esc(s.label || d.id)}</b> — ${esc(st)}${s.verified ? "" : ' <span class="chip warn">API 확인 필요</span>'}<br>
        <span class="muted">마지막 성공 ${esc(s.last_success || "없음")}${s.last_error ? ` · 오류: ${esc(s.last_error)}` : ""}</span></li>`;
    }).join("") || '<li class="muted">아직 수집 기록이 없어요.</li>';
  } catch (err) {
    $("source-state").innerHTML = `<li class="error">불러오기 실패: ${esc(err.code || err.message)}</li>`;
  }
}

function isStandalone() { return window.matchMedia("(display-mode: standalone)").matches || navigator.standalone === true; }

async function updatePushStatus() {
  const el = $("push-status");
  if (!("Notification" in window)) {
    el.textContent = isStandalone() ? "이 기기/브라우저는 웹 알림을 지원하지 않아요." : "홈 화면에 추가한 뒤 홈 화면 아이콘으로 열어 주세요.";
    return;
  }
  el.textContent = { granted: "알림 허용됨", denied: "알림이 거부됨 — 아이폰 설정 > 알림에서 이 앱을 허용해 주세요", default: "아직 알림을 켜지 않았어요" }[Notification.permission];
}

async function enablePush() {
  const el = $("push-status");
  try {
    if (!("Notification" in window)) { updatePushStatus(); return; }
    if (!cfg.vapidKey) { el.textContent = "설정 필요: firebase-config.js 의 vapidKey 가 비어 있어요."; return; }
    const perm = await Notification.requestPermission();
    if (perm !== "granted") { updatePushStatus(); return; }
    const msg = await import(sdk("messaging"));
    if (!(await msg.isSupported())) { el.textContent = "이 환경에서는 Firebase 웹 푸시가 지원되지 않아요(확인 필요)."; return; }
    const reg = await navigator.serviceWorker.register("/firebase-messaging-sw.js");
    const token = await msg.getToken(msg.getMessaging(fb.app), { vapidKey: cfg.vapidKey, serviceWorkerRegistration: reg });
    if (!token) { el.textContent = "푸시 토큰을 받지 못했어요(확인 필요)."; return; }
    const { doc, setDoc, serverTimestamp } = fb.fs;
    await setDoc(doc(fb.db, "devices", user.uid), { token, ua: navigator.userAgent.slice(0, 200), updated: serverTimestamp() });
    el.textContent = "알림 등록 완료. GitHub에서 test-push 를 실행하면 테스트 알림이 와요.";
  } catch (err) {
    el.textContent = `알림 등록 실패: ${err.code || err.message}`;
  }
}

boot();

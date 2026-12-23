// 봉원이 취뽀 도우미❤️ PWA — 1단계(시험 단계)
// Firebase SDK 는 공식 CDN(gstatic)에서 불러온다. 버전은 SDK_VERSION 한 곳에서 관리.
const SDK_VERSION = "13.5.0";
const sdk = (name) => `https://www.gstatic.com/firebasejs/${SDK_VERSION}/firebase-${name}.js`;

const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const show = (id, on = true) => { $(id).hidden = !on; };

// 앱을 열 때마다 띄우는 응원 한마디 (w = 나올 확률 비중, '사랑해'가 제일 자주)
const CHEERS = [
  { e: "❤️", t: "자기야 사랑해", w: 6 },
  { e: "🐢", t: "천천히 해보자" },
  { e: "📣", t: "언제나 응원할게" },
  { e: "☕", t: "급할 필요 없는 거 알지?" },
  { e: "🍚", t: "안되면 내가 먹여 살린다\n<small>From 허가장</small>" },
  { e: "🌌", t: "우주가 팽창하는 만큼\n오늘도 더 사랑해." },
  { e: "🪐", t: "이 광활한 우주에\n봉원이 자리 하나 없겠어?" },
  { e: "💑", t: "새로운 채용공고는 없어도\n여자친구는 있다." },
  { e: "💘", t: "취뽀보다 중요한 것:\n허인경과의 연애" },
  { e: "🤝", t: "걱정은 나랑 반씩 나눠 갖자." },
  { e: "🫂", t: "어떤 선택을 하든\n난 자기 편인 거 알지?" },
  { e: "🚶", t: "조급해하지 말고,\n우리 천천히 가자." },
  { e: "🌷", t: "자기가 행복하게 일할 수 있는\n곳을 찾았으면 좋겠어." },
  { e: "🍀", t: "마음에 드는 곳이 나올 때까지\n천천히!" },
  { e: "🌿", t: "서두르지 않아도 돼." },
  { e: "🌙", t: "오늘 꼭 찾지 않아도 괜찮아." },
  { e: "⏳", t: "오래 걸려도 괜찮아." },
  { e: "🐚", t: "New! 허인경 우렁각시\n상시채용(1명)" },
  { e: "⚡", t: "전기의 축복이 김봉원에게 내리소서,\n신의 직장이 나타날지니..." },
];
// 맨 위 큰 숫자 앞 글자 (예: "✨ New 11건")
const SUM_LABEL = { candidate: "✨ New", liked: "❤️ 찜", skipped: "🙅 관심없음" };
// 목록 하트: 비어 있는 빨간 테두리 하트, 누르면 빨갛게 채워짐(.on)
const HEART_SVG = '<svg viewBox="0 0 24 24" width="26" height="26" aria-hidden="true"><path d="M12 20.6l-1.3-1.2C5.6 14.8 2.5 12 2.5 8.6 2.5 5.8 4.7 3.6 7.5 3.6c1.6 0 3.1.7 4.5 2 1.4-1.3 2.9-2 4.5-2 2.8 0 5 2.2 5 5 0 3.4-3.1 6.2-8.2 10.8L12 20.6z"/></svg>';
const PUBLIC_SOURCES = new Set(["alio", "cleaneye", "gojobs", "gyeongnam"]);
const REGION_LABEL = { core: "핵심지역", adjacent: "인접지역", unknown: "근무지 확인 필요", out: "대상 외" };
const SOURCE_LABEL = { alio: "잡알리오", cleaneye: "클린아이", gojobs: "나라일터", gyeongnam: "경남 일자리정보", saramin: "사람인", giba: "경남일자리포털", work24: "고용24", incruit: "인크루트", saramin_mail: "사람인 메일링" };

// 채용 사이트가 알려 준 등록·수정 시각 → "12/11 16시08분" (사이트가 날짜만 주면 "12/11")
function fmtKst(t, withTime) {
  const d = new Date(t); if (isNaN(d)) return "";
  const p = Object.fromEntries(new Intl.DateTimeFormat("ko-KR", { timeZone: "Asia/Seoul", month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit", hourCycle: "h23" }).formatToParts(d).map((x) => [x.type, x.value]));
  return withTime ? `${p.month}/${p.day} ${p.hour}시${p.minute}분` : `${p.month}/${p.day}`;
}
function siteUpdated(r) {
  const t = r.site_updated; if (!t) return "";
  const hasTime = t.includes("T");
  const txt = hasTime ? fmtKst(t + ":00+09:00", true) : `${Number(t.slice(5, 7))}/${Number(t.slice(8, 10))}`;
  return txt;
}

let fb = {}; let cfg; let user = null; let current = "candidate"; let rows = [];
let marks = {};   // 공고ID → { s: "like" | "skip", at }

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
    if (u) { Promise.all([loadMarks(), loadMyProfile()]).then(handleDeepLink); showWelcome(); }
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
  $("profile-form").addEventListener("submit", saveProfile);
  bindModals();
}

function selectTab(tab) {
  current = tab;
  document.querySelectorAll(".tabs button").forEach((b) => b.classList.toggle("active", b.dataset.tab === tab));
  show("detail", false);
  const isSettings = tab === "settings";
  show("list-view", !isSettings); show("settings", isSettings);
  if (isSettings) { loadSettings(); return; }
  loadList(tab);
}

// ── 처음 열 때 사용법, 열 때마다 응원 팝업 ──
let welcomed = false;
function openModal(id) { show(id, true); document.body.classList.add("modal-open"); }
function closeModal(id) { show(id, false); if (document.querySelectorAll(".modal:not([hidden])").length === 0) document.body.classList.remove("modal-open"); }
function pickCheer() {
  const total = CHEERS.reduce((a, c) => a + (c.w || 1), 0);
  let r = Math.random() * total;
  for (const c of CHEERS) { if ((r -= (c.w || 1)) < 0) return c; }
  return CHEERS[0];
}
function showCheer() {
  const c = pickCheer();
  $("cheer-emoji").textContent = c.e;
  $("cheer-text").innerHTML = esc(c.t).replaceAll("\n", "<br>").replace("&lt;small&gt;", "<small>").replace("&lt;/small&gt;", "</small>");
  openModal("cheer");
}
function showWelcome() {
  if (welcomed) return; welcomed = true;
  if (new URLSearchParams(location.search).get("p")) return;   // 알림을 눌러 들어온 경우엔 바로 공고를 보여 준다
  if (localStorage.getItem("guideHidden") === "1") showCheer(); else openModal("guide");
}
function bindModals() {
  $("guide-close").addEventListener("click", () => { closeModal("guide"); showCheer(); });
  $("guide-never").addEventListener("click", () => { localStorage.setItem("guideHidden", "1"); closeModal("guide"); showCheer(); });
  $("guide-open").addEventListener("click", () => openModal("guide"));
  $("cheer").addEventListener("click", () => closeModal("cheer"));   // 아무 데나 누르면 닫힘
  $("del-yes").addEventListener("click", () => confirmDelete(true));
  $("del-no").addEventListener("click", () => confirmDelete(false));
  document.querySelectorAll(".modal:not(#cheer):not(#del)").forEach((m) => m.addEventListener("click", (e) => { if (e.target === m) m.querySelector(".sheet button")?.click(); }));
  $("del").addEventListener("click", (e) => { if (e.target === $("del")) confirmDelete(false); });   // 바깥 누르면 취소
}

// ── 찜·관심없음 ──
async function loadMarks() {
  const { doc, getDoc } = fb.fs;
  try {
    const snap = await getDoc(doc(fb.db, "marks", user.uid));
    marks = (snap.exists() && snap.data().items) || {};
  } catch { marks = {}; }
}
const markOf = (id) => marks[id]?.s || null;
async function setMark(id, s) {
  const { doc, setDoc, serverTimestamp, deleteField } = fb.fs;
  if (s) marks[id] = { s, at: new Date().toISOString() }; else delete marks[id];
  try {
    await setDoc(doc(fb.db, "marks", user.uid), { items: { [id]: s ? { s, at: serverTimestamp() } : deleteField() } }, { merge: true });
    toast(s === "del" ? "🗑️ 삭제했어요" : s === "like" ? "❤️ 보관함에 담았어요" : s === "skip" ? "🙅 관심없음으로 넘겼어요" : "↩️ 새 공고로 되돌렸어요");
  } catch (err) { toast(`저장 실패: ${err.code || err.message}`); }
}
function toast(msg) {
  let t = $("toast");
  if (!t) { t = document.createElement("div"); t.id = "toast"; t.className = "toast"; document.body.appendChild(t); }
  t.textContent = msg; t.classList.add("on");
  clearTimeout(toast._h); toast._h = setTimeout(() => t.classList.remove("on"), 1800);
}

// 알림을 눌러 들어온 경우: /?p=공고ID(&act=like|skip)
async function handleDeepLink() {
  const q = new URLSearchParams(location.search);
  let pid = q.get("p"); let act = q.get("act");
  history.replaceState(null, "", "/");
  selectTab("candidate");
  const pending = await takePending();
  if (!pid && pending) { pid = pending.pid; act = pending.act; }
  if (pid) await openFromNotification(pid, act);
  // 앱이 이미 열려 있을 때 알림을 누른 경우
  navigator.serviceWorker?.addEventListener("message", (e) => {
    if (e.data?.type === "open-posting") { takePending(); openFromNotification(e.data.pid, e.data.act); }
  });
  document.addEventListener("visibilitychange", async () => {
    if (document.visibilityState !== "visible" || !user) return;
    const p = await takePending();
    if (p) openFromNotification(p.pid, p.act);
  });
}

// 알림을 누를 때 서비스 워커가 적어 둔 '열어 줄 공고'를 꺼낸다(2분 안의 것만)
async function takePending() {
  try {
    const c = await caches.open("pending-open");
    const r = await c.match("/__pending");
    if (!r) return null;
    await c.delete("/__pending");
    const v = await r.json();
    return Date.now() - (v.at || 0) < 120000 ? v : null;
  } catch { return null; }
}

let lastOpened = { pid: null, at: 0 };
async function openFromNotification(pid, act) {
  if (lastOpened.pid === pid && Date.now() - lastOpened.at < 3000) return;  // 같은 알림으로 두 번 열리지 않게
  lastOpened = { pid, at: Date.now() };
  if (act === "like" || act === "skip") await setMark(pid, act);
  if (!$("detail").hidden) { show("detail", false); show("list-view", true); document.body.classList.remove("detail-open"); }
  await openDetailById(pid);
}

async function fetchByIds(ids) {
  const { collection, query, where, documentId, getDocs } = fb.fs;
  const out = [];
  for (let i = 0; i < ids.length; i += 30) {
    const snap = await getDocs(query(collection(fb.db, "postings"), where(documentId(), "in", ids.slice(i, i + 30))));
    snap.docs.forEach((d) => out.push({ id: d.id, ...d.data() }));
  }
  return out;
}

async function loadList(tab) {
  const { collection, query, where, orderBy, limit, getDocs } = fb.fs;
  $("list").innerHTML = '<li class="muted center">불러오는 중…</li>';
  try {
    if (tab === "candidate") {
      const q = query(collection(fb.db, "postings"), where("filter_status", "==", "candidate"), orderBy("first_seen", "desc"), limit(300));
      const snap = await getDocs(q);
      rows = snap.docs.map((d) => ({ id: d.id, ...d.data() })).filter((r) => !markOf(r.id) && r.job_class !== "excluded");
    } else {
      const want = tab === "liked" ? "like" : "skip";
      const ids = Object.keys(marks).filter((id) => marks[id].s === want);
      const got = (await fetchByIds(ids)).filter((r) => r.filter_status !== "merged");
      const at = (id) => String(marks[id]?.at?.seconds ?? marks[id]?.at ?? "");
      rows = got.sort((a, b) => at(b.id).localeCompare(at(a.id)));
    }
    if (current !== tab) return;
    applyLocalFit(rows);
    render();
  } catch (err) {
    $("list").innerHTML = `<li class="error">불러오기 실패: ${esc(err.code || err.message)}<br><span class="small">권한이 없다면 README의 'allowedUsers 등록'을 확인해 주세요.</span></li>`;
  }
}

// 마감까지 남은 날(한국 날짜 기준): 오늘 마감 0, 이미 지남 음수
function daysLeft(deadline) {
  if (!deadline) return null;
  const today = new Intl.DateTimeFormat("sv-SE", { timeZone: "Asia/Seoul" }).format(new Date());
  return Math.round((Date.parse(deadline.slice(0, 10)) - Date.parse(today)) / 86400000);
}

function render() {
  const sort = $("sort").value; const region = $("region").value;
  let list = rows.filter((r) => !region || r.matched_region === region);
  if (sort === "fit") list = [...list].sort((a, b) => (b.fit_score ?? -1) - (a.fit_score ?? -1));
  else if (sort === "deadline") list = [...list].sort((a, b) => (a.deadline || "9999").localeCompare(b.deadline || "9999"));
  // 최신순: 채용 사이트의 등록·수정 일시 기준(같으면 앱이 먼저 찾은 순서). 사이트 날짜가 없는 공고는 뒤로.
  else list = [...list].sort((a, b) => (b.site_updated || b.posted_date || "").localeCompare(a.site_updated || a.posted_date || "")
    || String(b.first_seen || "").localeCompare(String(a.first_seen || "")));
  show("empty", list.length === 0);
  const today = new Intl.DateTimeFormat("sv-SE", { timeZone: "Asia/Seoul" }).format(new Date());
  const isToday = (t) => t && new Intl.DateTimeFormat("sv-SE", { timeZone: "Asia/Seoul" }).format(new Date(t)) === today;
  const fresh = list.filter((r) => isToday(r.first_seen)).length;
  const soon = list.filter((r) => { const d = daysLeft(r.deadline); return d !== null && d >= 0 && d <= 3; }).length;
  $("sum-count").textContent = `${SUM_LABEL[current] || "공고"} ${list.length}건`;
  $("sum-delta").innerHTML = current === "candidate"
    ? `<span class="up">▲ 오늘 ${fresh}건 새로 찾았어요</span>${soon ? ` <span class="soon">⏰ 마감 임박 ${soon}건</span>` : ""}`
    : current === "liked"
      ? (soon ? `<span class="soon">⏰ 마감 3일 안 남은 찜 ${soon}건, 서둘러요!</span>` : '<span class="up">차근차근 지원해 봐요 💪</span>')
      : '<span class="muted">혹시 마음이 바뀌면 되돌릴 수 있어요 👀</span>';
  $("empty").innerHTML = { candidate: "새 공고를 다 확인했어요 🌱<br><span class=\"small\">10분마다 새로 찾아보고 있어요!</span>", liked: "아직 찜한 공고가 없어요 🤍<br><span class=\"small\">마음에 드는 공고에 하트를 눌러 보세요</span>", skipped: "관심없음으로 넘긴 공고가 없어요 🙂" }[current] || "";
  $("list").innerHTML = list.map((r) => {
    const d = daysLeft(r.deadline);
    const _dl = r.deadline ? `<span class="chip ${d !== null && d <= 2 ? "hot" : ""}">⏰ ${esc(r.deadline.slice(5).replace("-", "/"))} 마감${d !== null && d >= 0 ? ` · D-${d}` : d < 0 ? " · 마감됨" : ""}</span>` : '<span class="chip">⏰ 마감일 미기재</span>';
    const reg = r.matched_region ? esc(r.matched_region) : REGION_LABEL[r.region_status] || "근무지 확인 필요";
    const kws = (r.matched_keywords || []).slice(0, 2).map((k) => `<span class="chip ok">⚡ ${esc(k)}</span>`).join("");
    const pill = d === null ? '<span class="pill gray">상시</span>' : d < 0 ? '<span class="pill red">마감</span>' : `<span class="pill ${d <= 3 ? "sun" : "mint"}">${d === 0 ? "D-DAY" : `D-${d}`}</span>`;
    const av = PUBLIC_SOURCES.has(r.sources?.[0]?.source) ? "🏛️" : "🏢";
    return `<li class="swipe"><div class="del-bg" aria-hidden="true">🗑️ 삭제</div><div class="item" data-id="${esc(r.id)}">
      <div class="row"><span class="avatar">${av}</span><div class="body"><div class="co">${esc(r.company || "기관명 미기재")} · ${esc((r.sources || []).map((s) => SOURCE_LABEL[s.source] || s.source).join(", "))}${siteUpdated(r) ? ` <span class="when">${esc(siteUpdated(r))}</span>` : ""}</div>
      <div class="ti">${esc(r.title)}</div></div>${pill}</div>
      <button class="heart ${markOf(r.id) === "like" ? "on" : ""}" data-heart="${esc(r.id)}" aria-label="찜">${HEART_SVG}</button>
      <div class="meta">${fitChip(r)}<span class="chip ${r.region_status === "unknown" ? "warn" : "region"}">📍 ${reg}</span>${kws}${r.is_unified_recruit ? '<span class="chip warn">📎 통합공채·첨부 확인</span>' : ""}</div>
    </div></li>`;
  }).join("");
  document.querySelectorAll(".item").forEach((li) => {
    li.addEventListener("click", (e) => { if (li.dataset.swiped) { e.stopPropagation(); delete li.dataset.swiped; return; } openDetail(li.dataset.id); });
    bindSwipe(li);
  });
  document.querySelectorAll("[data-heart]").forEach((b) => b.addEventListener("click", async (e) => {
    e.stopPropagation();
    const id = b.dataset.heart; const on = markOf(id) === "like";
    const li = b.closest(".item");
    b.classList.toggle("on", !on);           // 빈 하트 → 빨갛게 채워짐(또는 반대)
    const save = setMark(id, on ? null : "like");
    const leaves = current === "candidate" || (current === "liked" && on);
    if (leaves && li) {                       // 잠깐 채워진 하트를 보여 준 뒤 카드가 밀려나며 보관함으로
      await new Promise((ok) => setTimeout(ok, 450));
      li.classList.add("leaving");
      await new Promise((ok) => setTimeout(ok, 300));
    }
    await save;
    if (leaves) rows = rows.filter((r) => r.id !== id);
    render();
  }));
}

// ── 왼쪽으로 밀어서 삭제 (확인 팝업 뒤에만 삭제) ──
// 삭제 = 내 표시(marks)에 "del"로 기록 → 새 공고·보관함·관심없음 어디에도 다시 안 보임(다음 수집에서도)
const SWIPE_OPEN = 80;
function bindSwipe(el) {
  let x0 = null, y0 = 0, dx = 0, horiz = null;
  const bg = el.parentElement.querySelector(".del-bg");
  const reset = () => { el.style.transition = "transform .2s"; el.style.transform = ""; bg.style.opacity = 0; };
  el.addEventListener("pointerdown", (e) => { if (e.pointerType === "mouse" && e.button !== 0) return; x0 = e.clientX; y0 = e.clientY; dx = 0; horiz = null; el.style.transition = ""; });
  el.addEventListener("pointermove", (e) => {
    if (x0 === null) return;
    const mx = e.clientX - x0, my = e.clientY - y0;
    if (horiz === null && (Math.abs(mx) > 8 || Math.abs(my) > 8)) horiz = Math.abs(mx) > Math.abs(my) && mx < 0;
    if (!horiz) return;
    dx = Math.min(0, mx);
    el.style.transform = `translateX(${dx}px)`;
    bg.style.opacity = Math.min(1, -dx / SWIPE_OPEN);
  });
  const end = () => {
    if (x0 === null) return; x0 = null;
    if (!horiz) return;
    el.dataset.swiped = "1"; setTimeout(() => delete el.dataset.swiped, 400);   // 밀고 손 뗄 때 상세화면이 열리지 않게
    if (dx <= -SWIPE_OPEN) { el.style.transition = "transform .2s"; el.style.transform = "translateX(-96px)"; askDelete(el.dataset.id, el, reset); }
    else reset();
  };
  el.addEventListener("pointerup", end);
  el.addEventListener("pointercancel", () => { x0 = null; reset(); });
}
let pendingDelete = null;
function askDelete(id, el, reset) {
  pendingDelete = { id, el, reset };
  const r = rows.find((x) => x.id === id);
  $("del-title").textContent = r ? r.title : "";
  openModal("del");
}
async function confirmDelete(yes) {
  const p = pendingDelete; pendingDelete = null; closeModal("del");
  if (!p) return;
  if (!yes) { p.reset(); return; }
  p.el.style.transition = "transform .3s ease-in, opacity .3s ease-in";
  p.el.style.transform = "translateX(-110%)"; p.el.style.opacity = 0;
  const save = setMark(p.id, "del");
  await new Promise((ok) => setTimeout(ok, 300));
  await save;
  rows = rows.filter((r) => r.id !== p.id);
  render();
}

// ── 적합도 규칙 점수 (collector/jobalert/analysis.py rule_score 를 그대로 옮김 — 한쪽을 바꾸면 다른 쪽도 같이 바꿀 것) ──
// 내 정보를 저장하면 서버가 다시 계산하기 전까지 앱이 이 규칙으로 바로 점수를 보여 준다.
const JOB_HINTS = {"전기 설계": ["전기설계", "설계", "CAD", "캐드", "도면", "견적", "적산"], "전기 시공": ["전기공사", "시공", "배선", "내선", "설치", "소방전기"], "전기 공무": ["공무", "현장관리", "공사관리"], "전기 감리": ["감리"], "전기 안전관리": ["안전관리", "전기안전", "선임"], "설비 보전": ["보전", "유지보수", "설비관리", "생산설비", "공무", "정비"], "시설 관리": ["시설관리", "건물관리", "빌딩", "영선", "시설", "기전", "아파트"], "자동제어·계장": ["계장", "PLC", "자동제어", "제어", "계측"], "발전·변전 운영": ["발전", "변전", "송배전", "배전", "운전원"], "송배전 선로": ["송배전", "송전", "배전", "선로", "전기원", "가공", "지중"], "전기설계": ["전기설계", "설계"], "전기CAD·도면": ["CAD", "캐드", "도면"], "전기견적·적산": ["견적", "적산"], "전력계통·전력기술": ["전력기술", "계통", "전력"], "전기공사 시공(현장)": ["전기공사", "시공", "배선", "내선", "현장"], "전기공사 공무·현장관리": ["공무", "현장관리", "공사관리"], "소방전기 시공": ["소방전기", "소방"], "공장 전기공무(설비보전)": ["공무", "보전", "공장", "설비"], "생산설비 유지보수": ["유지보수", "설비관리", "보수", "보전", "생산설비"], "계장·자동제어(PLC)": ["계장", "PLC", "자동제어", "제어"], "전기감리": ["감리"], "전기안전관리자(선임)": ["안전관리", "전기안전", "선임"], "건물·시설 전기관리": ["시설관리", "건물관리", "빌딩", "영선", "시설", "기전"], "발전소 운전·정비": ["발전", "운전원", "정비"], "변전소·배전 운영": ["변전", "배전", "수배전"], "송배전·선로(전기원)": ["송배전", "송전", "선로", "전기원", "가공"], "전기설비 유지보수": ["유지보수", "설비관리", "설비보전", "전기보전", "전기설비", "보수"], "전기공사 시공": ["전기공사", "시공", "배선", "내선", "공사현장"], "전기안전관리": ["안전관리", "전기안전"], "시설·건물 관리": ["시설관리", "건물관리", "빌딩", "영선", "시설"], "전기설계·감리": ["설계", "감리", "CAD", "캐드"]};
const CERT_COVERS = {"전기기사": ["전기기능사", "전기기사", "전기산업기사"], "전기산업기사": ["전기기능사", "전기산업기사"], "전기기능사": ["전기기능사"], "전기공사기사": ["전기공사기사", "전기공사산업기사"], "전기공사산업기사": ["전기공사산업기사"], "소방설비기사(전기)": ["소방설비기사(전기)"]};
const CERT_PATTERNS = {
  "전기기사": /(?<!산업)(?<!공사)전기기사/g,
  "전기산업기사": /(?<!공사)전기산업기사/g,
  "전기기능사": /전기기능사/g,
  "전기공사기사": /전기공사기사/g,
  "전기공사산업기사": /전기공사산업기사/g,
  "소방설비기사(전기)": /소방설비(?:산업)?기사(?:전기|\(전기\))/g,
};
const SEP_RE = /[ \t\r\n·ㆍ・\/,_-]/g;
const squash = (t) => String(t || "").replace(SEP_RE, "").toUpperCase();
// 서버와 같은 모양의 '내 정보 열쇠' — 공고의 fit.pk 와 다르면 아직 예전 내 정보로 계산된 점수
function profileKey(p) {
  if (!p) return null;
  const num = (v) => (v === undefined || v === null || v === "" ? null : Number(v));
  const arr = (v) => [...(v || [])].sort();
  return JSON.stringify([arr(p.jobs), arr(p.certs), arr(p.employment), num(p.career_years), p.education || null, num(p.salary_min), p.commute || "adjacent"]);
}
function postingCerts(sq) {
  const found = []; let allPref = true;
  for (const [name, pat] of Object.entries(CERT_PATTERNS)) {
    pat.lastIndex = 0; let m;
    while ((m = pat.exec(sq))) {
      if (!found.includes(name)) found.push(name);
      if (!sq.slice(m.index + m[0].length, m.index + m[0].length + 20).includes("우대")) allPref = false;
    }
  }
  return [found, found.length ? allPref : false];
}
function careerNeed(doc, sq) {
  const src = squash(doc.career) + "|" + sq;
  const m = src.match(/경력(\d+(?:\.\d+)?)년|(\d+(?:\.\d+)?)년이상/);
  if (m) return ["경력", parseFloat(m[1] || m[2])];
  if (src.includes("무관") || src.includes("신입경력") || src.includes("신입/경력")) return ["무관", 0];
  if (src.includes("신입")) return ["신입", 0];
  if (squash(doc.career).includes("경력")) return ["경력", null];
  return ["모름", null];
}
function salaryMax(text) {
  if (!text) return null;
  const t = String(text).replaceAll(",", "");
  let nums = [...t.matchAll(/(\d+(?:\.\d+)?)\s*만\s*원/g)].map((x) => parseFloat(x[1]));
  if (!nums.length) nums = [...t.matchAll(/(\d{7,})\s*원/g)].map((x) => parseFloat(x[1]) / 10000);
  if (!nums.length) return null;
  let best = Math.max(...nums);
  if (/월\s*(급|급여)?\s*\d|월급|월\s*\d/.test(t) && best < 1500) best *= 12;
  return best;
}
const g = (n) => String(+n.toFixed(2));
function ruleScore(doc, profile) {
  if (!profile) return { score: null, method: "rule", reasons: ["설정 > 내 정보를 입력하면 적합도를 계산해요"], qual_status: "확인 필요", info: "부족" };
  const raw = ["title", "job_field", "career", "education", "employment_type", "salary", "summary"].map((k) => String(doc[k] ?? "")).join(" ");
  const sq = squash(raw);
  const reasons = []; let unknown = 0;
  const wanted = profile.jobs || [];
  const hits = wanted.filter((w) => (JOB_HINTS[w] || [w]).some((h) => sq.includes(squash(h))));
  const kw = doc.matched_keywords || [];
  const strong = kw.some((k) => !k.startsWith("NCS:") && !["전기", "전력", "배전", "변전", "발전설비"].includes(k));
  let job;
  if (hits.length) { job = 35; reasons.push(`💼 희망 직무(${hits.slice(0, 2).join(", ")})와 맞아요`); }
  else if (strong) { job = wanted.length ? 22 : 28; reasons.push("💼 전기 직무예요" + (wanted.length ? " (희망 직무와는 조금 달라요)" : "")); }
  else if (kw.length) { job = 15; reasons.push("💼 전기 관련 단어만 보여서 실제 직무는 확인 필요해요"); unknown++; }
  else { job = 10; reasons.push("💼 모집표(첨부)에서 직무 확인이 필요해요"); unknown++; }
  const have = new Set(); (profile.certs || []).forEach((c) => (CERT_COVERS[c] || [c]).forEach((x) => have.add(x)));
  const [need, onlyPref] = postingCerts(sq);
  let cert, certStatus = "확인 필요";
  if (need.length) {
    const label = need.slice(0, 2).join("·");
    if (need.some((n) => have.has(n))) { cert = 20; certStatus = "충족"; reasons.push(`📜 공고 자격(${label}${onlyPref ? " 우대" : ""})을 갖췄어요`); }
    else if (onlyPref) { cert = 14; certStatus = "충족"; reasons.push(`📜 ${label}는 우대 조건이에요(필수 아님)`); }
    else if (!(profile.certs || []).length) { cert = 8; reasons.push(`📜 공고에 ${label}가 적혀 있어요 · 내 자격증 미입력`); unknown++; }
    else { cert = 5; certStatus = "미충족"; reasons.push(`📜 공고에 ${label}가 적혀 있어요(아직 없음)`); }
  } else { cert = 12; unknown++; }
  const [kind, years] = careerNeed(doc, sq);
  const mine = profile.career_years ?? null;
  let career, careerStatus = "확인 필요";
  if (kind === "무관" || kind === "신입") { career = 15; careerStatus = "충족"; }
  else if (kind === "경력" && years !== null && mine !== null) {
    if (mine >= years) { career = 15; careerStatus = "충족"; }
    else { career = Math.max(0, Math.round(15 - (years - mine) * 5)); careerStatus = "미충족"; reasons.push(`🛠️ 경력 ${g(years)}년 이상 요구 · 봉원이 ${g(mine)}년`); }
  } else if (kind === "경력" && mine !== null && years === null) { career = mine >= 1 ? 11 : 5; careerStatus = mine >= 1 ? "충족" : "확인 필요"; }
  else { career = 8; unknown++; }
  const qual = cert + career;
  const qualStatus = [certStatus, careerStatus].includes("미충족") ? "미충족" : certStatus === "충족" && careerStatus === "충족" ? "충족" : "확인 필요";
  const rs = doc.region_status; const place = doc.matched_region || ""; const commute = profile.commute || "adjacent";
  let region;
  if (rs === "core" && (commute !== "jinju" || place === "진주")) region = 20;
  else if (rs === "core") { region = 6; reasons.push(`📍 ${place}는 통근 범위(진주) 밖이에요`); }
  else if (rs === "adjacent") { region = commute === "adjacent" ? 15 : 4; if (region === 4) reasons.push(`📍 ${place}는 통근 범위(${commute === "jinju" ? "진주" : "진주·사천"}) 밖이에요`); }
  else if (rs === "out") region = 0;
  else { region = 8; unknown++; }
  const wantEmp = profile.employment || [];
  const empText = squash([doc.employment_type, doc.title].filter(Boolean).join(" "));
  let emp;
  if (!wantEmp.length) emp = 5;
  else if (!empText || !["정규", "계약", "기간제", "무기"].some((x) => empText.includes(x))) emp = 3;
  else {
    let ok = false;
    for (const w of wantEmp) ok = ok || (w === "계약직" ? /(?<!무기)계약|기간제/.test(empText) : empText.includes(squash(w).slice(0, 2)));
    emp = ok ? 5 : 1; if (!ok) reasons.push("📝 원하는 고용형태와 달라요");
  }
  const wantPay = profile.salary_min; const payMax = salaryMax(doc.salary);
  let payS;
  if (!wantPay) payS = 5; else if (payMax === null) payS = 3; else if (payMax >= wantPay) payS = 5;
  else { payS = 1; reasons.push(`💰 급여가 희망(${g(wantPay)}만원)보다 낮아 보여요`); }
  const pay = emp + payS;
  if (unknown >= 3) reasons.push("🔎 공고에 적힌 정보가 적어서 원문 확인이 필요해요");
  return { score: Math.round(job + qual + region + pay), method: "rule", local: true, parts: { job, qual, region, pay },
    qual_status: qualStatus, info: unknown >= 3 ? "부족" : "충분", reasons: reasons.slice(0, 3) };
}

let myProfile = null;   // 설정 > 내 정보 (앱 시작 때 한 번 읽고, 저장하면 바로 바꿈)
async function loadMyProfile() {
  const { doc, getDoc } = fb.fs;
  try { const snap = await getDoc(doc(fb.db, "profile", "main")); myProfile = snap.exists() ? snap.data() : null; } catch { myProfile = null; }
}
// 서버 점수가 지금 내 정보로 계산된 게 아니면(fit.pk 다름) 앱에서 규칙 점수로 바로 다시 계산
function applyLocalFit(list) {
  if (!myProfile) return;
  const key = profileKey(myProfile);
  for (const r of list) {
    if (r.filter_status === "excluded" || r.fit?.pk === key) continue;
    r.fit = ruleScore(r, myProfile); r.fit_score = r.fit.score;
  }
}

// 적합도: 80점 이상 초록, 60점 이상 파랑, 그 아래 회색. 점수가 없으면 표시 안 함
function fitTone(n) { return n >= 80 ? "fit-hi" : n >= 60 ? "fit-mid" : "fit-lo"; }
function fitChip(r) {
  const n = r.fit_score; if (typeof n !== "number") return "";
  return `<span class="chip fit ${fitTone(n)}">🎯 ${n}점</span>`;
}
const QUAL_TONE = { "충족": "ok", "미충족": "warn", "확인 필요": "" };
function fitBox(r) {
  const f = r.fit;
  if (!f) return '<div class="fitbox"><b>🎯 적합도</b> <span class="muted">다음 수집 때 계산돼요</span></div>';
  if (typeof f.score !== "number") return `<div class="fitbox"><b>🎯 적합도</b> <span class="muted">${esc((f.reasons || [])[0] || "점수 미산정")}</span></div>`;
  const p = f.parts || {};
  const bar = (label, v, max) => `<div class="fbar"><span>${label}</span><i><em style="width:${Math.round((v / max) * 100)}%"></em></i><span class="muted">${v}/${max}</span></div>`;
  return `<div class="fitbox">
    <div class="fithead"><span class="fitnum ${fitTone(f.score)}">${f.score}<small>점</small></span>
      <span class="chip ${QUAL_TONE[f.qual_status] ?? ""}">자격요건 ${esc(f.qual_status)}</span>${f.info === "부족" ? '<span class="chip warn">정보 부족</span>' : ""}</div>
    <ul class="reasons">${(f.reasons || []).map((x) => `<li>${esc(x)}</li>`).join("")}</ul>
    ${bar("직무", p.job ?? 0, 35)}${bar("자격·경력", p.qual ?? 0, 35)}${bar("근무지", p.region ?? 0, 20)}${bar("급여·고용", p.pay ?? 0, 10)}
    <p class="muted small">${f.method === "ai" ? "🤖 AI 판단 포함" : f.local ? "📏 바뀐 내 정보로 방금 다시 계산(AI 판단은 곧 다시 붙어요)" : "📏 공고 글자 기준 자동 계산"} · 원문을 꼭 확인해 주세요</p>
  </div>`;
}

async function openDetailById(id) {
  let r = rows.find((x) => x.id === id);
  if (!r) {
    const { doc, getDoc } = fb.fs;
    try { const snap = await getDoc(doc(fb.db, "postings", id)); if (snap.exists()) r = { id: snap.id, ...snap.data() }; } catch {}
  }
  if (r?.merged_into) return openDetailById(r.merged_into);   // 다른 사이트의 같은 공고로 합쳐진 경우
  if (r) applyLocalFit([r]);
  if (r) { if (!rows.find((x) => x.id === id)) rows.push(r); openDetail(id); } else toast("공고를 찾지 못했어요");
}

function openDetail(id) {
  const r = rows.find((x) => x.id === id); if (!r) return;
  const m = markOf(id);
  const v = (x) => (x ? esc(x) : '<span class="muted">미기재</span>');
  // 대표 링크 = 원출처(회사 홈페이지·공공기관 공시·경남일자리포털 직접 등록), 모르면 가장 먼저 올라온 곳
  const label = (s) => SOURCE_LABEL[s] || s;
  const links = (r.sources || []).filter((s) => s.url);
  const main = r.url || links[0]?.url;
  const mainSrc = r.primary_source || links.find((s) => s.url === main)?.source;
  const others = links.filter((s) => s.url !== main);
  const srcList = [...(r.sources || [])].sort((a, b) => (b.source === mainSrc) - (a.source === mainSrc));
  $("detail").innerHTML = `
    <button class="secondary" id="back">← 목록으로</button>
    <h2 style="margin-top:12px">${esc(r.title)}</h2>
    ${fitBox(r)}

    <dl>
      <dt>기관·회사</dt><dd>${v(r.company)}</dd>
      <dt>모집분야</dt><dd>${v(r.job_field)}</dd>
      <dt>근무지</dt><dd>${v(r.work_region)}${r.region_basis && r.region_basis !== "근무지" ? ` <span class="chip">${esc(r.region_basis)} 판단</span>` : ""} ${r.region_status === "unknown" ? '<span class="chip warn">확인 필요</span>' : ""}</dd>
      <dt>마감일</dt><dd>${v(r.deadline)}</dd>
      <dt>경력</dt><dd>${v(r.career)}</dd>
      <dt>고용형태</dt><dd>${v(r.employment_type)}</dd>
      <dt>급여</dt><dd>${v(r.salary)}</dd>
      <dt>1차 결과</dt><dd>${v(r.filter_reason)}</dd>
      <dt>출처</dt><dd>${srcList.map((s) => esc(label(s.source)) + (s.source === mainSrc && srcList.length > 1 ? ' <span class="chip ok">대표</span>' : "")).join(", ")}${srcList.length > 1 ? ` <span class="muted small">(${srcList.length}곳에 올라온 같은 공고)</span>` : ""}</dd>
      <dt>공고 일시</dt><dd>${siteUpdated(r) ? esc(siteUpdated(r)) + (r.site_updated_kind ? ` <span class="muted">(${esc(r.site_updated_kind)})</span>` : "") : '<span class="muted">사이트가 날짜를 주지 않음</span>'}</dd>
    </dl>
    ${r.summary ? `<details><summary>출처가 제공한 내용</summary><p class="small" style="white-space:pre-wrap">${esc(r.summary)}</p></details>` : ""}
    ${main ? `<a class="button" href="${esc(main)}" target="_blank" rel="noopener noreferrer">채용공고 확인하기 👉</a>
      <p class="muted small center">${esc(label(mainSrc))}${r.primary_reason ? ` · ${esc(r.primary_reason)}` : ""}로 연결돼요</p>` : '<p class="notice">원문 링크가 없어요. 원문 확인 필요.</p>'}
    ${others.length ? `<p class="small center">다른 곳에서 보기: ${others.map((s) => `<a href="${esc(s.url)}" target="_blank" rel="noopener noreferrer">${esc(label(s.source))}</a>`).join(" · ")}</p>` : ""}
  `;
  $("detail").insertAdjacentHTML("beforeend", `
    <div class="mark-bar">
      <button class="mark like ${m === "like" ? "on" : ""}" data-mark="like">${m === "like" ? "❤️ 찜했어요" : "❤️ 찜하기"}</button>
      <button class="mark skip ${m === "skip" ? "on" : ""}" data-mark="skip">${m === "skip" ? "↩️ 되돌리기" : "🙅 관심없음"}</button>
    </div>`);
  const wasOpen = !$("detail").hidden;
  show("list-view", false); show("detail", true);
  document.body.classList.add("detail-open");
  // 뒤로가기(아이폰 왼쪽 끝 쓸기·안드로이드 뒤로 버튼)가 '목록으로'가 되도록 기록을 하나 남긴다
  if (!wasOpen && !(history.state && history.state.detail)) history.pushState({ detail: id }, "");
  $("back").addEventListener("click", () => history.back());
  document.querySelectorAll("[data-mark]").forEach((b) => b.addEventListener("click", async () => {
    const want = b.dataset.mark; const cur = markOf(id);
    await setMark(id, cur === want ? null : want);
    openDetail(id);
  }));
  if (!wasOpen) window.scrollTo(0, 0);
}

function closeDetail() {
  if ($("detail").hidden) return;
  show("detail", false); show("list-view", true);
  document.body.classList.remove("detail-open");
  $("detail").style.transform = "";
  loadList(current);
}
window.addEventListener("popstate", closeDetail);

// 아이폰처럼 화면 왼쪽 끝에서 오른쪽으로 쓸면 뒤로가기
(() => {
  let x0 = null, y0 = 0, dx = 0;
  document.addEventListener("touchstart", (e) => {
    if ($("detail").hidden || e.touches.length !== 1) return;
    const t = e.touches[0];
    if (t.clientX > 28) return;
    x0 = t.clientX; y0 = t.clientY; dx = 0;
  }, { passive: true });
  document.addEventListener("touchmove", (e) => {
    if (x0 === null) return;
    const t = e.touches[0];
    dx = t.clientX - x0;
    if (Math.abs(t.clientY - y0) > 60) { x0 = null; $("detail").style.transform = ""; return; }
    if (dx > 0) $("detail").style.transform = `translateX(${Math.min(dx, window.innerWidth)}px)`;
  }, { passive: true });
  document.addEventListener("touchend", () => {
    if (x0 === null) return;
    x0 = null;
    if (dx > 80) history.back(); else $("detail").style.transform = "";
  });
})();

// ── 내 정보(적합도 계산용) : profile/main 문서 하나. 로그인한 허용 사용자만 읽고 쓴다 ──
const splitList = (v) => String(v || "").split(/[,，、]/).map((x) => x.trim()).filter(Boolean);
// 예전 희망 직무 선택지 → 새 단순 분류 (저장된 내 정보를 열면 자동으로 바꿔 보여 줌)
const OLD_JOBS = {
  "전기설계": "전기 설계", "전기CAD·도면": "전기 설계", "전기견적·적산": "전기 설계", "전력계통·전력기술": "전기 설계",
  "전기공사 시공(현장)": "전기 시공", "전기공사 시공": "전기 시공", "소방전기 시공": "전기 시공",
  "전기공사 공무·현장관리": "전기 공무", "전기감리": "전기 감리", "전기설계·감리": "전기 설계",
  "전기안전관리자(선임)": "전기 안전관리", "전기안전관리": "전기 안전관리",
  "공장 전기공무(설비보전)": "설비 보전", "생산설비 유지보수": "설비 보전", "전기설비 유지보수": "설비 보전",
  "건물·시설 전기관리": "시설 관리", "시설·건물 관리": "시설 관리", "계장·자동제어(PLC)": "자동제어·계장",
  "발전소 운전·정비": "발전·변전 운영", "변전소·배전 운영": "발전·변전 운영", "발전·변전 운영": "발전·변전 운영",
  "송배전·선로(전기원)": "송배전 선로",
};

async function loadProfile() {
  const { doc, getDoc } = fb.fs; const f = $("profile-form");
  try {
    const snap = await getDoc(doc(fb.db, "profile", "main"));
    const p = snap.exists() ? snap.data() : {};
    const names = [...new Set([...f.querySelectorAll(".checks")].map((b) => b.dataset.name))];
    names.forEach((name) => {
      const have = new Set((p[name] || []).map((v) => (name === "jobs" ? OLD_JOBS[v] || v : v)));
      f.querySelectorAll(`.checks[data-name="${name}"] input`).forEach((i) => { i.checked = have.has(i.value); have.delete(i.value); });
      const etc = f.elements[`${name}_etc`]; if (etc) etc.value = [...have].join(", ");
    });
    f.elements.career_years.value = p.career_years ?? "";
    f.elements.education.value = p.education || "";
    f.elements.salary_min.value = p.salary_min ?? "";
    f.elements.commute.value = p.commute === "jinju" ? "jinju" : "core";   // 인접 지역 선택지는 없어짐(진주·사천만 수집)
    $("profile-status").textContent = p.updated ? "저장된 정보를 불러왔어요 ✅" : "아직 저장된 정보가 없어요.";
  } catch (err) { $("profile-status").textContent = `불러오기 실패: ${err.code || err.message}`; }
}
async function saveProfile(e) {
  e.preventDefault();
  const { doc, setDoc, serverTimestamp } = fb.fs; const f = $("profile-form");
  const data = {};
  const names = [...new Set([...f.querySelectorAll(".checks")].map((b) => b.dataset.name))];
  names.forEach((name) => {
    const picked = [...f.querySelectorAll(`.checks[data-name="${name}"] input:checked`)].map((i) => i.value);
    const etc = f.elements[`${name}_etc`];
    data[name] = [...new Set([...picked, ...splitList(etc?.value)])];
  });
  const num = (v) => (v === "" || v == null || isNaN(Number(v)) ? null : Number(v));
  data.career_years = num(f.elements.career_years.value);
  data.education = f.elements.education.value || null;
  data.salary_min = num(f.elements.salary_min.value);
  data.commute = f.elements.commute.value;
  data.updated = serverTimestamp();
  try {
    await setDoc(doc(fb.db, "profile", "main"), data);
    myProfile = data;
    applyLocalFit(rows);
    if (rows.length && current !== "settings") render();
    $("profile-status").textContent = "저장했어요 ✅ 적합도를 바로 다시 계산했어요. AI 판단은 다음 수집부터 차례로 다시 붙어요.";
    toast("💾 내 정보를 저장했어요");
  } catch (err) { $("profile-status").textContent = `저장 실패: ${err.code || err.message}`; }
}

async function loadSettings() {
  updatePushStatus();
  loadProfile();
  const { collection, getDocs } = fb.fs;
  try {
    const snap = await getDocs(collection(fb.db, "source_state"));
    // 꺼 둔(비활성) 출처는 숨김. 사람인 메일링은 수집기가 생기기 전까지 '준비 중'으로 보여 줌
    const docs = snap.docs.filter((d) => d.data().last_status !== "disabled");
    const hasMail = docs.some((d) => d.id === "saramin_mail");
    $("source-state").innerHTML = docs.map((d) => {
      const s = d.data();
      // 공공데이터 서버가 가끔 한 번씩 응답이 늦어 실패해도 다음 차례에 다시 받으므로, 연속 3번 넘게 실패할 때만 '실패'로 보여 줌
      const blip = s.last_status === "error" && (s.consecutive_failures || 0) < 3 && s.last_success;
      const st = blip ? "정상 (방금 한 번 접속 지연, 다음 차례에 다시 받아요)" : ({ ok: "정상", error: "실패", disabled: "비활성" }[s.last_status] || s.last_status || "-");
      return `<li><b>${esc(s.label || d.id)}</b> — ${esc(st)}${s.verified ? "" : ' <span class="chip warn">수집 방식 확인 중</span>'}<br>
        <span class="muted">마지막 성공 ${esc(s.last_success || "없음")}${s.last_error && !blip ? ` · 오류: ${esc(s.last_error)}` : ""}</span></li>`;
    }).join("") + (hasMail ? "" : `<li><b>사람인 메일링</b> — 준비 중 <span class="chip warn">메일 모양 확인 중</span><br>
        <span class="muted">사람인 맞춤 채용 메일이 도착하면 모양을 확인해서 연결할 예정이에요.</span></li>`);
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
    const reg = await navigator.serviceWorker.register("/sw.js");  // 푸시 처리도 sw.js 안에 함께 있음
    const token = await msg.getToken(msg.getMessaging(fb.app), { vapidKey: cfg.vapidKey, serviceWorkerRegistration: reg });
    if (!token) { el.textContent = "푸시 토큰을 받지 못했어요(확인 필요)."; return; }
    const { doc, setDoc, serverTimestamp } = fb.fs;
    await setDoc(doc(fb.db, "devices", user.uid), { token, ua: navigator.userAgent.slice(0, 200), updated: serverTimestamp() });
    el.textContent = "알림 등록 완료 ✅ 새 공고를 찾으면 알려 드릴게요.";
  } catch (err) {
    el.textContent = `알림 등록 실패: ${err.code || err.message}`;
  }
}

boot();

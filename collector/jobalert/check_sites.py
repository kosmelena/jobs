"""크롤링 후보 사이트 구조 점검 (한 번에 사이트당 몇 페이지만 천천히 읽음).

  python -m jobalert.check_sites

robots.txt 를 먼저 읽고, 허용된 경로만 요청한다. 로그인·차단 우회는 하지 않는다.
결과: 응답 코드, 상세 링크 예시, 검색 양식의 입력칸 이름, 첫 공고 주변 HTML, 페이지 이동 링크.
"""
from __future__ import annotations

import json
import re
import time
from urllib import robotparser
from urllib.parse import urljoin, urlsplit

import requests

UA = "jinju-job-alert-check/0.1 (personal, non-commercial; low frequency)"

# (이름, 주소, 상세 링크를 알아보는 글자)
TARGETS = [
    ("경남일자리포털 일반채용", "https://job.giba.or.kr/ri/rcrtNoti/gnRcrt", "rec_idx="),
    ("경남일자리포털 공공채용", "https://job.giba.or.kr/ri/publicRcrtNoti", "/ri/publicRcrtNoti/"),
    ("인크루트 경남 지역 채용", "https://job.incruit.com/jobdb_list/searchjob.asp?ct=3&ty=2&cd=25", "jobpost.asp?job="),
    ("고용24 채용정보 검색", "https://www.work24.go.kr/wk/a/b/1200/retriveDtlEmpSrchList.do", "empDetailAuthView.do"),
]

_robots: dict[str, robotparser.RobotFileParser | None] = {}


def allowed(url: str) -> tuple[bool, str]:
    parts = urlsplit(url)
    base = f"{parts.scheme}://{parts.netloc}"
    if base not in _robots:
        rp = robotparser.RobotFileParser()
        try:
            r = requests.get(base + "/robots.txt", headers={"User-Agent": UA}, timeout=20)
            if r.status_code >= 400:
                _robots[base] = None
                return False, f"robots.txt 읽기 실패(HTTP {r.status_code}) — 요청하지 않음"
            rp.parse(r.text.splitlines())
            _robots[base] = rp
        except requests.RequestException as e:
            _robots[base] = None
            return False, f"robots.txt 읽기 실패({type(e).__name__}) — 요청하지 않음"
    rp = _robots[base]
    if rp is None:
        return False, "robots.txt 확인 불가 — 요청하지 않음"
    ok = rp.can_fetch(UA, url)
    return ok, "robots 허용" if ok else "robots 금지"


def strip_tags(html: str) -> str:
    html = re.sub(r"<script.*?</script>|<style.*?</style>", " ", html, flags=re.S | re.I)
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html)).strip()


def structure(html: str, marker: str) -> list[str]:
    """크롤러를 만들기 위한 구조 정보."""
    out = []
    for form in re.findall(r"<form\b.*?</form>", html, re.S | re.I)[:4]:
        action = re.search(r'action=["\']([^"\']*)["\']', form)
        method = re.search(r'method=["\']([^"\']*)["\']', form)
        names = re.findall(r'<(?:input|select|textarea)[^>]*name=["\']([^"\']+)["\']', form, re.I)
        out.append(f"- form action={action.group(1) if action else '-'} method={method.group(1) if method else '-'}: "
                   + ", ".join(list(dict.fromkeys(names))[:60]))
    for name, body in re.findall(r"<select[^>]*name=[\"']([^\"']+)[\"'][^>]*>(.*?)</select>", html, re.S | re.I)[:15]:
        opts = re.findall(r'<option[^>]*value=["\']([^"\']*)["\'][^>]*>([^<]*)', body)
        out.append(f"  - select {name}: " + "; ".join(f"{v}={t.strip()}" for v, t in opts[:25]))
    idx = html.find(marker)
    if idx >= 0:
        start = max(0, html.rfind("<tr", 0, idx), html.rfind("<li", 0, idx), idx - 1500)
        snippet = html[start:idx + 2500].replace("`", "'")
        out.append("- 첫 공고 주변 HTML:\n~~~html\n" + snippet + "\n~~~")
        out.append("- 첫 공고 주변 글자: " + strip_tags(html[start:idx + 6000])[:1500])
    pages = re.findall(r'href=["\']([^"\']*(?:page|pageIndex|currentPage)=[^"\']*)["\']', html)
    if pages:
        out.append("- 페이지 이동 링크 예시: " + " | ".join(list(dict.fromkeys(pages))[:5]))
    onclick_pages = re.findall(r'onclick=["\'](\w*(?:[Pp]age|[Ll]ink)\w*\([^"\']{0,40}\))', html)
    if onclick_pages:
        out.append("- 페이지 이동 함수 예시: " + " | ".join(list(dict.fromkeys(onclick_pages))[:5]))
    return out


def inspect(label: str, url: str, marker: str = "") -> list[str]:
    out = [f"## {label}", f"- 주소: {url}"]
    ok, why = allowed(url)
    out.append(f"- {why}")
    if not ok:
        return out
    try:
        r = requests.get(url, headers={"User-Agent": UA}, timeout=30)
    except requests.RequestException as e:
        out.append(f"- 요청 실패: {type(e).__name__}")
        return out
    html = r.text
    title = re.search(r"<title[^>]*>(.*?)</title>", html, re.S | re.I)
    out.append(f"- HTTP {r.status_code}, 최종 주소 {r.url}, 크기 {len(html):,}자, 제목: {title.group(1).strip()[:80] if title else '-'}")
    links = re.findall(r'href=["\']([^"\'#]+)["\']', html)
    detail = [l for l in links if marker and marker in l]
    out.append(f"- 링크 {len(links)}개, 상세 링크 {len(detail)}개. 예시:")
    for l in list(dict.fromkeys(detail))[:3]:
        out.append(f"  - {urljoin(r.url, l)[:200]}")
    out.append(f"- 본문에 '채용' {html.count('채용')}회, '진주' {html.count('진주')}회, '전기' {html.count('전기')}회 등장")
    if marker:
        out += structure(html, marker)
    return out


def dry_run(source) -> list[str]:
    """크롤러를 실제로 한 번 돌려 보고(저장 없이) 결과를 요약한다."""
    from collections import Counter
    from .filters import apply_first_filter

    out = [f"## [시험 수집] {source.label}"]
    r = source.run()
    out.append(f"- 상태: {r.status} {r.message} · 받은 건수 {r.raw_count} · 표준화 {len(r.postings)}건 "
               + (f"· 참고: {getattr(source, 'note', '')}" if getattr(source, "note", "") else ""))
    ps = [apply_first_filter(p) for p in r.postings]
    out.append("- 1차 거르기: " + ", ".join(f"{k} {v}" for k, v in Counter(p.filter_status for p in ps).items()))
    if source.name == "giba":
        kinds = Counter("경남일자리포털 직접 등록" if "/ri/rcrtNoti/gnRcrt/" in (p.url or "") else "사람인 연계" for p in ps)
        out.append("- 공고 종류: " + ", ".join(f"{k} {v}" for k, v in kinds.items()))
    out.append("- 근무지 값 예시: " + " | ".join(list(dict.fromkeys(p.work_region or "-" for p in ps))[:12]))
    for p in [p for p in ps if p.filter_status == "candidate"][:8] + ps[:3]:
        out.append(f"  - [{p.filter_status}] {p.company} · {p.title} · {p.work_region} · 마감 {p.deadline} · {p.filter_reason}")
    return out


GIBA_PARAM_CANDIDATES = ["keyword", "searchKeyword", "kwd", "query", "q", "searchWord", "srchKeyword", "schKeyword", "keywords"]


def probe_giba_search() -> list[str]:
    """경남일자리포털 검색 조건 이름 찾기: 페이지 안 데이터 칸 이름과, 후보 이름으로 '전기' 검색해 본 결과."""
    from .sources.giba import LIST_URL, extract_initial_data

    out = ["## [검색 점검] 경남일자리포털"]
    ok, why = allowed(LIST_URL)
    out.append(f"- {why}")
    if not ok:
        return out

    def get(params):
        r = requests.get(LIST_URL, params=params, headers={"User-Agent": UA}, timeout=30)
        data = extract_initial_data(r.text) if r.status_code == 200 else {}
        return r, data

    r, base = get({})
    out.append(f"- 기본 페이지 HTTP {r.status_code}, 데이터 칸: {sorted(base.keys())[:30]}")
    for k, v in base.items():
        if k != "content":
            out.append(f"  - {k} = {json.dumps(v, ensure_ascii=False)[:300]}")
    # 페이지·스크립트 안에서 검색 조건으로 보이는 이름
    names = sorted(set(re.findall(r'["\'?&]((?:search|srch|sch)?[kK]ey[wW]ord[A-Za-z]*|kwd|query)["\'=]', r.text)))
    out.append(f"- 페이지 안 검색 이름 후보: {names[:20]}")
    forms = re.findall(r'<input[^>]+name=["\']([^"\']+)', r.text)
    out.append(f"- 입력칸 이름: {sorted(set(forms))[:30]}")
    # 'keywords' 주변 글자와, 화면 스크립트 안의 API 주소·검색 조건 이름
    flat = r.text.replace('\\"', '"')
    for m in list(re.finditer(r"keywords", flat))[:4]:
        out.append(f"  - keywords 주변: {flat[max(0, m.start() - 150):m.end() + 150]!r}")
    scripts = list(dict.fromkeys(re.findall(r'src="(/_next/static/[^"]+\.js)"', r.text)))
    out.append(f"- 스크립트 {len(scripts)}개")
    seen = set()
    for src in scripts[:40]:
        url = urljoin(LIST_URL, src)
        if not allowed(url)[0]:
            continue
        try:
            js = requests.get(url, headers={"User-Agent": UA}, timeout=30).text
        except requests.RequestException:
            continue
        hits = set(re.findall(r'["`\'](/(?:api|ri|v\d)[A-Za-z0-9_/\-${}.]*)["`\']', js))
        hits |= set(re.findall(r'https?://[A-Za-z0-9.\-]+(?:/[A-Za-z0-9_/\-.]*)?api[A-Za-z0-9_/\-.]*', js))
        new = sorted(h for h in hits if h not in seen)
        seen |= hits
        if "page-" in src or "gnRcrt" in js:
            for pat in (r"searchParams", r"URLSearchParams", r"router\.push", r"keyword", r"srch", r"gnRcrt"):
                for m in list(re.finditer(pat, js))[:2]:
                    out.append(f"  - [{src.split('/')[-1][:40]}] {pat} 주변: {js[max(0, m.start() - 200):m.end() + 200]!r}")
        if new:
            out.append(f"  - [{src.split('/')[-1][:30]}] 주소 후보: {new[:25]}")
        time.sleep(0.5)
    base_ids = {str((c.get('data') or {}).get('jobSeq')) for c in base.get("content") or []}
    for name in GIBA_PARAM_CANDIDATES[:0]:
        time.sleep(2)
        try:
            r2, d2 = get({name: "전기"})
        except requests.RequestException as e:
            out.append(f"- ?{name}=전기 → 요청 실패 {type(e).__name__}")
            continue
        content = d2.get("content") or []
        titles = [str((c.get("data") or {}).get("title") or "") for c in content]
        ids = {str((c.get('data') or {}).get('jobSeq')) for c in content}
        hit = sum("전기" in t for t in titles)
        extra = {k: d2.get(k) for k in ("totalElements", "totalCount", "total", "totalPages") if k in d2}
        out.append(f"- ?{name}=전기 → HTTP {r2.status_code}, {len(content)}건, 제목에 '전기' {hit}건, "
                   f"기본 목록과 {'같음' if ids == base_ids else '다름'} {extra} 예: {titles[:3]}")
    return out


JOB_MAIL_DOMAINS = ("saramin.co.kr", "jobkorea.co.kr", "work24.go.kr", "worknet.go.kr", "albamon.com", "incruit.com")


def probe_mailbox(limit: int = 30) -> list[str]:
    """전용 Gmail 의 맞춤 채용 메일 모양 점검. 저장소 로그가 공개되므로 받는 사람 이름·주소는 가리고,
    보낸 곳 도메인, 공고 링크 모양(값은 가림), 링크 글자(공고 제목 = 공개 정보)만 보여 준다."""
    import email
    import imaplib
    import os
    from email.header import decode_header, make_header

    user, pw = os.environ.get("GMAIL_USER", "").strip(), os.environ.get("GMAIL_APP_PASSWORD", "").replace(" ", "").strip()
    out = ["## [메일 점검] 맞춤 채용 메일"]
    if not user or not pw:
        out.append("- GMAIL_USER / GMAIL_APP_PASSWORD 가 없어 건너뜀")
        return out
    local = user.split("@")[0]

    def hide(t: str) -> str:
        t = re.sub(r"[\w.+-]+@[\w-]+(\.[\w-]+)+", "[메일]", t)   # 제목·글자 안의 모든 메일 주소
        t = t.replace(local, "[아이디]")
        return re.sub(r"[가-힣]{2,4}\s*님", "[이름]님", t)

    try:
        box = imaplib.IMAP4_SSL("imap.gmail.com")
        box.login(user, pw)
        box.select("INBOX", readonly=True)
        _, ids = box.search(None, "ALL")
        ids = ids[0].split()[-limit:]
    except Exception as e:
        out.append(f"- 메일함 접속 실패: {type(e).__name__} (앱 비밀번호·IMAP 사용 설정 확인 필요)")
        return out
    out.append(f"- 메일함 접속 성공, 최근 {len(ids)}통 점검")
    for mid in reversed(ids):
        _, raw = box.fetch(mid, "(RFC822)")
        msg = email.message_from_bytes(raw[0][1])
        sender = re.findall(r"@([\w.-]+)", str(msg.get("From", "")))
        dom = sender[0].lower() if sender else "-"
        subj = hide(str(make_header(decode_header(msg.get("Subject", "")))))
        html = ""
        for part in msg.walk():
            if part.get_content_type() == "text/html":
                html = part.get_payload(decode=True).decode(part.get_content_charset() or "utf-8", "replace")
                break
        out.append(f"### {msg.get('Date', '')[:25]} · 보낸 곳 {dom} · 제목 {subj[:80]}")
        if not any(dom.endswith(d) for d in JOB_MAIL_DOMAINS):
            continue
        anchors = re.findall(r'<a[^>]+href=["\']([^"\']+)["\'][^>]*>(.*?)</a>', html, re.S | re.I)
        shapes = {}
        for href, text in anchors:
            u = urlsplit(href)
            shape = f"{u.netloc}{u.path}?" + "&".join(sorted(k.split("=")[0] for k in u.query.split("&") if k))
            txt = hide(strip_tags(text))[:60]
            shapes.setdefault(shape, []).append(txt)
        for shape, texts in sorted(shapes.items(), key=lambda kv: -len(kv[1]))[:8]:
            out.append(f"  - 링크 {len(texts)}개 · {shape[:150]} · 예: {[t for t in texts if t][:3]}")
    box.logout()
    return out


def probe_incruit_rss() -> list[str]:
    """인크루트 공식 RSS(people.incruit.com/rss/rss.asp 에서 안내) 중 경남 지역 피드 모양 점검."""
    page = "https://people.incruit.com/rss/rss.asp"
    out = ["## [RSS 점검] 인크루트"]
    for u in (page, "https://job.incruit.com/robots.txt"):
        ok, why = allowed(u)
        out.append(f"- {u}: {why}")
    try:
        r = requests.get(page, headers={"User-Agent": UA}, timeout=30)
        r.encoding = r.apparent_encoding or r.encoding
    except requests.RequestException as e:
        out.append(f"- 요청 실패: {type(e).__name__}")
        return out
    links = re.findall(r'href=["\']([^"\']+)["\'][^>]*>([^<]{0,30})', r.text)
    feeds = [(urljoin(page, h), t.strip()) for h, t in links if "cd=25" in h or "rss" in h.lower() or "xml" in h.lower()]
    out.append(f"- RSS 안내 페이지 HTTP {r.status_code}, 피드로 보이는 링크 {len(feeds)}개:")
    for h, t in feeds[:15]:
        out.append(f"  - {t} → {h[:160]}")
    gn = [h for h, _ in feeds if "cd=25" in h]
    for h in gn[:2]:
        if not allowed(h)[0]:
            out.append(f"- {h}: robots 불허")
            continue
        time.sleep(2)
        try:
            fr = requests.get(h, headers={"User-Agent": UA}, timeout=30)
            fr.encoding = fr.apparent_encoding or fr.encoding
        except requests.RequestException as e:
            out.append(f"- 경남 피드 요청 실패: {type(e).__name__}")
            continue
        items = re.findall(r"<item>(.*?)</item>", fr.text, re.S)
        out.append(f"- 경남 피드 {h[:120]} → HTTP {fr.status_code}, 형식 {fr.headers.get('content-type')}, item {len(items)}개")
        for it in items[:3]:
            tags = dict(re.findall(r"<(\w+)>(?:<!\[CDATA\[)?(.*?)(?:\]\]>)?</\1>", it, re.S))
            out.append("  - " + " | ".join(f"{k}={str(v).strip()[:80]}" for k, v in list(tags.items())[:8]))
        if not items:
            out.append(f"  - 앞부분: {fr.text[:400]!r}")
    return out


def main() -> int:
    from .sources import GibaSource, Work24Source
    lines = ["# 크롤링 후보 사이트 점검", ""]
    time.sleep(3)
    lines += dry_run(GibaSource(max_pages=3)) + [""]
    time.sleep(3)
    lines += dry_run(Work24Source(keywords=["전기설계", "전기 진주", "전기기사"])) + [""]
    from .sources import IncruitSource
    lines += dry_run(IncruitSource(max_pages=2)) + [""]
    lines += probe_mailbox() + [""]
    report = "\n".join(lines)
    print(report)
    with open("site_check.md", "w", encoding="utf-8") as f:
        f.write(report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

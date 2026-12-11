"""크롤링 후보 사이트 구조 점검 (한 번에 사이트당 몇 페이지만 천천히 읽음).

  python -m jobalert.check_sites

robots.txt 를 먼저 읽고, 허용된 경로만 요청한다. 로그인·차단 우회는 하지 않는다.
결과: 응답 코드, 페이지 제목, 채용 상세로 보이는 링크 예시, 페이지가 쓰는 .do/ajax 주소 예시를 출력한다.
"""
from __future__ import annotations

import re
import time
from urllib import robotparser
from urllib.parse import urljoin, urlsplit

import requests

UA = "jinju-job-alert-check/0.1 (personal, non-commercial; low frequency)"

TARGETS = [
    ("경남일자리포털 일반채용", "https://job.giba.or.kr/ri/rcrtNoti/gnRcrt"),
    ("경남일자리포털 경남도 채용", "https://job.giba.or.kr/ri/rcrtNoti/gndoRcrt"),
    ("경남일자리포털 공공채용", "https://job.giba.or.kr/ri/publicRcrtNoti"),
    ("고용24 첫 화면", "https://www.work24.go.kr/"),
    ("고용24 채용정보 검색(추정 주소)", "https://www.work24.go.kr/wk/a/b/1200/retriveDtlEmpSrchList.do"),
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
    return rp.can_fetch(UA, url), "robots 허용" if rp.can_fetch(UA, url) else "robots 금지"


def inspect(label: str, url: str) -> list[str]:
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
    detail = [l for l in links if re.search(r"(view|detail|Detail|View|dtl|Dtl|rcrt|Rcrt|emp|Emp)", l)]
    out.append(f"- 링크 {len(links)}개, 상세로 보이는 링크 {len(detail)}개. 예시:")
    for l in list(dict.fromkeys(detail))[:12]:
        out.append(f"  - {urljoin(r.url, l)[:200]}")
    onclick = re.findall(r'onclick=["\']([^"\']{5,120})["\']', html)
    if onclick:
        out.append("- onclick 예시: " + " | ".join(list(dict.fromkeys(onclick))[:6]))
    ajax = re.findall(r'["\'](/[\w/\-]+\.(?:do|json|ajax))["\']', html)
    if ajax:
        out.append("- 페이지 안 .do/.json 주소 예시: " + ", ".join(list(dict.fromkeys(ajax))[:15]))
    # 목록에 진주·전기 같은 글자가 바로 보이는지(서버가 HTML 로 그려 주는지, 자바스크립트로 나중에 불러오는지 판단용)
    out.append(f"- 본문에 '채용' {html.count('채용')}회, '진주' {html.count('진주')}회, '전기' {html.count('전기')}회 등장")
    rows = re.findall(r"<tr[^>]*>(.*?)</tr>", html, re.S)
    if rows:
        out.append(f"- 표 행 {len(rows)}개. 첫 데이터 행 글자: " + re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", rows[min(1, len(rows) - 1)]))[:200])
    return out


def main() -> int:
    lines = ["# 크롤링 후보 사이트 점검", ""]
    for label, url in TARGETS:
        lines += inspect(label, url) + [""]
        time.sleep(3)  # 사이트 부담을 줄이기 위해 천천히
    report = "\n".join(lines)
    print(report)
    with open("site_check.md", "w", encoding="utf-8") as f:
        f.write(report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

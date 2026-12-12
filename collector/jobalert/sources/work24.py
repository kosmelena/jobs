"""고용24 채용정보 상세검색 (HTML 목록 읽기).

- 주소: https://www.work24.go.kr/wk/a/b/1200/retriveDtlEmpSrchList.do (GET)
- robots.txt: 이 경로는 금지 아님(2026-12-11 check-sites 확인). 금지 경로(/cm/common/, /sa/, /ei/, 통합검색)는 쓰지 않음.
- 이용약관: 제17조는 '이용자의 이용 이외의 목적'으로 복제·제3자 제공을 금지 → 개인 알림용으로만 쓰고 재배포하지 않음.
  제14조의2는 자동화 수단으로 '개인정보 스크래핑'·'로그인'을 금지 → 로그인하지 않고, 담당자 연락처 등은 저장하지 않음.
- 검색 조건 이름(srcKeyword, resultCnt, pageIndex, sortField, sortOrderBy)과 목록 구조(tr#listN, li.site,
  closeDt 스크립트)는 공개된 다른 개발자 코드를 참고했다. 2026-12-11 check-sites 에서 tr#list1 구조는 직접 확인.
- 고용24 목록에는 사람인·잡코리아 등에서 연계된 공고도 '정보제공처'와 함께 나온다.
- 요청 사이 2초 이상 쉬고, 한 번 실행에 검색어 몇 개 × 1페이지(50건)만 읽는다.
"""
from __future__ import annotations

import re
import time
from urllib.parse import parse_qs, urlparse

from bs4 import BeautifulSoup

from .base import Source, SourceError, clean, http_get, to_iso_date, to_iso_datetime

BASE = "https://www.work24.go.kr"
LIST_URL = f"{BASE}/wk/a/b/1200/retriveDtlEmpSrchList.do"

# 지역 이름을 넣으면 검색어로 걸러지는지 확인 필요 → 직무 검색어로 찾고, 지역은 우리 필터가 판단
KEYWORDS = ["전기설계", "전기감리", "전기공무", "공무 전기", "전기보전", "전기기사", "전기산업기사", "전기안전관리", "전기 진주", "전기 사천", "전기공사"]


def _text(el) -> str:
    return re.sub(r"\s+", " ", el.get_text(" ", strip=True)).strip() if el else ""


def parse_list(html: str) -> list[dict]:
    soup = BeautifulSoup(html, "html.parser")
    rows = []
    for row in soup.select("tr[id^=list]"):
        link = row.select_one("a[href*=empDetailAuthView]")
        if link is None:
            continue
        href = link.get("href", "")
        auth_no = parse_qs(urlparse(href).query).get("wantedAuthNo", [""])[0]
        if not auth_no:
            continue
        deadline = None
        always = False
        for sc in row.find_all("script"):
            m = re.search(r"var\s+date\s*=\s*'([^']*)'", sc.string or "")
            if m:
                if m.group(1).startswith("2099"):
                    always = True
                else:
                    deadline = m.group(1)
        provider = row.select_one(".logo_wrap img[alt]")
        site_updated, kind = _row_date(_text(row) or "")
        rows.append({
            "id": auth_no,
            "title": _text(link),
            "company": _text(row.select_one("a.cp_name")),
            "url": BASE + href if href.startswith("/") else href,
            "location": _text(row.select_one("li.site")),
            "career": " · ".join(_text(s) for s in row.select("li.member span")) or None,
            "deadline": deadline,
            "always": always,
            "provider": (provider.get("alt", "").replace("정보제공처", "").strip() if provider else None),
            "text": _text(row)[:600],
            "site_updated": site_updated,
            "site_updated_kind": kind,
        })
    return rows


_DATE_RE = re.compile(r"(등록|수정)\s*일?\s*[:：]?\s*((?:\d{4}|\d{2})[-./]\d{1,2}[-./]\d{1,2}(?:\s+\d{1,2}:\d{2})?)")


def _row_date(text: str) -> tuple[str | None, str | None]:
    """목록 줄 글자에서 '등록일 26/12/11' '수정일 2026-12-11 16:08' 같은 표기를 찾는다. 수정이 있으면 수정 우선."""
    found = {k: v for k, v in _DATE_RE.findall(text)}
    for kind in ("수정", "등록"):
        if kind in found:
            return to_iso_datetime(found[kind]), kind
    return None, None


class Work24Source(Source):
    name = "work24"
    label = "고용24(채용 검색)"
    verified = True  # 2026-12-11 check-sites 시험 수집: 141건, 진주 전기 공고 6건 확인

    def __init__(self, keywords: list[str] | None = None, pause: float = 2.0):
        self.keywords = keywords or KEYWORDS
        self.pause = pause

    def fetch_raw(self):
        out: dict[str, dict] = {}
        failures = []
        for i, kw in enumerate(self.keywords):
            if i:
                time.sleep(self.pause)
            try:
                resp = http_get(LIST_URL, {
                    "srcKeyword": kw, "sortField": "DATE", "sortOrderBy": "DESC",
                    "resultCnt": 50, "pageIndex": 1, "currentPageNo": 1,
                })
            except Exception as e:  # 접속 안 됨(점검·일시 장애): 한 단어 실패로 전체를 버리지 않음
                failures.append(f"{kw}: {type(e).__name__}")
                if not out and len(failures) >= 2:
                    break             # 처음부터 연달아 안 되면 사이트가 멈춘 것 → 기다리지 말고 다음 차례에
                continue
            if resp.status_code != 200:
                failures.append(f"{kw}: HTTP {resp.status_code}")
                continue
            for r in parse_list(resp.text):
                out.setdefault(r["id"], r)
        if failures and not out:
            raise SourceError("고용24 접속 실패(사이트 점검·일시 장애일 수 있음, 다음 차례에 다시 시도): " + "; ".join(failures))
        return list(out.values())

    def normalize(self, r):
        if not r.get("id") or not r.get("title"):
            return None
        from ..models import Posting
        return Posting(
            source=self.name,
            source_id=r["id"],
            title=r["title"],
            company=clean(r.get("company")),
            company_type=f"민간(정보제공처: {r['provider']})" if r.get("provider") else "고용24",
            work_region=clean(r.get("location")),
            career=clean(r.get("career")),
            deadline=None if r.get("always") else to_iso_date(r.get("deadline")),
            url=r.get("url"),
            summary=r.get("text"),
            site_updated=r.get("site_updated"),
            site_updated_kind=r.get("site_updated_kind"),
        )

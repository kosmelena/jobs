"""인크루트 경남 지역 채용 목록 — 페이지 읽기 (1시간에 한 번, 몇 페이지만).

- 주소: https://job.incruit.com/jobdb_list/searchjob.asp?ct=3&ty=2&cd=25 (경상남도)
  인크루트 RSS 안내(people.incruit.com/rss/rss.asp)가 가리키는 경남 지역 주소. 실제로는 HTML 목록이다.
- robots.txt: 이 경로 허용(2026-12-12 check-sites 확인).
- 사용 범위: 개인용 앱에 제목·회사·링크·근무지·마감일만 두고, 원문은 인크루트에서 본다(재배포 아님).
  사용자 결정(2026-12-12): 1시간마다 읽기.
- 목록 위쪽의 광고 묶음(하이스트 등)과 일반 목록이 섞여 있어, 공고 ID 로 중복을 없앤다.
- 확인 필요: 일반 목록 줄의 근무지·마감일 표기. 못 읽으면 지어내지 않고 비워 둔다(→ '근무지 확인 필요').
"""
from __future__ import annotations

import re
import time
from datetime import date

from bs4 import BeautifulSoup

from .base import Source, SourceError, clean, http_get

LIST_URL = "https://job.incruit.com/jobdb_list/searchjob.asp"
DETAIL = "https://job.incruit.com/jobdb_info/jobpost.asp?job={}"
_JOB_ID = re.compile(r"jobpost\.asp\?job=(\d+)")
_REGION = re.compile(r"(?:경남|경상남도)\s*[가-힣]{1,4}(?:시|군)(?:\s*[가-힣]{1,4}구)?|"
                     r"(?:진주|사천|산청|의령|함안|고성|하동|창원|김해|양산|거제|통영|밀양|남해|합천|함양|거창|창녕)(?:시|군)")
_DEADLINE = re.compile(r"~\s*(\d{1,2})\.(\d{1,2})")
_ALWAYS = re.compile(r"상시|채용시")


def _deadline(text: str, today: date | None = None) -> str | None:
    m = _DEADLINE.search(text)
    if not m:
        return None
    today = today or date.today()
    month, day = int(m.group(1)), int(m.group(2))
    year = today.year + (1 if month < today.month - 1 else 0)   # 12월에 '~01.26' 이면 내년
    try:
        return date(year, month, day).isoformat()
    except ValueError:
        return None


def _row(a):
    """공고 링크 하나를 감싸는 가장 큰 '한 공고짜리' 덩어리."""
    jid = _JOB_ID.search(a.get("href", "")).group(1)
    box = a
    for _ in range(8):
        parent = box.parent
        if parent is None or parent.name in ("body", "html"):
            break
        ids = {m.group(1) for x in parent.find_all("a", href=True) if (m := _JOB_ID.search(x["href"]))}
        if ids != {jid}:
            break
        box = parent
    return box


def parse_list(html: str, today: date | None = None) -> list[dict]:
    soup = BeautifulSoup(html, "html.parser")
    out: dict[str, dict] = {}
    for a in soup.find_all("a", href=_JOB_ID):
        jid = _JOB_ID.search(a["href"]).group(1)
        box = _row(a)
        text = " ".join(box.get_text(" ", strip=True).split())
        title = clean(a.get("title")) or clean(a.get_text(" ", strip=True))
        cur = out.setdefault(jid, {"id": jid, "title": None, "company": None, "text": "", "location": None,
                                   "deadline": None, "always": False})
        if title and (not cur["title"] or len(title) > len(cur["title"])):
            cur["title"] = title
        cp = box.select_one("[class*=CpName], [class*=cpname], [class*=cl_top] a, .cpname")
        if cp and not cur["company"]:
            cur["company"] = clean(cp.get_text(" ", strip=True))
        if len(text) > len(cur["text"]):
            cur["text"] = text[:600]
    for r in out.values():
        t = r["text"]
        loc = _REGION.search(t)
        r["location"] = loc.group(0) if loc else None
        r["deadline"] = _deadline(t, today)
        r["always"] = not r["deadline"] and bool(_ALWAYS.search(t))
    return [r for r in out.values() if r["title"]]


class IncruitSource(Source):
    name = "incruit"
    label = "인크루트(경남)"
    verified = True  # 2026-12-12 실제 수집 240건 확인

    def __init__(self, max_pages: int = 4, pause: float = 2.0):
        self.max_pages = max_pages
        self.pause = pause
        self.note = ""

    def fetch_raw(self):
        out: dict[str, dict] = {}
        for page in range(1, self.max_pages + 1):
            if page > 1:
                time.sleep(self.pause)
            params = {"ct": 3, "ty": 2, "cd": 25}
            if page > 1:
                params["page"] = page
            resp = http_get(LIST_URL, params)
            if resp.status_code != 200:
                if out:
                    self.note = f"{page}페이지 HTTP {resp.status_code}"
                    break
                raise SourceError(f"HTTP {resp.status_code}")
            resp.encoding = resp.encoding or "euc-kr"
            rows = parse_list(resp.text)
            new = [r for r in rows if r["id"] not in out]
            for r in new:
                out[r["id"]] = r
            if not new:
                break
        if not out:
            raise SourceError("목록에서 공고를 찾지 못함(사이트 구조 변경 가능)")
        return list(out.values())

    def normalize(self, r):
        from ..models import Posting
        return Posting(
            source=self.name,
            source_id=r["id"],
            title=r["title"],
            company=r.get("company"),
            company_type="민간(인크루트)",
            work_region=r.get("location"),
            deadline=None if r.get("always") else r.get("deadline"),
            url=DETAIL.format(r["id"]),
            summary=r.get("text"),
        )

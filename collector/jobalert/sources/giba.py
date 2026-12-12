"""경남일자리포털(경남투자경제진흥원) 경남채용공고 — 페이지 안 데이터 읽기.

- 주소: https://job.giba.or.kr/ri/rcrtNoti/gnRcrt
- robots.txt: User-Agent * 전체 허용(/my/, /portalCms/ 만 금지). 2026-12-11 확인.
- 이 페이지는 사람인 공식 채용정보 API 결과를 보여 준다(링크에 utm_source=job-search-api).
  페이지 HTML 안에 목록 데이터(initialData.content)가 JSON 으로 들어 있어 그것을 읽는다(2026-12-11 check-sites 확인).
- 확인 필요: 한 페이지 건수(실측 10건)와 다음 페이지를 부르는 조건. page·size 를 넣어 보고, 효과가 없으면 첫 페이지만 쓴다.
- 30분 간격, 한 번에 몇 페이지만 읽는다.
"""
from __future__ import annotations

import html as htmllib
import json
import re
import time

from .base import Source, SourceError, clean, http_get, to_iso_date, to_iso_datetime
from ..dedup import norm_url

LIST_URL = "https://job.giba.or.kr/ri/rcrtNoti/gnRcrt"
_PUSH = re.compile(r'self\.__next_f\.push\(\[1,"((?:[^"\\]|\\.)*)"\]\)')


def extract_initial_data(page: str) -> dict:
    """Next.js 가 페이지에 심어 둔 데이터 조각을 이어 붙여 initialData 객체를 꺼낸다."""
    parts = []
    for p in _PUSH.findall(page):
        try:
            parts.append(json.loads('"' + p + '"'))
        except json.JSONDecodeError:
            continue
    text = "".join(parts)
    key = '"initialData":'
    i = text.find(key)
    if i < 0:
        return {}
    obj, _ = json.JSONDecoder().raw_decode(text, i + len(key))
    return obj if isinstance(obj, dict) else {}


def _modified(d: dict) -> str | None:
    """수정 시각으로 보이는 칸(modify/update 가 들어간 이름)이 있으면 그 값."""
    for k, v in d.items():
        if isinstance(v, str) and v and any(w in k.lower() for w in ("modif", "updat")):
            return v
    return None


class GibaSource(Source):
    name = "giba"
    label = "경남일자리포털(사람인 연계)"
    verified = True  # 2026-12-11부터 매 회차 정상 수집(실제 운영 로그 확인)

    def __init__(self, max_pages: int = 3, size: int = 50, pause: float = 2.0):
        self.max_pages = max_pages
        self.size = size
        self.pause = pause
        self.note = ""

    def fetch_raw(self):
        out: dict[str, dict] = {}
        for page in range(self.max_pages):
            if page:
                time.sleep(self.pause)
            # 첫 페이지는 조건 없이(2026-12-11 실측: page·size 를 붙이면 목록 데이터가 안 나옴)
            params = {} if page == 0 else {"page": page}
            resp = http_get(LIST_URL, params)
            if resp.status_code != 200:
                if out:
                    self.note = f"{page}페이지 HTTP {resp.status_code} — 첫 페이지까지만 사용"
                    break
                raise SourceError(f"HTTP {resp.status_code}")
            data = extract_initial_data(resp.text)
            content = data.get("content") or []
            if not content:
                if out:
                    self.note = f"{page}페이지에서 목록 데이터 없음 — 앞 페이지까지만 사용"
                    break
                raise SourceError("페이지에서 목록 데이터를 찾지 못함(사이트 구조 변경 가능)")
            new = 0
            for row in content:
                d = row.get("data") or {}
                key = str(d.get("jobSeq") or "")
                if key and key not in out:
                    out[key] = dict(d, _source=row.get("source"))
                    new += 1
            if new == 0:  # page 조건이 안 먹어서 같은 목록이 반복되면 멈춤
                self.note = f"page 조건 미적용으로 보임(페이지 {page})"
                break
        return list(out.values())

    def normalize(self, d):
        seq = clean(d.get("jobSeq"))
        title = clean(d.get("title"))
        if not seq or not title:
            return None
        from ..models import Posting
        close = d.get("closeType") or ""
        always = any(w in close for w in ("상시", "채용시"))
        url = norm_url(htmllib.unescape(d.get("jobUrl") or "")) if d.get("jobUrl") else None
        return Posting(
            source=self.name,
            source_id=seq,
            title=htmllib.unescape(title),
            company=clean(d.get("companyName")),
            company_type=f"민간({d.get('_source') or '사람인'})",
            job_field=clean(", ".join(filter(None, [d.get("jobMidName"), d.get("jobName")]))),
            work_region=clean(re.sub(r"\s*>\s*", " ", htmllib.unescape(d.get("locationName") or ""))),
            career=clean(d.get("experienceName")),
            education=clean(d.get("educationName")),
            employment_type=clean(d.get("jobTypeName")),
            salary=clean(d.get("salaryName")),
            posted_date=to_iso_date(d.get("postingDate")),
            site_updated=to_iso_datetime(_modified(d) or d.get("postingDate")),
            site_updated_kind="수정" if _modified(d) else ("등록" if d.get("postingDate") else None),
            deadline=None if always else to_iso_date(d.get("expirationDate")),
            url=url,
            summary=clean(d.get("industryName")),
        )

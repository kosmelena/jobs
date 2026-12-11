"""나라일터(국가기관·지자체 등) — 공공데이터포털 15156780.

요청 주소: https://apis.data.go.kr/1760000/PblJobService (공식 페이지 확인)
기능 경로(/getList)·파라미터(Begin_de, End_de)는 공개된 실사용 기록을 참고했고,
2026-12-11 0단계 점검에서 실제 응답을 확인했다. 실제 응답 칸:
areacode, begindate, enddate, idx, insttname, moddate, readnum, regdate, title, type01, type02
- 근무지 이름 칸이 없고 areacode(행정구역 5자리 코드)만 있다 → areacodes.py 로 이름으로 바꾼다.
  코드가 없거나 표에 없으면 제목·기관명으로 판단한다.
- 응답 형식: XML / 일일 호출 한도: 개발계정 10,000회 (공식 페이지)
"""
from __future__ import annotations

from datetime import date, timedelta

from .. import config
from ..areacodes import area_name
from ..models import Posting
from .base import Source, SourceError, clean, decoded_key, http_get, to_iso_date, xml_items, to_iso_datetime

BASE = "https://apis.data.go.kr/1760000/PblJobService"
VIEW_URL = "https://www.gojobs.go.kr/apmView.do?empmnsn={idx}"


class GojobsSource(Source):
    name = "gojobs"
    label = "나라일터(국가기관·지자체)"
    verified = True

    def __init__(self, window_days: int = 7, rows: int = 1000):
        self.window_days = window_days
        self.rows = rows

    def is_enabled(self):
        if not config.data_go_kr_key():
            return False, "DATA_GO_KR_SERVICE_KEY 미설정"
        return True, ""

    def fetch_raw(self):
        end = date.today()
        begin = end - timedelta(days=self.window_days)
        resp = http_get(f"{BASE}/getList", {
            "serviceKey": decoded_key(config.data_go_kr_key()),
            "numOfRows": self.rows, "pageNo": 1,
            "Begin_de": begin.isoformat(), "End_de": end.isoformat(),
        })
        if resp.status_code != 200:
            raise SourceError(f"HTTP {resp.status_code}: {resp.text[:200]}")
        code, msg, items = xml_items(resp.text)
        if code is not None and code.strip() not in ("00", "0"):
            raise SourceError(f"resultCode {code} {msg or ''}")
        return items

    def normalize(self, item):
        idx = clean(item.get("idx"))
        title = clean(item.get("title"))
        if not idx or not title:
            return None
        return Posting(
            source=self.name,
            source_id=idx,
            title=title,
            company=clean(item.get("insttname")),
            company_type="국가기관·지자체",
            work_region=area_name(item.get("areacode")),
            region_basis="지역코드" if area_name(item.get("areacode")) else None,
            summary=f"[지역코드] {clean(item.get('areacode')) or '-'} [구분] {clean(item.get('type01')) or '-'} / {clean(item.get('type02')) or '-'}",
            posted_date=to_iso_date(item.get("regdate")),
            site_updated=to_iso_datetime(item.get("moddate") or item.get("regdate")),
            site_updated_kind=("수정" if clean(item.get("moddate")) and clean(item.get("moddate")) != clean(item.get("regdate"))
                               else ("등록" if item.get("regdate") else None)),
            deadline=to_iso_date(item.get("enddate")),
            url=VIEW_URL.format(idx=idx),
        )

"""잡알리오(공공기관 채용정보) — 공공데이터포털 15125273.

요청 주소: https://apis.data.go.kr/1051000/recruitment (공식 페이지 확인)
아래 기능 경로(/list)·파라미터·응답 필드명은 공식 페이지에 글자로 나와 있지 않아
공개된 다른 개발자들의 실사용 기록을 참고했고, 2026-12-11 0단계 점검에서 실제 응답을 확인했다.
- 근무지(workRgnNmLst)는 '경남'처럼 시·도 단위라, 시·군은 제목·첨부로 확인해야 한다.
- 일일 호출 한도: 개발계정 1,000회 (공식 페이지)
"""
from __future__ import annotations

import json

from .. import config
from ..models import Posting
from .base import Source, SourceError, check_gateway_error, clean, decoded_key, http_get, to_iso_date, to_iso_datetime

BASE = "https://apis.data.go.kr/1051000/recruitment"
VIEW_URL = "https://job.alio.go.kr/recruitview.do?idx={sn}"
SUCCESS = 200


class AlioSource(Source):
    name = "alio"
    label = "잡알리오(공공기관)"
    verified = True

    def __init__(self, rows: int = 1000, max_pages: int = 5):
        self.rows = rows
        self.max_pages = max_pages

    def is_enabled(self):
        if not config.data_go_kr_key():
            return False, "DATA_GO_KR_SERVICE_KEY 미설정"
        return True, ""

    def fetch_raw(self):
        key = decoded_key(config.data_go_kr_key())
        out: list[dict] = []
        for page in range(1, self.max_pages + 1):
            resp = http_get(f"{BASE}/list", {
                "serviceKey": key, "resultType": "json", "ongoingYn": "Y",
                "numOfRows": self.rows, "pageNo": page,
            })
            check_gateway_error(resp.text)
            if resp.status_code != 200:
                raise SourceError(f"HTTP {resp.status_code}: {resp.text[:200]}")
            try:
                data = json.loads(resp.text)
            except json.JSONDecodeError:
                raise SourceError(f"JSON 이 아닌 응답: {resp.text[:200]}")
            if data.get("resultCode") != SUCCESS:
                raise SourceError(f"resultCode {data.get('resultCode')} {data.get('resultMsg', '')}")
            result = data.get("result") or []
            if isinstance(result, dict):
                result = [result]
            out.extend(result)
            total = int(data.get("totalCount") or 0)
            if not result or len(out) >= total:
                break
        return out

    def job_codes(self, item):
        codes = set(str(item.get("ncsCdLst") or "").split(","))
        return codes & config.ALIO_ELECTRIC_NCS

    def normalize(self, item):
        sn = clean(item.get("recrutPblntSn"))
        title = clean(item.get("recrutPbancTtl"))
        if not sn or not title:
            return None
        summary_parts = [
            ("지원자격", clean(item.get("aplyQlfcCn"))),
            ("우대", clean(item.get("prefCn"))),
        ]
        summary = "\n".join(f"[{k}] {v}" for k, v in summary_parts if v) or None
        return Posting(
            source=self.name,
            source_id=sn,
            title=title,
            company=clean(item.get("instNm")),
            company_type="공공기관",
            job_field=clean(item.get("ncsCdNmLst")),
            work_region=clean(item.get("workRgnNmLst")),
            career=clean(item.get("recrutSeNm")),
            education=clean(item.get("acbgCondNmLst")),
            employment_type=clean(item.get("hireTypeNmLst")),
            posted_date=to_iso_date(item.get("pbancBgngYmd")),
            site_updated=to_iso_datetime(item.get("pbancBgngYmd")),
            site_updated_kind="공고 시작" if item.get("pbancBgngYmd") else None,
            deadline=to_iso_date(item.get("pbancEndYmd")),
            url=VIEW_URL.format(sn=sn),
            summary=summary[:1500] if summary else None,
        )

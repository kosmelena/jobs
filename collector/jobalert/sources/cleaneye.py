"""클린아이 잡플러스(지방공기업·지방출자출연기관) — 공공데이터포털 15159757.

요청 주소: https://apis.data.go.kr/B551982/openApiEmployInfo (공식 페이지 확인)
기능 경로(/openXmlEmployInfo)·필수 파라미터(type=xml, sidoCd)·경남 코드(007015)·
응답 태그(NO, ENT_NAME, ENT_TITLE, SIDO_CD, LOCAL_NAME, PUB_END_DATE, URL 등)는
공개된 실사용 기록을 참고했다. 2026-12-11 0단계 점검에서 실제 응답 확인(경남 94건).
- 응답 형식: XML / 일일 호출 한도: 개발계정 10,000건 (공식 페이지)
- 참고 기록상 WORK_PLACE 칸은 'null' 글자로만 와서 쓸 수 없었다고 함 → LOCAL_NAME, SIDO_CD 사용
"""
from __future__ import annotations

from .. import config
from ..models import Posting
from .base import Source, SourceError, clean, decoded_key, first, http_get, to_iso_date, xml_items, to_iso_datetime

BASE = "https://apis.data.go.kr/B551982/openApiEmployInfo"


class CleaneyeSource(Source):
    name = "cleaneye"
    label = "클린아이 잡플러스(지방공기업)"
    verified = True

    def is_enabled(self):
        if not config.data_go_kr_key():
            return False, "DATA_GO_KR_SERVICE_KEY 미설정"
        return True, ""

    def fetch_raw(self):
        resp = http_get(f"{BASE}/openXmlEmployInfo", {
            "serviceKey": decoded_key(config.data_go_kr_key()),
            "type": "xml",
            "sidoCd": config.CLEANEYE_GYEONGNAM_SIDO,
        })
        if resp.status_code != 200:
            raise SourceError(f"HTTP {resp.status_code}: {resp.text[:200]}")
        code, msg, items = xml_items(resp.text)
        # 참고 기록: 결과 없음은 코드 3(오류 아님)
        if code is not None and code.strip() not in ("00", "0", "3", "03"):
            raise SourceError(f"resultCode {code} {msg or ''}")
        return items

    def normalize(self, item):
        no = clean(item.get("NO"))
        title = clean(item.get("ENT_TITLE"))
        if not no or not title:
            return None
        local = clean(item.get("LOCAL_NAME"))
        sido = clean(item.get("SIDO_CD"))
        work_place = clean(item.get("WORK_PLACE"))
        address = clean(item.get("ADDRESS"))
        # 근무지 칸이 비어 있으면(실측: WORK_PLACE 가 'null' 글자) 기관 주소로 판단하고, 근거를 '기관 소재지'로 표시
        if work_place or local:
            region, basis = " ".join(filter(None, [work_place, local, sido])), "근무지"
        elif address:
            region, basis = address, "기관 소재지"
        else:
            region, basis = sido, "근무지"
        return Posting(
            source=self.name,
            source_id=no,
            title=title,
            company=clean(item.get("ENT_NAME")),
            company_type=first([clean(item.get("ENT_GB")), "지방공기업"]),
            job_field=clean(item.get("ENT_RECRUIT")),
            work_region=region or None,
            region_basis=basis,
            career=clean(item.get("EMPLOY_GB")),
            employment_type=clean(item.get("JOB_TYPE")),
            salary=clean(item.get("YEARINCOME")),
            posted_date=to_iso_date(item.get("PUB_DATE")),
            site_updated=to_iso_datetime(item.get("UPD_DATE") or item.get("PUB_DATE")),
            site_updated_kind="수정" if clean(item.get("UPD_DATE")) else ("등록" if item.get("PUB_DATE") else None),
            deadline=to_iso_date(item.get("PUB_END_DATE")),
            url=clean(item.get("URL")) or f"https://job.cleaneye.go.kr/user/ypCareersData.do?idx={no}",
            summary=(clean(item.get("DUTY_DETAIL")) or "")[:1500] or None,
        )

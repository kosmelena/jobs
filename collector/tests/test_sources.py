"""수집 모듈: 인증키 없을 때 비활성, 응답 정규화(가짜 응답).

주의: 아래 응답은 공개 참고자료의 칸 이름으로 만든 '가짜 예시'다. 실제 응답 형태는 0단계 점검으로 확인한다.
"""
import json

import pytest

from jobalert.sources import AlioSource, CleaneyeSource, GojobsSource, GyeongnamSource, SaraminSource
from jobalert.sources import base as base_mod
from jobalert.sources.base import SourceError, mask, to_iso_date


class Resp:
    def __init__(self, text, status=200):
        self.text, self.status_code = text, status


@pytest.fixture
def key(monkeypatch):
    monkeypatch.setenv("DATA_GO_KR_SERVICE_KEY", "abc%2Bdef")


def patch_http(monkeypatch, module, text, status=200):
    calls = []

    def fake(url, params, retries=2):
        calls.append((url, params))
        return Resp(text, status)

    monkeypatch.setattr(module, "http_get", fake)
    return calls


@pytest.mark.parametrize("cls", [AlioSource, CleaneyeSource, GojobsSource, GyeongnamSource, SaraminSource])
def test_disabled_without_key(monkeypatch, cls):
    monkeypatch.delenv("DATA_GO_KR_SERVICE_KEY", raising=False)
    r = cls().run()
    assert r.status == "disabled"


def test_alio_normalize(monkeypatch, key):
    from jobalert.sources import alio
    body = {"resultCode": 200, "totalCount": 1, "result": [{
        "recrutPblntSn": 307001, "instNm": "한국예시공사", "recrutPbancTtl": "2026년 전기직 채용",
        "ncsCdLst": "R600019", "ncsCdNmLst": "전기.전자", "workRgnNmLst": "경남", "pbancBgngYmd": "20261201",
        "pbancEndYmd": "20261220", "hireTypeNmLst": "정규직"}]}
    calls = patch_http(monkeypatch, alio, json.dumps(body))
    r = AlioSource(max_pages=1).run()
    assert r.status == "ok"
    p = r.postings[0]
    assert p.deadline == "2026-12-20" and p.url.endswith("idx=307001")
    assert r.extra_codes["307001"] == {"R600019"}
    assert calls[0][1]["serviceKey"] == "abc+def"  # 인코딩된 키도 풀어서 보냄


def test_alio_error_code(monkeypatch, key):
    from jobalert.sources import alio
    patch_http(monkeypatch, alio, json.dumps({"resultCode": 401, "resultMsg": "인증 실패"}))
    r = AlioSource(max_pages=1).run()
    assert r.status == "error" and "401" in r.message


def test_gateway_error_xml(monkeypatch, key):
    from jobalert.sources import gojobs
    xml = ("<OpenAPI_ServiceResponse><cmmMsgHeader><returnAuthMsg>SERVICE_KEY_IS_NOT_REGISTERED_ERROR"
           "</returnAuthMsg><returnReasonCode>30</returnReasonCode></cmmMsgHeader></OpenAPI_ServiceResponse>")
    patch_http(monkeypatch, gojobs, xml)
    r = GojobsSource().run()
    assert r.status == "error" and "30" in r.message


def test_gojobs_normalize(monkeypatch, key):
    from jobalert.sources import gojobs
    xml = ("<response><header><resultCode>00</resultCode></header><body><items><item>"
           "<idx>555</idx><title>시설관리(전기) 기간제 채용</title><insttname>진주시</insttname>"
           "<areaname>경상남도 진주시</areaname><regdate>20261210</regdate><enddate>20261218</enddate>"
           "</item></items></body></response>")
    patch_http(monkeypatch, gojobs, xml)
    r = GojobsSource().run()
    p = r.postings[0]
    assert p.company == "진주시" and p.deadline == "2026-12-18"


def test_cleaneye_null_text_cleaned(monkeypatch, key):
    from jobalert.sources import cleaneye
    xml = ("<response><header><resultCode>00</resultCode></header><body><items><item>"
           "<NO>9</NO><ENT_NAME>진주시시설관리공단</ENT_NAME><ENT_TITLE>전기 시설관리 직원 채용</ENT_TITLE>"
           "<WORK_PLACE>null</WORK_PLACE><SIDO_CD>경상남도</SIDO_CD><LOCAL_NAME>경상남도 진주시</LOCAL_NAME>"
           "<PUB_END_DATE>9999-09-09</PUB_END_DATE></item></items></body></response>")
    patch_http(monkeypatch, cleaneye, xml)
    p = CleaneyeSource().run().postings[0]
    assert "null" not in (p.work_region or "")
    assert p.deadline is None  # 상시채용은 임의 날짜로 두지 않음


def test_gyeongnam_board(monkeypatch, key):
    monkeypatch.setenv("GYEONGNAM_PATH", "x")
    from jobalert.sources import gyeongnam
    body = {"response": {"header": {"resultCode": "00"}, "body": {"items": {"item": [
        {"entid": "77", "title": "[진주] 전기안전관리자 채용", "contents": "…", "author": "OO산업", "regDate": "2026-12-10"}]}}}}
    patch_http(monkeypatch, gyeongnam, json.dumps(body))
    p = GyeongnamSource(max_pages=1).run().postings[0]
    assert p.url is None and p.deadline is None
    assert p.title.startswith("[진주]")


def test_mask_and_dates():
    assert "XYZ" not in mask("https://x?serviceKey=XYZ&a=1")
    assert to_iso_date("2026.12.05") == "2026-12-05"
    assert to_iso_date("") is None


def test_cleaneye_address_fallback(monkeypatch, key):
    from jobalert.sources import cleaneye
    xml = ("<response><header><resultCode>00</resultCode></header><body><items><item>"
           "<NO>10</NO><ENT_NAME>진주시시설관리공단</ENT_NAME><ENT_TITLE>전기 시설관리 기간제 채용</ENT_TITLE>"
           "<WORK_PLACE>null</WORK_PLACE><SIDO_CD>경상남도</SIDO_CD><LOCAL_NAME>-</LOCAL_NAME>"
           "<ADDRESS>경상남도 진주시 OO로 1</ADDRESS></item></items></body></response>")
    patch_http(monkeypatch, cleaneye, xml)
    from jobalert.filters import apply_first_filter
    p = apply_first_filter(CleaneyeSource().run().postings[0])
    assert p.region_basis == "기관 소재지" and p.filter_status == "candidate"
    assert "기관 소재지" in p.filter_reason


def test_gojobs_areacode_region(monkeypatch, key):
    from jobalert.sources import gojobs
    from jobalert.filters import apply_first_filter
    xml = ("<response><header><resultCode>00</resultCode></header><body><items><item>"
           "<idx>1</idx><title>[공군 교육사령부] 시설관리(전기) 공무직 채용</title><insttname>공군교육사령부</insttname>"
           "<areacode>48170</areacode></item><item>"
           "<idx>2</idx><title>전기기사 채용</title><insttname>OO초등학교</insttname><areacode>11530</areacode>"
           "</item></items></body></response>")
    patch_http(monkeypatch, gojobs, xml)
    a, b = [apply_first_filter(p) for p in GojobsSource().run().postings]
    assert a.work_region == "경상남도 진주시" and a.filter_status == "candidate" and a.region_basis == "지역코드"
    assert b.work_region == "서울" and b.filter_status == "excluded"


def test_gyeongnam_off_without_path(monkeypatch, key):
    monkeypatch.delenv("GYEONGNAM_PATH", raising=False)
    assert GyeongnamSource().run().status == "disabled"


def test_to_iso_datetime_keeps_time_only_when_given():
    from jobalert.sources.base import to_iso_datetime
    assert to_iso_datetime("20261211") == "2026-12-11"
    assert to_iso_datetime("2026-12-11") == "2026-12-11"
    assert to_iso_datetime("26/12/11") == "2026-12-11"
    assert to_iso_datetime("2026-12-11 16:08:30") == "2026-12-11T16:08"
    assert to_iso_datetime("20261211160830") == "2026-12-11T16:08"
    assert to_iso_datetime("2026-12-11 00:00:00") == "2026-12-11"
    assert to_iso_datetime("9999-09-09") is None
    assert to_iso_datetime("") is None


def test_work24_row_date_prefers_modified():
    from jobalert.sources.work24 import _row_date
    assert _row_date("시급 10,700원 등록일 : 26/12/10 수정일 : 2026-12-11 16:08") == ("2026-12-11T16:08", "수정")
    assert _row_date("등록일 2026.12.09") == ("2026-12-09", "등록")
    assert _row_date("날짜 없음") == (None, None)

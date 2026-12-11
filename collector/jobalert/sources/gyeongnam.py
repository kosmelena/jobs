"""경상남도 일자리정보 — 공공데이터포털 15062884.

공식 페이지에서 확인한 것:
- 요청 주소: https://apis.data.go.kr/6480000/gyeongnamwork
- 파라미터: ServiceKey(필수), pageNo(필수), numOfRows(필수), title(선택), resultType=json(선택)
- 응답: entid(고유번호), title, contents(내용), author(작성자), regDate(입력일자)
확인 필요:
- 주소 뒤에 붙는 기능 경로 이름이 공식 페이지 글자에 없다. 기본은 주소 그대로 호출하고,
  다르면 환경변수 GYEONGNAM_PATH 로 바꾼다(0단계 점검에서 확정).
- JSON 응답의 감싸는 구조(response.body.items.item 인지 등)도 실제 응답으로 확인 필요.
- 게시판 성격이라 근무지·마감일 칸이 따로 없다 → 제목·내용에서만 찾고, 모르면 '확인 필요'.
- 원문 링크 칸이 없다 → 링크는 비워 두고 화면에 '원문 확인 필요'로 표시.
"""
from __future__ import annotations

import json

from .. import config
from ..models import Posting
from .base import Source, SourceError, check_gateway_error, clean, decoded_key, http_get, to_iso_date

BASE = "https://apis.data.go.kr/6480000/gyeongnamwork"


def _find_items(data):
    """JSON 안 어디에 목록이 있는지 모르므로 흔한 모양을 차례로 찾는다."""
    if isinstance(data, list):
        return data
    if not isinstance(data, dict):
        return []
    for path in (("response", "body", "items", "item"), ("response", "body", "items"),
                 ("body", "items", "item"), ("body", "items"), ("items", "item"), ("items",), ("data",)):
        cur = data
        for k in path:
            cur = cur.get(k) if isinstance(cur, dict) else None
            if cur is None:
                break
        if cur is not None:
            return cur if isinstance(cur, list) else [cur]
    return []


def _result_code(data):
    for path in (("response", "header", "resultCode"), ("header", "resultCode"), ("resultCode",)):
        cur = data
        for k in path:
            cur = cur.get(k) if isinstance(cur, dict) else None
        if cur is not None:
            return str(cur)
    return None


class GyeongnamSource(Source):
    name = "gyeongnam"
    label = "경상남도 일자리정보"
    verified = False

    def __init__(self, rows: int = 100, max_pages: int = 3):
        self.rows = rows
        self.max_pages = max_pages

    def is_enabled(self):
        if not config.data_go_kr_key():
            return False, "DATA_GO_KR_SERVICE_KEY 미설정"
        # 2026-12-11 점검: 공식 주소와 흔한 기능 경로 5개 모두 오류 12(서비스 없음·폐기).
        # 맞는 경로를 찾아 GYEONGNAM_PATH 를 넣기 전까지는 매번 실패하지 않게 꺼 둔다.
        if not config.env("GYEONGNAM_PATH"):
            return False, "API 주소 확인 필요(오류 12: 서비스 없음·폐기) — GYEONGNAM_PATH 설정 시 켜짐"
        return True, ""

    def fetch_raw(self):
        path = config.env("GYEONGNAM_PATH", "") or ""
        url = BASE + (("/" + path.strip("/")) if path else "")
        out = []
        for page in range(1, self.max_pages + 1):
            resp = http_get(url, {
                "ServiceKey": decoded_key(config.data_go_kr_key()),
                "pageNo": page, "numOfRows": self.rows, "resultType": "json",
            })
            check_gateway_error(resp.text)
            if resp.status_code != 200:
                raise SourceError(f"HTTP {resp.status_code}: {resp.text[:200]}")
            try:
                data = json.loads(resp.text)
            except json.JSONDecodeError:
                raise SourceError(f"JSON 이 아닌 응답(기능 경로 확인 필요): {resp.text[:200]}")
            code = _result_code(data)
            if code not in (None, "00", "0", "200"):
                raise SourceError(f"resultCode {code}")
            items = _find_items(data)
            out.extend(items)
            if len(items) < self.rows:
                break
        return out

    def normalize(self, item):
        entid = clean(item.get("entid"))
        title = clean(item.get("title"))
        if not entid or not title:
            return None
        return Posting(
            source=self.name,
            source_id=entid,
            title=title,
            company=clean(item.get("author")),
            company_type="경남 일자리 게시판",
            work_region=None,  # 근무지 칸 없음 → 제목에서만 참고
            posted_date=to_iso_date(item.get("regDate")),
            deadline=None,     # 마감일 칸 없음 → 지어내지 않음
            url=None,
            summary=(clean(item.get("contents")) or "")[:1500] or None,
        )

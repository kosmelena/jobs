"""수집 모듈 공통 틀.

새 출처(사람인, 검색 API, 전문협회 등)를 붙일 때는 Source 를 상속해서
fetch_raw()와 normalize() 두 가지만 만들면 된다.
"""
from __future__ import annotations

import re
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from typing import Any, Iterable
from urllib.parse import unquote

import requests

from ..models import Posting

USER_AGENT = "jinju-job-alert/0.1 (personal, non-commercial)"
TIMEOUT = 30


class SourceDisabled(Exception):
    """인증키가 없는 등 실행할 수 없는 상태 (실패가 아니라 '비활성')."""


class SourceError(Exception):
    """API 가 오류를 돌려준 경우. 메시지에 인증키는 넣지 않는다."""


@dataclass
class FetchResult:
    source: str
    status: str = "ok"          # ok / disabled / error
    message: str = ""
    raw_count: int = 0
    postings: list[Posting] = field(default_factory=list)
    extra_codes: dict[str, set[str]] = field(default_factory=dict)  # source_id → NCS 등 코드


class Source:
    name: str = "base"
    label: str = "기본"
    # 공식 명세/실호출로 확인했는지. 실제 응답을 확인하기 전에는 False 로 둔다.
    verified: bool = False

    def is_enabled(self) -> tuple[bool, str]:
        return True, ""

    def fetch_raw(self) -> list[Any]:
        raise NotImplementedError

    def normalize(self, item: Any) -> Posting | None:
        raise NotImplementedError

    def job_codes(self, item: Any) -> set[str]:
        return set()

    def run(self) -> FetchResult:
        ok, why = self.is_enabled()
        if not ok:
            return FetchResult(self.name, status="disabled", message=why)
        try:
            items = self.fetch_raw()
        except SourceDisabled as e:
            return FetchResult(self.name, status="disabled", message=str(e))
        except Exception as e:  # 한 출처가 실패해도 다른 출처는 계속
            return FetchResult(self.name, status="error", message=mask(str(e)))
        result = FetchResult(self.name, raw_count=len(items))
        for item in items:
            try:
                p = self.normalize(item)
            except Exception as e:
                result.message += f"정규화 실패 1건({type(e).__name__}); "
                continue
            if p is None:
                continue
            result.postings.append(p)
            codes = self.job_codes(item)
            if codes:
                result.extra_codes[p.source_id] = codes
        return result


# ---------------------------------------------------------------- 공통 도구

def mask(text: str) -> str:
    """로그에 인증키가 찍히지 않게 serviceKey 값을 가린다."""
    return re.sub(r"(?i)(service_?key=)[^&\s'\"]+", r"\1***", text)


def decoded_key(key: str) -> str:
    """공공데이터포털은 Encoding/Decoding 두 형태의 키를 준다. 어느 쪽을 넣어도 되게 한 번 풀어 둔다."""
    return unquote(key) if "%" in key else key


def http_get(url: str, params: dict, retries: int = 2) -> requests.Response:
    last: Exception | None = None
    for attempt in range(retries + 1):
        try:
            resp = requests.get(url, params=params, timeout=TIMEOUT, headers={"User-Agent": USER_AGENT})
            if resp.status_code >= 500 and attempt < retries:
                time.sleep(2 * (attempt + 1))
                continue
            return resp
        except requests.RequestException as e:
            last = e
            if attempt < retries:
                time.sleep(2 * (attempt + 1))
    raise SourceError(mask(f"요청 실패: {last}"))


def check_gateway_error(text: str) -> None:
    """공공데이터포털 게이트웨이 오류(HTTP 200 이어도 올 수 있음)를 찾아 예외로 바꾼다."""
    m = re.search(r"<returnReasonCode>\s*(\d+)\s*</returnReasonCode>", text)
    if m and m.group(1) != "00":
        msg = re.search(r"<returnAuthMsg>\s*([^<]*)</returnAuthMsg>", text)
        raise SourceError(f"공공데이터포털 오류 코드 {m.group(1)} ({msg.group(1) if msg else ''}) — 코드 표는 README 참고")


def xml_items(text: str, item_tag: str = "item") -> tuple[str | None, str | None, list[dict[str, str]]]:
    """XML 응답에서 (resultCode, resultMsg, item 목록)을 꺼낸다."""
    check_gateway_error(text)
    root = ET.fromstring(text)
    code = root.findtext(".//resultCode")
    msg = root.findtext(".//resultMsg")
    items = []
    for el in root.iter(item_tag):
        items.append({child.tag: (child.text or "").strip() for child in el})
    return code, msg, items


def clean(value: Any) -> str | None:
    """빈 값, '-', 'null' 글자 등을 None 으로."""
    if value is None:
        return None
    s = str(value).strip()
    if s in ("", "-", "null", "NULL", "None", "없음"):
        return None
    return s


def to_iso_date(value: Any) -> str | None:
    """'20261220', '2026-12-20', '2026.12.20' → '2026-12-20'. 상시(9999-…)는 None."""
    s = clean(value)
    if not s:
        return None
    digits = re.sub(r"\D", "", s)[:8]
    if len(digits) != 8:
        return None
    if digits.startswith("9999"):
        return None
    return f"{digits[:4]}-{digits[4:6]}-{digits[6:]}"


def to_iso_datetime(value: Any) -> str | None:
    """사이트 날짜(+시각) → 'YYYY-MM-DD' 또는 'YYYY-MM-DDTHH:MM'.

    '20261211', '2026-12-11', '26/12/11', '2026-12-11 16:08:00', '20261211160800' 등을 받는다.
    시각이 없으면 날짜만 돌려준다(시각을 지어내지 않음).
    """
    s = clean(value)
    if not s:
        return None
    m = re.match(r"^\s*(\d{2}|\d{4})[-./](\d{1,2})[-./](\d{1,2})(?:[ T]+(\d{1,2}):(\d{2}))?", s)
    if m:
        y, mo, d, hh, mm = m.groups()
        if len(y) == 2:
            y = "20" + y
        date = f"{y}-{int(mo):02d}-{int(d):02d}"
    else:
        digits = re.sub(r"\D", "", s)
        if len(digits) < 8:
            return None
        date = f"{digits[:4]}-{digits[4:6]}-{digits[6:8]}"
        hh, mm = (digits[8:10], digits[10:12]) if len(digits) >= 12 else (None, None)
    if date.startswith("9999"):
        return None
    # 00:00 은 '시각 없음'을 0으로 채운 경우가 많아 날짜만 쓴다
    if hh is not None and mm is not None and not (int(hh) == 0 and int(mm) == 0):
        return f"{date}T{int(hh):02d}:{int(mm):02d}"
    return date


def first(items: Iterable[str | None]) -> str | None:
    for i in items:
        if i:
            return i
    return None

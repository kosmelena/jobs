"""중복 제거용 키 만들기.

- 같은 출처의 같은 공고: source + source_id 로 찾는다.
- 다른 출처에서 같은 공고: 기업명 + 제목 + 마감일을 정규화한 '지문'으로 대표 공고 하나에 묶는다.
- 같은 기업이라도 제목(직무)이나 마감일(차수)이 다르면 다른 공고로 둔다.
"""
from __future__ import annotations

import hashlib
import re
from urllib.parse import urlsplit, urlunsplit, parse_qsl, urlencode

from .models import Posting

_NOISE = re.compile(r"[\s\(\)\[\]{}<>【】〔〕「」『』·ㆍ・,./_\-:~!?'\"]")
_COMPANY_NOISE = re.compile(r"(주식회사|\(주\)|㈜|\(유\)|\(재\)|\(사\))")
_TRACKING_PARAMS = {"utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content", "ref"}


def norm_text(text: str | None) -> str:
    if not text:
        return ""
    return _NOISE.sub("", text).lower()


def norm_company(text: str | None) -> str:
    if not text:
        return ""
    return norm_text(_COMPANY_NOISE.sub("", text))


def norm_url(url: str | None) -> str | None:
    if not url:
        return None
    url = url.strip()
    if not re.match(r"^https?://", url, re.I):
        url = "https://" + url
    parts = urlsplit(url)
    query = urlencode(sorted((k, v) for k, v in parse_qsl(parts.query) if k not in _TRACKING_PARAMS))
    return urlunsplit((parts.scheme.lower(), parts.netloc.lower(), parts.path.rstrip("/"), query, ""))


def source_key(p: Posting) -> str:
    return f"{p.source}:{p.source_id}"


def fingerprint(p: Posting) -> str:
    raw = "|".join([norm_company(p.company), norm_text(p.title), p.deadline or ""])
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:20]

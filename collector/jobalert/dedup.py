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


# ── 다른 사이트의 같은 공고 찾기 (2026-12-12) ──
# 사이트마다 제목 앞뒤에 [진주]·(주)회사명·'채용' 같은 말을 붙이거나 마감일을 안 적기도 해서
# 지문(회사+제목+마감일 완전 일치)만으로는 못 묶는 경우가 많다. 그래서
#   ① 회사 이름이 같고 ② 제목 핵심이 거의 같고 ③ 마감일이 같거나 한쪽이 비어 있으면 같은 공고로 본다.
# 같은 사이트 안의 서로 다른 공고(ID가 다름)는 절대 묶지 않는다.
_BRACKETED = re.compile(r"\[[^\]]{0,15}\]|【[^】]{0,15}】|<[^>]{0,15}>")
_TITLE_FILLER = re.compile(r"(채용공고|채용|모집공고|모집|구인|공고|사원|직원|인재|각부문|부문|및|모십니다|합니다|급구|긴급)")
_DISTINCT = ("신입", "경력", "계약", "정규", "인턴", "기사", "산업기사", "기능사", "주간", "야간", "교대")
SIMILAR_MIN = 0.75


def title_core(title: str | None, company: str | None = None) -> str:
    t = _BRACKETED.sub(" ", title or "")
    t = _COMPANY_NOISE.sub(" ", t)
    c = norm_company(company)
    t = norm_text(t)
    if c and len(c) >= 2:
        t = t.replace(c, "")
    return _TITLE_FILLER.sub("", t)


def _bigrams(s: str) -> set[str]:
    return {s[i:i + 2] for i in range(len(s) - 1)} if len(s) > 1 else {s}


def title_similarity(a: str, b: str) -> float:
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    # 신입/경력, 주간/야간처럼 서로 다른 모집을 가르는 말이 한쪽에만 있으면 다른 공고
    for w in _DISTINCT:
        if (w in a) != (w in b) and (w in a or w in b) and any(x in (b if w in a else a) for x in _DISTINCT if x != w):
            return 0.0
    short, long_ = sorted((a, b), key=len)
    if len(short) >= 6 and short in long_:
        return 0.9
    x, y = _bigrams(a), _bigrams(b)
    return 2 * len(x & y) / (len(x) + len(y))


def _deadline_ok(a: str | None, b: str | None) -> bool:
    return not a or not b or a == b


def find_duplicate(p: Posting, candidates: dict[str, dict]) -> str | None:
    """같은 회사 공고들(candidates) 중에서 p 와 같은 공고를 찾는다. 없으면 None."""
    core = title_core(p.title, p.company)
    best, best_score = None, SIMILAR_MIN
    for doc_id, d in candidates.items():
        if d.get("filter_status") == "merged":
            continue
        if any(s.get("source") == p.source for s in d.get("sources", [])):
            continue   # 같은 사이트의 다른 공고 번호 → 다른 공고
        if not _deadline_ok(p.deadline, d.get("deadline")):
            continue
        score = title_similarity(core, title_core(d.get("title"), d.get("company")))
        if score >= best_score:
            best, best_score = doc_id, score
    return best


def docs_same(a: dict, b: dict) -> bool:
    """이미 저장된 두 공고가 같은 공고인지(한 번 정리용)."""
    if {s.get("source") for s in a.get("sources", [])} & {s.get("source") for s in b.get("sources", [])}:
        return False
    if not _deadline_ok(a.get("deadline"), b.get("deadline")):
        return False
    return title_similarity(title_core(a.get("title"), a.get("company")),
                            title_core(b.get("title"), b.get("company"))) >= SIMILAR_MIN


# ── 원출처 고르기 ──
# 1) 회사·기관 자체 홈페이지 링크  2) 공공기관 공시(잡알리오·클린아이·나라일터)
# 3) 경남일자리포털에 직접 등록된 공고  4) 그 밖에는 사이트에 가장 먼저 올라온 곳(날짜 같으면 앱이 먼저 찾은 곳)
PORTAL_HOSTS = ("saramin.co.kr", "jobkorea.co.kr", "incruit.com", "work24.go.kr", "work.go.kr", "giba.or.kr",
                "alio.go.kr", "cleaneye.go.kr", "gojobs.go.kr", "jobplanet.co.kr", "wanted.co.kr",
                "albamon.co.kr", "alba.co.kr", "jasoseol.com", "linkareer.com", "catch.co.kr", "jobkorea.kr")
OFFICIAL_SOURCES = {"alio": "공공기관 공시(잡알리오)", "cleaneye": "지방공기업 공시(클린아이)",
                    "gojobs": "국가기관 공시(나라일터)"}


def url_host(url: str | None) -> str:
    try:
        return urlsplit(url or "").netloc.lower()
    except ValueError:
        return ""


def origin_reason(ref: dict) -> str | None:
    host = url_host(ref.get("url"))
    if host and not any(host == h or host.endswith("." + h) for h in PORTAL_HOSTS):
        return "회사 홈페이지"
    if ref.get("source") in OFFICIAL_SOURCES:
        return OFFICIAL_SOURCES[ref["source"]]
    if ref.get("source") == "giba" and "/ri/rcrtNoti/gnRcrt/" in (ref.get("url") or ""):
        return "경남일자리포털 직접 등록"
    return None


def choose_primary(sources: list[dict]) -> tuple[dict | None, str]:
    links = [s for s in sources if s.get("url")]
    if not links:
        return None, ""
    rank = ["회사 홈페이지"] + list(OFFICIAL_SOURCES.values()) + ["경남일자리포털 직접 등록"]
    origins = [(rank.index(r), s, r) for s in links if (r := origin_reason(s))]
    if origins:
        _, s, r = min(origins, key=lambda x: x[0])
        return s, f"원출처({r})"
    if len(links) == 1:
        return links[0], ""
    s = min(links, key=lambda x: (x.get("posted") or "9999", x.get("first_seen") or "9999"))
    return s, "가장 먼저 올라온 곳"


def apply_primary(doc: dict) -> dict:
    ref, why = choose_primary(doc.get("sources", []))
    if ref:
        doc["url"] = ref.get("url")
        doc["primary_source"] = ref.get("source")
        doc["primary_reason"] = why
    return doc

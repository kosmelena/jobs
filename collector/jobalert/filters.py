"""1차 거르기: 지역 + 직무 키워드.

원칙(기획서 v2 2-2)
- 띄어쓰기·괄호·약어를 정규화해서 찾는다. 예: '전기 설계', '전기(배전)감리', '공무(전기)'
- 근무지가 불명확하면 지어내지 않고 '확인 필요'로 둔다.
- 경남 고성군과 강원 고성군을 구분한다.
- 공공기관 통합공채는 제목에 전기·진주가 없어도 첨부에 있을 수 있으므로 버리지 않고 '확인 필요'.
- 여기서는 지원자 자격(자격증·경력) 충족 여부로 거르지 않는다.
"""
from __future__ import annotations

import re

from . import config
from .models import (
    Posting,
    STATUS_CANDIDATE,
    STATUS_EXCLUDED,
    STATUS_NEEDS_REVIEW,
)

_BRACKETS = "()[]{}<>【】〔〕「」『』"
_SEPARATORS = " \t\r\n·ㆍ・/,_-"

# 경남이 아닌 광역 시·도 이름 (이 이름만 있고 대상 시·군이 없으면 대상 지역 아님)
_OTHER_PROVINCES = [
    "서울", "부산", "대구", "인천", "광주", "대전", "울산", "세종", "경기",
    "강원", "충북", "충남", "충청", "전북", "전남", "전라", "경북", "경상북도", "제주",
]
_GYEONGNAM_NAMES = ["경남", "경상남도"]
# 경남 18개 시·군 (대상 지역이 아닌 시·군만 나오면 '대상 아님'으로 본다)
_GYEONGNAM_CITIES = ["창원", "진주", "통영", "사천", "김해", "밀양", "거제", "양산", "의령", "함안",
                     "창녕", "고성", "남해", "하동", "산청", "함양", "거창", "합천"]
_NATIONWIDE = ["전국", "전지역", "본사및지사", "근무지별"]

# 여러 분야를 한꺼번에 뽑는 공채로 보이는 제목 (첨부 모집표에 전기 직무가 있을 수 있음)
_UNIFIED_PATTERNS = re.compile(
    r"(신규\s*직원|신입\s*직원|공개\s*채용|통합\s*채용|공무직|직원\s*(채용|모집)|각\s*분야|분야별|직렬별)"
)
PUBLIC_SOURCES = {"alio", "cleaneye", "gojobs", "gyeongnam"}


def _squash(text: str) -> str:
    for ch in _SEPARATORS:
        text = text.replace(ch, "")
    return text.upper()


def normalized_forms(text: str) -> list[str]:
    """비교용 문자열 여러 형태를 만든다.

    1) 공백·괄호 기호만 제거: '전기 설계' → '전기설계'
    2) 괄호 안 내용 제거:     '전기(배전)감리' → '전기감리'
    3) 괄호 내용을 앞으로:    '공무(전기)' → '전기공무'
    """
    if not text:
        return []
    forms = []
    no_brackets = text
    for ch in _BRACKETS:
        no_brackets = no_brackets.replace(ch, "")
    forms.append(_squash(no_brackets))
    forms.append(_squash(re.sub(r"[\(\[【〔][^\)\]】〕]*[\)\]】〕]", "", text)))
    forms.append(
        _squash(re.sub(r"([가-힣A-Za-z]+)\s*[\(\[]([^\)\]]+)[\)\]]", r"\2\1", text))
    )
    return list(dict.fromkeys(forms))


def match_keywords(text: str) -> tuple[list[str], str | None]:
    """(찾은 키워드 목록, 등급) 등급: core / related / broad / None"""
    forms = normalized_forms(text)
    found_core = [k for k in config.CORE_KEYWORDS if any(_squash(k) in f for f in forms)]
    found_rel = [k for k in config.RELATED_KEYWORDS if any(_squash(k) in f for f in forms)]
    if found_core or found_rel:
        return found_core + found_rel, ("core" if found_core else "related")
    found_broad = [k for k in config.BROAD_KEYWORDS if any(_squash(k) in f for f in forms)]
    if found_broad:
        return found_broad, "broad"
    return [], None


def classify_region(region_text: str | None) -> tuple[str, str | None]:
    """근무지 원문으로 지역 판단. (상태, 찾은 지명)

    상태: core(핵심) / adjacent(인접) / out(대상 아님) / unknown(확인 필요)
    회사 본사 주소로 근무지를 추정하지 않도록, 출처가 '근무지'로 준 값만 넣는다.
    """
    text = _squash(region_text or "")
    if not text:
        return "unknown", None

    has_gyeongnam = any(n in text for n in _GYEONGNAM_NAMES)
    regions = config.CORE_REGIONS + config.ADJACENT_REGIONS + config.enabled_optional_regions()
    for name in regions:
        if name not in text:
            continue
        if name == "고성":
            # 강원 고성군 구분: 강원이 함께 있고 경남 표시가 없으면 대상 아님
            if "강원" in text and not has_gyeongnam:
                continue
            if not has_gyeongnam and not any(o in text for o in ("고성군", "고성읍")):
                # '고성'만 있고 도 이름이 없으면 단정하지 않는다
                return "unknown", "고성(경남/강원 미확인)"
        kind = "core" if name in config.CORE_REGIONS else "adjacent"
        return kind, name

    if any(n in text for n in _NATIONWIDE):
        return "unknown", None
    other_cities = [c for c in _GYEONGNAM_CITIES if c in text and c not in regions]
    if other_cities:
        return "out", None
    if has_gyeongnam:
        # 경남인데 시·군이 안 나옴 → 진주 혁신도시 기관 등일 수 있어 확인 필요
        return "unknown", "경남(시·군 미확인)"
    if any(p in text for p in _OTHER_PROVINCES):
        return "out", None
    return "unknown", None


def looks_unified(p: Posting) -> bool:
    return p.source in PUBLIC_SOURCES and bool(_UNIFIED_PATTERNS.search(p.title or ""))


def apply_first_filter(p: Posting, extra_job_codes: set[str] | None = None) -> Posting:
    """Posting 에 1차 거르기 결과를 채워서 돌려준다."""
    job_text = " ".join(filter(None, [p.title, p.job_field, p.summary]))
    keywords, grade = match_keywords(job_text)
    if extra_job_codes:
        keywords = keywords + [f"NCS:{c}" for c in sorted(extra_job_codes)]
        grade = grade or "ncs"
    p.matched_keywords = keywords

    region_status, region_name = classify_region(p.work_region)
    basis = p.region_basis or ("근무지" if p.work_region else None)
    if region_status == "unknown":
        # 근무지로 판단이 안 되면 제목의 지명(예: '[진주시] ...'), 그다음 기관명(예: '경상남도 진주시')을 참고
        for text, label in ((p.title, "제목"), (p.company, "기관명")):
            t_status, t_name = classify_region(text)
            if t_status in ("core", "adjacent", "out"):
                region_status, region_name, basis = t_status, t_name, f"{label} 기준"
                break
    p.region_status = region_status
    p.matched_region = region_name
    p.region_basis = basis

    p.is_unified_recruit = grade is None and looks_unified(p)

    if region_status == "out":
        p.filter_status, p.filter_reason = STATUS_EXCLUDED, f"근무지가 대상 지역 아님({basis or '근무지'})"
    elif grade is None and not p.is_unified_recruit:
        p.filter_status, p.filter_reason = STATUS_EXCLUDED, "전기 관련 키워드 없음"
    elif p.is_unified_recruit and region_status in ("core", "adjacent"):
        # 진주·사천 공공기관 통합공채(예: 신입사원 공개채용)는 전기 직렬이 첨부 모집표에만 있는 경우가 많아
        # 새 공고에 보여 준다(앱에 '📎 통합공채·첨부 확인' 표시). 전기와 무관하면 AI 판단에서 걸러진다.
        p.filter_status = STATUS_CANDIDATE
        p.filter_reason = f"{region_name} 공공기관 통합공채: 첨부(모집표)에서 전기 직렬 확인 필요"
    elif p.is_unified_recruit:
        p.filter_status = STATUS_NEEDS_REVIEW
        p.filter_reason = "통합공채 의심: 첨부(모집표)에서 전기 직무·근무지 확인 필요"
    elif region_status == "unknown":
        p.filter_status = STATUS_NEEDS_REVIEW
        p.filter_reason = f"근무지 확인 필요({region_name or '근무지 미표기'})"
    else:
        p.filter_status = STATUS_CANDIDATE
        p.filter_reason = f"{region_name}({basis or '근무지'}) · {', '.join(keywords[:3])}"
    return p

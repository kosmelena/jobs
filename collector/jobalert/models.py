"""공고 표준 데이터 모델.

출처마다 응답 모양이 다르므로, 각 수집 모듈은 응답을 이 Posting 하나로 바꿔서 넘긴다.
값을 모르면 지어내지 않고 None 으로 둔다(화면에는 '미기재'로 표시).
"""
from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Optional

# 1차 거르기 결과
STATUS_CANDIDATE = "candidate"        # 지역·직무 키워드 통과 (2차 판정 전 테스트 후보)
STATUS_NEEDS_REVIEW = "needs_review"  # 지역 또는 직무가 불명확 → 확인 필요
STATUS_EXCLUDED = "excluded"          # 1차 제외 (사유 기록)

# 2차 판정(2단계에서 구현). 1단계에서는 항상 '미판정'
JOB_CLASS_PENDING = "pending"


@dataclass
class SourceRef:
    """이 공고를 어디서 발견했는지."""
    source: str                 # 수집원 이름 (예: alio)
    source_id: str              # 출처의 원본 공고 ID
    url: Optional[str] = None   # 원문 링크
    first_seen: Optional[str] = None
    last_seen: Optional[str] = None


@dataclass
class Posting:
    source: str
    source_id: str
    title: str
    company: Optional[str] = None
    company_type: Optional[str] = None   # 공기업/지방공기업/국가기관/민간 등
    job_field: Optional[str] = None      # 모집분야(출처가 준 값)
    work_region: Optional[str] = None    # 출처가 준 근무지 원문
    career: Optional[str] = None
    education: Optional[str] = None
    employment_type: Optional[str] = None
    salary: Optional[str] = None
    posted_date: Optional[str] = None    # YYYY-MM-DD
    deadline: Optional[str] = None       # YYYY-MM-DD, 상시채용은 None
    # 채용 사이트가 알려 준 등록·수정 시각. 'YYYY-MM-DD' 또는 'YYYY-MM-DDTHH:MM'(시각을 줄 때만).
    # 사이트가 안 주면 None — 앱이 수집한 시각으로 대신 채우지 않는다.
    site_updated: Optional[str] = None
    site_updated_kind: Optional[str] = None  # 등록 / 수정 / 공고 시작
    url: Optional[str] = None
    summary: Optional[str] = None        # 출처가 준 본문/자격 요약(허용 범위 안에서만)
    is_unified_recruit: bool = False     # 통합공채 의심(첨부 확인 필요)

    # 1차 거르기 결과 (filters.py 가 채움)
    region_status: Optional[str] = None  # core/adjacent/out/unknown
    matched_region: Optional[str] = None
    region_basis: Optional[str] = None   # 지역 판단 근거: 근무지 / 기관 소재지 / 제목 기준 / 기관명 기준
    matched_keywords: list[str] = field(default_factory=list)
    filter_status: Optional[str] = None
    filter_reason: Optional[str] = None

    # 2차 판정 (2단계)
    job_class: str = JOB_CLASS_PENDING

    def to_dict(self) -> dict:
        return asdict(self)

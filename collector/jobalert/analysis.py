"""2단계용 분석 인터페이스 (1단계에서는 아무 판정도 하지 않는다).

2단계에서 할 일
- 첨부파일(HWP·HWPX·PDF) 본문 추출 → AttachmentExtractor 구현
- Claude API 로 실제 전기 기술직 여부 판정(적합/확인 필요/제외) → JobClassifier 구현
- 내 정보와 비교해 0~100점과 근거 → Scorer 구현
원칙: 필수 자격요건을 못 갖춰도 실제 전기 기술직이면 제외하지 않는다.
      통합공채는 제목만으로 판단하지 않고 첨부(모집표)를 확인한다.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from .models import Posting, JOB_CLASS_PENDING


@dataclass
class Classification:
    job_class: str          # suitable / needs_review / excluded / pending
    reason: str
    evidence: str | None = None


class AttachmentExtractor(Protocol):
    def extract(self, posting: Posting) -> str | None: ...


class JobClassifier(Protocol):
    def classify(self, posting: Posting, attachment_text: str | None) -> Classification: ...


class PendingClassifier:
    """1단계 기본값: 판정하지 않고 '미판정'으로 둔다. (성공한 것처럼 꾸미지 않음)"""

    def classify(self, posting, attachment_text=None):
        return Classification(JOB_CLASS_PENDING, "2차 판정 미구현(2단계 예정)")

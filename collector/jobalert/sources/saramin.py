"""사람인 — 승인 대기 중. 키(SARAMIN_ACCESS_KEY)가 생기면 3단계에서 구현한다.

지금은 '비활성'으로만 보고하고 아무 요청도 보내지 않는다.
"""
from __future__ import annotations

from .. import config
from .base import Source


class SaraminSource(Source):
    name = "saramin"
    label = "사람인(승인 대기)"

    def is_enabled(self):
        if not config.env("SARAMIN_ACCESS_KEY"):
            return False, "사람인 API 승인 대기 — 키 미설정"
        return False, "사람인 수집 모듈은 3단계에서 구현 예정"

    def fetch_raw(self):
        return []

    def normalize(self, item):
        return None

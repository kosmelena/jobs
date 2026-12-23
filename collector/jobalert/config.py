"""설정값. 인증키는 코드에 넣지 않고 환경변수(GitHub Secrets)에서만 읽는다."""
from __future__ import annotations

import os

# 1차 거르기 기본값 (기획서 v2 2-2). 나중에 '내 정보' 화면에서 바꿀 수 있게 할 예정.
CORE_REGIONS = ["진주", "사천"]
# 2026-12-23 사용자 요청: 처음부터 진주·사천 공고만. 인접 지역(함안 등)은 수집 단계에서 제외한다.
# 다시 넣고 싶으면 Variables EXTRA_REGIONS 에 쉼표로 적으면 '인접 지역'으로 들어온다(예: 함안,하동).
ADJACENT_REGIONS: list[str] = []
OPTIONAL_REGIONS = ["산청", "의령", "함안", "고성", "하동", "창원", "남해", "통영", "합천"]  # 기본 비활성

CORE_KEYWORDS = ["전기설계", "전기감리", "전기공무", "전기견적", "전기적산", "전기CAD"]
RELATED_KEYWORDS = [
    "전기안전관리", "전기시설관리", "전기설비", "전기공사", "전기보전", "공장공무",
    "전력기술", "수배전설비", "송배전", "소방전기", "전기직", "전기기사",
    "전기산업기사", "PLC", "계장제어",
]
# 넓은 검색어: 후보 발견용. 2차(AI)에서 실제 직무를 판정한다.
BROAD_KEYWORDS = ["전기", "전력", "배전", "변전", "발전설비"]

# 잡알리오 NCS 직무코드 중 '전기.전자' (공개 참고자료 기준, 실제 응답으로 확인 필요)
ALIO_ELECTRIC_NCS = {"R600019"}

# 클린아이 시도 코드: 경상남도 (공개 참고자료 기준, 실제 응답으로 확인 필요)
CLEANEYE_GYEONGNAM_SIDO = "007015"


def env(name: str, default: str | None = None) -> str | None:
    value = os.environ.get(name, default)
    if value is not None:
        value = value.strip()
    return value or default


def data_go_kr_key() -> str | None:
    """공공데이터포털 인증키 (4개 API 공통). 없으면 None → 해당 모듈은 '비활성'."""
    return env("DATA_GO_KR_SERVICE_KEY")


def enabled_optional_regions() -> list[str]:
    raw = env("EXTRA_REGIONS", "") or ""
    return [r.strip() for r in raw.split(",") if r.strip()]

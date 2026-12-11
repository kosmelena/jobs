"""저장소 선택: FIRESTORE_ENABLED=1 이면 Firestore, 아니면 로컬 JSON 파일(개발·테스트용)."""
from __future__ import annotations

from .. import config
from .base import Store
from .json_store import JsonStore


def get_store() -> Store:
    if config.env("FIRESTORE_ENABLED") == "1":
        from .firestore_store import FirestoreStore
        return FirestoreStore()
    return JsonStore(config.env("LOCAL_DATA_DIR", "data") or "data")

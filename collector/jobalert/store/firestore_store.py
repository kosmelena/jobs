"""Firestore 저장소 (운영용).

필요한 환경변수: FIREBASE_SERVICE_ACCOUNT_JSON (서비스 계정 키 JSON 전체 문자열, GitHub Secrets 에 저장)
컬렉션 구조
- postings/{대표공고ID}        공고(여러 출처는 sources 배열로 묶음)
- source_index/{출처}          원본ID → [대표공고ID, 내용지문]  (읽기 횟수 절약용)
- source_state/{출처}          마지막 시도·성공 시각, 실패 이유
- run_logs/{자동ID}            실행별 건수·실패 기록
- devices/{사용자UID}          푸시 토큰 (PWA 가 저장)
- system/lock                  동시 실행 방지
- system/score                 적합도 계산에 쓴 내 정보 버전
- profile/main                 내 정보(앱에서 입력)
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

from .. import config


class FirestoreStore:
    def __init__(self):
        import firebase_admin
        from firebase_admin import credentials, firestore

        raw = config.env("FIREBASE_SERVICE_ACCOUNT_JSON")
        if not raw:
            raise RuntimeError("FIREBASE_SERVICE_ACCOUNT_JSON 미설정 — Firestore 를 쓸 수 없습니다")
        if not firebase_admin._apps:
            firebase_admin.initialize_app(credentials.Certificate(json.loads(raw)))
        self.db = firestore.client()
        self._fs = firestore

    def load_index(self, source):
        snap = self.db.collection("source_index").document(source).get()
        return (snap.to_dict() or {}).get("items", {}) if snap.exists else {}

    def save_index(self, source, index):
        self.db.collection("source_index").document(source).set({"items": index})

    def get_posting(self, doc_id):
        snap = self.db.collection("postings").document(doc_id).get()
        return snap.to_dict() if snap.exists else None

    def put_posting(self, doc_id, data):
        self.db.collection("postings").document(doc_id).set(data)

    def get_postings(self, doc_ids):
        """여러 문서를 300개씩 묶어 한 번에 읽는다."""
        col = self.db.collection("postings")
        out = {}
        for i in range(0, len(doc_ids), 300):
            refs = [col.document(d) for d in doc_ids[i:i + 300]]
            for snap in self.db.get_all(refs):
                if snap.exists:
                    out[snap.id] = snap.to_dict()
        return out

    def put_postings(self, docs):
        """400개씩 묶어 한 번에 쓴다(Firestore 묶음 쓰기 한도 500)."""
        col = self.db.collection("postings")
        items = list(docs.items())
        for i in range(0, len(items), 400):
            batch = self.db.batch()
            for doc_id, data in items[i:i + 400]:
                batch.set(col.document(doc_id), data)
            batch.commit()

    def get_state(self, source):
        snap = self.db.collection("source_state").document(source).get()
        return (snap.to_dict() or {}) if snap.exists else {}

    def put_state(self, source, data):
        self.db.collection("source_state").document(source).set(data)

    def add_run_log(self, data):
        self.db.collection("run_logs").add(data)

    def list_device_tokens(self):
        return [d.get("token") for d in (s.to_dict() for s in self.db.collection("devices").stream()) if d.get("token")]

    def get_profile(self):
        snap = self.db.collection("profile").document("main").get()
        return snap.to_dict() if snap.exists else None

    def get_meta(self, name):
        snap = self.db.collection("system").document(name).get()
        return (snap.to_dict() or {}) if snap.exists else {}

    def put_meta(self, name, data):
        self.db.collection("system").document(name).set(data)

    def scorable_postings(self):
        """1차에서 제외되지 않은 공고 전부(내 정보가 바뀌었을 때만 한 번 읽는다)."""
        from google.cloud.firestore_v1.base_query import FieldFilter
        q = self.db.collection("postings").where(filter=FieldFilter("filter_status", "in", ["candidate", "needs_review"]))
        return {s.id: s.to_dict() for s in q.stream()}

    def find_by_company(self, company_norm):
        """같은 회사(정규화한 이름) 공고만 읽는다 — 다른 사이트의 같은 공고 찾기용."""
        from google.cloud.firestore_v1.base_query import FieldFilter
        q = self.db.collection("postings").where(filter=FieldFilter("company_norm", "==", company_norm))
        return {s.id: s.to_dict() for s in q.stream()}

    def all_postings(self):
        """전체 공고(한 번 정리할 때만 씀)."""
        return {s.id: s.to_dict() for s in self.db.collection("postings").stream()}

    def get_marks(self):
        return {s.id: (s.to_dict() or {}).get("items", {}) for s in self.db.collection("marks").stream()}

    def put_marks(self, uid, items):
        self.db.collection("marks").document(uid).set({"items": items}, merge=True)

    def acquire_lock(self, owner, ttl_minutes=15):
        ref = self.db.collection("system").document("lock")
        now = datetime.now(timezone.utc)

        @self._fs.transactional
        def txn(transaction):
            snap = ref.get(transaction=transaction)
            cur = snap.to_dict() if snap.exists else None
            if cur and cur.get("until") and datetime.fromisoformat(cur["until"]) > now and cur.get("owner") != owner:
                return False
            transaction.set(ref, {"owner": owner, "until": (now + timedelta(minutes=ttl_minutes)).isoformat()})
            return True

        return txn(self.db.transaction())

    def release_lock(self, owner):
        ref = self.db.collection("system").document("lock")
        snap = ref.get()
        if snap.exists and (snap.to_dict() or {}).get("owner") == owner:
            ref.set({})

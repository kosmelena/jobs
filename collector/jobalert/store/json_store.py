"""로컬 JSON 파일 저장소 — 내 컴퓨터에서 시험할 때나 자동 테스트에서 쓴다.

GitHub Actions 실행기의 파일은 실행이 끝나면 사라지므로 운영에서는 Firestore 를 쓴다.
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timedelta, timezone


class JsonStore:
    def __init__(self, directory: str):
        self.dir = directory
        os.makedirs(directory, exist_ok=True)

    def _path(self, name: str) -> str:
        return os.path.join(self.dir, name + ".json")

    def _read(self, name: str, default):
        try:
            with open(self._path(name), encoding="utf-8") as f:
                return json.load(f)
        except FileNotFoundError:
            return default

    def _write(self, name: str, data) -> None:
        tmp = self._path(name) + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
        os.replace(tmp, self._path(name))

    def load_index(self, source):
        return self._read(f"index_{source}", {})

    def save_index(self, source, index):
        self._write(f"index_{source}", index)

    def get_posting(self, doc_id):
        return self._read("postings", {}).get(doc_id)

    def put_posting(self, doc_id, data):
        all_ = self._read("postings", {})
        all_[doc_id] = data
        self._write("postings", all_)

    def get_postings(self, doc_ids):
        all_ = self._read("postings", {})
        return {i: all_[i] for i in doc_ids if i in all_}

    def put_postings(self, docs):
        all_ = self._read("postings", {})
        all_.update(docs)
        self._write("postings", all_)

    def all_postings(self) -> dict:
        return self._read("postings", {})

    def get_state(self, source):
        return self._read("source_state", {}).get(source, {})

    def put_state(self, source, data):
        all_ = self._read("source_state", {})
        all_[source] = data
        self._write("source_state", all_)

    def add_run_log(self, data):
        logs = self._read("run_logs", [])
        logs.append(data)
        self._write("run_logs", logs[-200:])

    def list_device_tokens(self):
        return [d["token"] for d in self._read("devices", []) if d.get("token")]

    def get_profile(self):
        return self._read("profile", None)

    def get_meta(self, name):
        return self._read("meta", {}).get(name, {})

    def put_meta(self, name, data):
        all_ = self._read("meta", {})
        all_[name] = data
        self._write("meta", all_)

    def scorable_postings(self):
        return {k: v for k, v in self._read("postings", {}).items()
                if v.get("filter_status") in ("candidate", "needs_review")}

    def find_by_company(self, company_norm):
        return {k: v for k, v in self._read("postings", {}).items() if v.get("company_norm") == company_norm}

    def get_marks(self):
        return self._read("marks", {})

    def put_marks(self, uid, items):
        all_ = self._read("marks", {})
        all_.setdefault(uid, {}).update(items)
        self._write("marks", all_)

    def acquire_lock(self, owner, ttl_minutes=15):
        lock = self._read("lock", {})
        now = datetime.now(timezone.utc)
        if lock and datetime.fromisoformat(lock["until"]) > now and lock["owner"] != owner:
            return False
        self._write("lock", {"owner": owner, "until": (now + timedelta(minutes=ttl_minutes)).isoformat()})
        return True

    def release_lock(self, owner):
        if self._read("lock", {}).get("owner") == owner:
            self._write("lock", {})

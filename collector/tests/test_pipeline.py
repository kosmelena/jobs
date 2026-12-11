"""중복 제거·출처 독립 실행 테스트 (가짜 출처 사용, 실제 API 호출 없음)."""
from jobalert.models import Posting
from jobalert.pipeline import run_all
from jobalert.sources.base import Source, SourceError
from jobalert.store.json_store import JsonStore


class Fake(Source):
    def __init__(self, name, rows, fail=False):
        self.name, self.label, self.rows, self.fail = name, name, rows, fail

    def fetch_raw(self):
        if self.fail:
            raise SourceError("HTTP 500 serviceKey=SECRET123")
        return self.rows

    def normalize(self, r):
        return Posting(source=self.name, source_id=r["id"], title=r["title"], company=r["company"],
                       work_region=r.get("region"), deadline=r.get("deadline"), url=r.get("url"))


ROW = {"id": "a1", "title": "전기감리원 모집", "company": "(주)한빛전기", "region": "경남 진주시", "deadline": "2026-12-20"}


def test_rerun_no_duplicate(tmp_path):
    store = JsonStore(str(tmp_path))
    run_all(store, [Fake("s1", [ROW])], force=True)
    log = run_all(store, [Fake("s1", [ROW])], force=True)
    assert len(store.all_postings()) == 1
    assert log["sources"][0]["unchanged"] == 1 and log["sources"][0]["new"] == 0


def test_cross_source_merged_once(tmp_path):
    store = JsonStore(str(tmp_path))
    other = dict(ROW, id="zz9", company="한빛전기 주식회사", title="전기감리원  모집")
    log = run_all(store, [Fake("s1", [ROW]), Fake("s2", [other])], force=True)
    docs = store.all_postings()
    assert len(docs) == 1
    assert {s["source"] for s in next(iter(docs.values()))["sources"]} == {"s1", "s2"}
    assert log["sources"][1]["merged"] == 1


def test_same_company_different_jobs_kept(tmp_path):
    store = JsonStore(str(tmp_path))
    rows = [ROW, dict(ROW, id="a2", title="전기공무 사원 모집")]
    run_all(store, [Fake("s1", rows)], force=True)
    assert len(store.all_postings()) == 2


def test_change_tracked(tmp_path):
    store = JsonStore(str(tmp_path))
    run_all(store, [Fake("s1", [ROW])], force=True)
    log = run_all(store, [Fake("s1", [dict(ROW, deadline="2026-12-27")])], force=True)
    doc = next(iter(store.all_postings().values()))
    assert log["sources"][0]["updated"] == 1
    assert doc["deadline"] == "2026-12-27"
    assert doc["changes"][0]["fields"]["deadline"] == ["2026-12-20", "2026-12-27"]


def test_failing_source_does_not_stop_others_and_key_masked(tmp_path):
    store = JsonStore(str(tmp_path))
    log = run_all(store, [Fake("bad", [], fail=True), Fake("s1", [ROW])], force=True)
    assert log["sources"][0]["status"] == "error"
    assert "SECRET123" not in log["sources"][0]["message"]
    assert "SECRET123" not in str(store.get_state("bad"))
    assert log["sources"][1]["status"] == "ok"
    assert len(store.all_postings()) == 1


def test_new_postings_not_notified_in_stage1(tmp_path):
    store = JsonStore(str(tmp_path))
    run_all(store, [Fake("s1", [ROW])], force=True)
    doc = next(iter(store.all_postings().values()))
    assert doc["notify_state"] == "not_sent"
    assert doc["job_class"] == "pending"


def test_posting_summary_for_notification():
    from jobalert.notify import posting_summary
    b = posting_summary({"title": "전기 반장 채용", "company": "(주)한화", "matched_region": "진주", "deadline": "2026-12-13"})
    assert b == "전기 반장 채용\n(주)한화 · 📍진주 · 적합도 준비 중"
    assert "마감" not in b
    assert posting_summary({"title": "x", "fit_score": 87}).endswith("적합도 87점")


def test_notification_title_short():
    from jobalert.notify import notification_title
    assert notification_title({"matched_region": "진주"}) == "⚡ 진주 새 공고"
    assert notification_title({}) == "⚡ 새 공고"

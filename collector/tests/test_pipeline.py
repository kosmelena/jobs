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


def test_new_posting_without_device_is_not_sent(tmp_path):
    store = JsonStore(str(tmp_path))
    run_all(store, [Fake("s1", [ROW])], force=True)
    doc = next(iter(store.all_postings().values()))
    assert doc["notify_state"] == "no_device"      # 등록된 기기가 없으면 보내지 않음
    assert doc["job_class"] == "pending"            # 제미나이 키가 없으면 AI 판정 없음


def test_posting_summary_for_notification():
    from jobalert.notify import posting_summary
    b = posting_summary({"title": "전기 반장 채용", "company": "(주)한화", "matched_region": "진주", "deadline": "2026-12-13"})
    assert b == "전기 반장 채용\n(주)한화 · 📍진주 · 적합도 준비 중"
    assert "마감" not in b
    assert posting_summary({"title": "x", "fit_score": 87}).endswith("적합도 87점")


def test_notification_title_short():
    from jobalert.notify import notification_title
    assert notification_title({"matched_region": "진주"}) == "⚡ New"


# ── 적합도(무료 규칙 방식) ──
from jobalert.analysis import rule_score, _salary_max_manwon

PROFILE = {"jobs": ["전기안전관리"], "certs": ["전기산업기사"], "career_years": 2, "education": "전문대졸",
           "employment": ["정규직"], "salary_min": 3000, "commute": "adjacent"}


def _doc(**kw):
    base = {"title": "전기안전관리자 모집", "company": "한빛", "region_status": "core", "matched_region": "진주",
            "matched_keywords": ["전기안전관리"], "career": "경력무관", "employment_type": "정규직",
            "salary": "연봉 3,200만원", "summary": "자격: 전기산업기사 이상", "filter_status": "candidate"}
    base.update(kw)
    return base


def test_score_no_profile_has_no_number():
    assert rule_score(_doc(), None)["score"] is None


def test_score_good_match_is_high():
    f = rule_score(_doc(), PROFILE)
    assert f["score"] >= 90 and f["qual_status"] == "충족"
    assert 1 <= len(f["reasons"]) <= 3


def test_higher_cert_required_is_unmet_but_still_scored():
    f = rule_score(_doc(summary="자격: 전기기사 필수"), PROFILE)
    assert f["qual_status"] == "미충족" and f["score"] is not None
    assert any("전기기사" in r for r in f["reasons"])


def test_career_shortfall_lowers_score():
    hi = rule_score(_doc(), PROFILE)["score"]
    lo = rule_score(_doc(career="경력 5년 이상"), PROFILE)
    assert lo["score"] < hi and lo["qual_status"] == "미충족"


def test_adjacent_region_respects_commute():
    near = rule_score(_doc(region_status="adjacent", matched_region="함안"), PROFILE)["parts"]["region"]
    far = rule_score(_doc(region_status="adjacent", matched_region="함안"), dict(PROFILE, commute="core"))["parts"]["region"]
    assert near > far


def test_salary_parse():
    assert _salary_max_manwon("연봉 3,000~3,500만원") == 3500
    assert _salary_max_manwon("월급 250만원") == 3000
    assert _salary_max_manwon("회사내규에 따름") is None


def test_pipeline_scores_and_rescores_on_profile_change(tmp_path):
    import json, os
    store = JsonStore(str(tmp_path))
    run_all(store, [Fake("s1", [ROW])], force=True)
    doc = next(iter(store.all_postings().values()))
    assert doc["fit"]["score"] is None              # 내 정보 없음
    with open(os.path.join(tmp_path, "profile.json"), "w", encoding="utf-8") as f:
        json.dump(PROFILE, f, ensure_ascii=False)
    log = run_all(store, [Fake("s1", [ROW])], force=True)
    assert log["rescored"] == 1
    assert isinstance(next(iter(store.all_postings().values()))["fit_score"], int)
    assert run_all(store, [Fake("s1", [ROW])], force=True)["rescored"] == 0


# ── 제미나이 판단 (가짜 클라이언트, 실제 호출 없음) ──
from jobalert.analysis import GeminiReviewer, QuotaExceeded
from jobalert.pipeline import ai_pass


class _Err(Exception):
    def __init__(self, code):
        super().__init__(f"HTTP {code}")
        self.code = code


class _FakeModels:
    def __init__(self, answers):
        self.answers, self.calls = list(answers), []

    def generate_content(self, model, contents, config):
        self.calls.append(model)
        a = self.answers.pop(0)
        if isinstance(a, Exception):
            raise a
        return type("R", (), {"text": a})()


def _reviewer(answers):
    client = type("C", (), {})()
    client.models = _FakeModels(answers)
    r = GeminiReviewer("x", ["m1", "m2"], client=client)
    r.pace = False
    return r, client.models


GOOD = '{"job_class":"적합","job_score":30,"qual_score":20,"qual_status":"충족","reasons":["전기안전관리 직무예요","전기산업기사 요건을 갖췄어요"]}'


def test_reviewer_falls_back_to_next_model_on_404():
    r, m = _reviewer([_Err(404), GOOD])
    out = r.review(_doc(), PROFILE)
    assert m.calls == ["m1", "m2"] and out["model"] == "m2" and out["job"] == 30


def test_reviewer_quota_raises():
    r, _ = _reviewer([_Err(429), _Err(429)])
    import pytest
    with pytest.raises(QuotaExceeded):
        r.review(_doc(), PROFILE)


def _seed(tmp_path):
    import json, os
    store = JsonStore(str(tmp_path))
    with open(os.path.join(tmp_path, "profile.json"), "w", encoding="utf-8") as f:
        json.dump(PROFILE, f, ensure_ascii=False)
    run_all(store, [Fake("s1", [ROW, dict(ROW, id="b2", title="전기공사 기사 모집", company="다른회사")])], force=True)
    return store


def test_ai_pass_merges_and_keeps_rule_region(tmp_path):
    store = _seed(tmp_path)
    r, _ = _reviewer([GOOD, GOOD])
    st = ai_pass(store, store.get_profile(), [], reviewer=r)
    assert st["reviewed"] == 2 and st["queued"] == 0
    d = next(iter(store.all_postings().values()))
    assert d["fit"]["method"] == "ai" and d["job_class"] == "suitable"
    assert d["fit_score"] == 30 + 20 + d["fit"]["parts"]["region"] + d["fit"]["parts"]["pay"]


def test_ai_pass_quota_keeps_queue(tmp_path):
    store = _seed(tmp_path)
    r, _ = _reviewer([_Err(429), _Err(429)])
    st = ai_pass(store, store.get_profile(), [], reviewer=r)
    assert st["status"] == "quota" and st["queued"] == 2
    assert all(d["fit"]["method"] == "rule" for d in store.all_postings().values())


def test_ai_bad_answer_is_skipped(tmp_path):
    store = _seed(tmp_path)
    r, _ = _reviewer(['{"job_class":"좋음"}', GOOD])
    st = ai_pass(store, store.get_profile(), [], reviewer=r)
    assert st["reviewed"] == 1 and st["status"] == "partial"


# ── 새 공고 알림 ──
from jobalert.notify import send_live


def _store_with_device(tmp_path):
    import json, os
    store = JsonStore(str(tmp_path))
    with open(os.path.join(tmp_path, "devices.json"), "w") as f:
        json.dump([{"token": "T1"}], f)
    return store


def test_new_candidate_gets_pending_then_sent(tmp_path, monkeypatch):
    store = _store_with_device(tmp_path)
    sent = []
    monkeypatch.setattr("jobalert.notify._fcm_sender", lambda: (lambda t, d: sent.append((t, d))))
    log = run_all(store, [Fake("s1", [ROW])], force=True)
    assert log["notify"]["sent"] == 1 and sent[0][1]["title"] == "⚡ New"
    assert next(iter(store.all_postings().values()))["notify_state"] == "sent"
    # 같은 공고를 다시 수집해도 또 보내지 않음
    assert run_all(store, [Fake("s1", [ROW])], force=True)["notify"]["status"] == "nothing" and len(sent) == 1


def test_notify_caps_and_skips_ai_excluded(tmp_path):
    store = _store_with_device(tmp_path)
    docs = {f"d{i}": {"title": f"전기 {i}", "notify_state": "pending", "fit_score": i} for i in range(8)}
    docs["x"] = {"title": "영업", "notify_state": "pending", "job_class": "excluded", "fit_score": 99}
    sent = []
    st = send_live(store, docs, sender=lambda t, d: sent.append(d["posting_id"]))
    assert st["sent"] == 5 and st["held"] == 3 and sent == ["d7", "d6", "d5", "d4", "d3"]
    assert docs["x"]["notify_state"] == "skipped_ai_excluded"


def test_notify_off(tmp_path, monkeypatch):
    monkeypatch.setenv("NOTIFY_MODE", "off")
    st = send_live(_store_with_device(tmp_path), {"a": {"notify_state": "pending"}}, sender=lambda t, d: None)
    assert st["status"] == "off"


def test_reviewer_quota_then_missing_model_is_quota():
    r, _ = _reviewer([_Err(429), _Err(404)])
    import pytest
    with pytest.raises(QuotaExceeded):
        r.review(_doc(), PROFILE)


def test_commute_jinju_only():
    p = dict(PROFILE, commute="jinju")
    assert rule_score(_doc(), p)["parts"]["region"] == 20
    sa = rule_score(_doc(matched_region="사천"), p)
    assert sa["parts"]["region"] < 20 and any("통근" in r for r in sa["reasons"])
    assert rule_score(_doc(matched_region="사천"), dict(PROFILE, commute="core"))["parts"]["region"] == 20

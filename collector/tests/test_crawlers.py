"""크롤러 파싱 테스트. 아래 HTML 은 2026-12-11 check-sites 로 본 실제 구조를 줄여 만든 예시다."""
import json

from jobalert.filters import apply_first_filter
from jobalert.sources import base as base_mod
from jobalert.sources.giba import GibaSource, extract_initial_data
from jobalert.sources.work24 import Work24Source, parse_list

WORK24_HTML = """
<table><tr id="list1"><td>
 <a href="#none" class="cp_name underline_hover" onclick="fnOpenPopup('1');">(주)한빛전기</a>
 <a href="/wk/a/b/1500/empDetailAuthView.do?wantedAuthNo=K1&infoTypeCd=VALIDATION&infoTypeGroup=tb_workinfoworknet"
    class="t3_sb underline_hover" data-emp-detail>전기설계 경력직 채용</a>
 <span class="item sm logo_wrap"><img src="/x.png" alt="정보제공처 사람인"></span>
 <ul><li class="member"><span>경력 3년</span><span>대졸</span></li><li class="site">경남 진주시</li></ul>
 <script>var date = '2026-12-24';</script>
</td></tr>
<tr id="list2"><td>
 <a class="cp_name">OO산업</a>
 <a href="/wk/a/b/1500/empDetailAuthView.do?wantedAuthNo=K2&infoTypeCd=VALIDATION">전기기사 채용</a>
 <ul><li class="site">강원 고성군</li></ul><script>var date = '2099-12-31';</script>
</td></tr></table>
"""


def test_work24_parse():
    rows = parse_list(WORK24_HTML)
    assert [r["id"] for r in rows] == ["K1", "K2"]
    assert rows[0]["provider"] == "사람인" and rows[0]["deadline"] == "2026-12-24"
    assert rows[1]["always"]
    s = Work24Source()
    a, b = [apply_first_filter(s.normalize(r)) for r in rows]
    assert a.filter_status == "candidate" and a.deadline == "2026-12-24"
    assert b.deadline is None and b.filter_status == "excluded"  # 강원 고성


def test_work24_dedupes_across_keywords(monkeypatch):
    from jobalert.sources import work24

    class R:
        status_code, text = 200, WORK24_HTML

    monkeypatch.setattr(work24, "http_get", lambda url, params, retries=2: R())
    r = Work24Source(keywords=["a", "b"], pause=0).run()
    assert r.status == "ok" and r.raw_count == 2


def _giba_page(rows):
    payload = '2c:["$","$L37",null,{"initialData":{"content":' + json.dumps(rows, ensure_ascii=False) + ',"totalElements":2}}]\n'
    lit = json.dumps(payload, ensure_ascii=False)[1:-1]
    half = len(lit) // 2
    while lit[half - 1] == "\\":
        half += 1
    return f'<script>self.__next_f.push([1,"{lit[:half]}"])</script><script>self.__next_f.push([1,"{lit[half:]}"])</script>'


GIBA_ROWS = [
    {"rowId": 1, "source": "SARAMIN", "data": {"jobSeq": 111, "companyName": "진주전력(주)", "title": "전기공무 담당자 채용",
     "locationName": "경남 &gt; 진주시", "jobTypeName": "정규직", "jobMidName": "건설", "jobName": "전기,공무",
     "experienceName": "경력 3년↑", "salaryName": "회사내규", "postingDate": "2026-12-10", "expirationDate": "2026-12-31",
     "closeType": "접수마감일", "jobUrl": "http://www.saramin.co.kr/zf_user/jobs/relay/view?rec_idx=111&amp;utm_source=job-search-api"}},
    {"rowId": 2, "source": "SARAMIN", "data": {"jobSeq": 222, "companyName": "학원", "title": "영어강사",
     "locationName": "경남 &gt; 거제시", "expirationDate": "2027-01-09", "closeType": "상시채용"}},
]


def test_giba_extract_and_normalize():
    data = extract_initial_data(_giba_page(GIBA_ROWS))
    assert len(data["content"]) == 2
    s = GibaSource()
    a = apply_first_filter(s.normalize(dict(GIBA_ROWS[0]["data"], _source="SARAMIN")))
    b = apply_first_filter(s.normalize(dict(GIBA_ROWS[1]["data"], _source="SARAMIN")))
    assert a.work_region == "경남 진주시" and a.filter_status == "candidate"
    assert "utm_source" not in a.url and "rec_idx=111" in a.url
    assert b.deadline is None and b.filter_status == "excluded"


def test_giba_stops_when_page_ignored(monkeypatch):
    from jobalert.sources import giba
    page = _giba_page(GIBA_ROWS)

    class R:
        status_code, text = 200, page

    monkeypatch.setattr(giba, "http_get", lambda url, params, retries=2: R())
    s = GibaSource(max_pages=3, pause=0)
    r = s.run()
    assert r.raw_count == 2 and "page" in s.note


# ── 인크루트 경남 목록 ──
from datetime import date as _date
from jobalert.sources.incruit import parse_list as incruit_parse, IncruitSource

INCRUIT_HTML = """
<div class="cPrdlists_cols"><div class="cPrdlists_box"><div class="cPrdlists_box_pos">
<a href='https://job.incruit.com/jobdb_info/jobpost.asp?job=2611200001648' title="중소기업 컨설팅 전문가 모집"></a>
<div class="cPrdlists_box_text"><div class="cCpName">삼성생명</div><div class="cTitle"><strong>중소기업 컨설팅...</strong></div></div></div>
<div class="cUtil"><div class="cDate">채용시</div></div></div></div>
<ul><li class="c_col">
  <div class="cell_first"><div class="cl_top"><a href="https://job.incruit.com/company/1/">무림페이퍼(주)</a></div></div>
  <div class="cell_mid"><div class="cl_top"><a href="https://job.incruit.com/jobdb_info/jobpost.asp?job=2611170003747">공무(전기) 신입 채용</a></div>
  <div class="cl_md"><span>신입</span><span>초대졸↑</span><span>경남 진주시</span><span>정규직</span></div></div>
  <div class="cell_last"><div class="cl_btm"><span>~01.05 (화)</span></div></div>
</li></ul>
<a href='https://job.incruit.com/jobdb_info/jobpost.asp?job=2611200001648' title="중소기업 컨설팅 전문가 모집"></a>
"""


def test_incruit_parse_rows():
    rows = {r["id"]: r for r in incruit_parse(INCRUIT_HTML, today=_date(2026, 12, 12))}
    assert set(rows) == {"2611200001648", "2611170003747"}
    a = rows["2611200001648"]
    assert a["company"] == "삼성생명" and a["always"] and a["deadline"] is None
    b = rows["2611170003747"]
    assert b["title"] == "공무(전기) 신입 채용" and b["location"] == "경남 진주시"
    assert b["deadline"] == "2027-01-05"


def test_incruit_normalize_passes_filter():
    from jobalert.filters import apply_first_filter
    r = {x["id"]: x for x in incruit_parse(INCRUIT_HTML, today=_date(2026, 12, 12))}["2611170003747"]
    p = apply_first_filter(IncruitSource().normalize(r))
    assert p.filter_status == "candidate" and p.url.endswith("job=2611170003747")


def test_work24_keeps_partial_results_when_some_keywords_time_out(monkeypatch):
    import requests
    from jobalert.sources import work24 as w

    calls = {"n": 0}

    class R:
        status_code = 200
        text = ""

    def fake_get(url, params=None, **kw):
        calls["n"] += 1
        if calls["n"] == 2:
            raise requests.ConnectTimeout("timeout")
        return R()

    monkeypatch.setattr(w, "http_get", fake_get)
    monkeypatch.setattr(w, "parse_list", lambda html: [{"id": f"k{calls['n']}", "title": "전기"}])
    src = w.Work24Source(keywords=["a", "b", "c"], pause=0)
    assert len(src.fetch_raw()) == 2


def test_work24_stops_early_when_site_down(monkeypatch):
    import pytest
    import requests
    from jobalert.sources import work24 as w
    from jobalert.sources.base import SourceError

    calls = {"n": 0}

    def down(url, params=None, **kw):
        calls["n"] += 1
        raise requests.ConnectTimeout("timeout")

    monkeypatch.setattr(w, "http_get", down)
    with pytest.raises(SourceError):
        w.Work24Source(keywords=["a", "b", "c", "d"], pause=0).fetch_raw()
    assert calls["n"] == 2

"""기획서 v2 4-1 테스트 시나리오 중 1차 거르기에 해당하는 것."""
from jobalert.filters import apply_first_filter, match_keywords, classify_region
from jobalert.models import Posting


def P(title, region=None, source="saramin", job_field=None):
    return apply_first_filter(Posting(source=source, source_id="1", title=title, work_region=region, job_field=job_field))


def test_spacing_and_brackets_detected():
    # 사천시 공무(전기)·전기보전 공고 → 띄어쓰기·괄호와 관계없이 후보
    assert "전기공무" in match_keywords("공무(전기) 담당자 모집")[0]
    assert "전기감리" in match_keywords("전기(배전)감리원 채용")[0]
    assert "전기설계" in match_keywords("전기 설계 경력직")[0]
    p = P("공무(전기)·전기 보전 사원 모집", "경남 사천시")
    assert p.filter_status == "candidate"
    assert p.matched_region == "사천"


def test_jinju_design_candidate():
    p = P("전기설계 경력직 채용", "경상남도 진주시")
    assert p.filter_status == "candidate" and p.region_status == "core"


def test_gangwon_goseong_excluded():
    p = P("전기직 채용", "강원특별자치도 고성군")
    assert p.filter_status == "excluded"


def test_adjacent_regions_now_excluded():
    # 2026-12-23: 진주·사천만 수집. 함안·고성 등 인접 지역도 제외
    for place in ("경남 고성군", "경상남도 함안군", "하동군"):
        p = P("전기직 채용", place)
        assert p.filter_status == "excluded" and p.region_status == "out", place


def test_extra_regions_env_brings_adjacent_back(monkeypatch):
    monkeypatch.setenv("EXTRA_REGIONS", "함안")
    p = P("전기직 채용", "경상남도 함안군")
    assert p.filter_status == "candidate" and p.region_status == "adjacent"


def test_seoul_hq_jinju_site_uses_work_region():
    # 서울 본사 기업의 진주 현장 전기감리 → 근무지 기준 포함
    p = P("(주)서울엔지니어링 전기감리원 모집", "경남 진주시 현장")
    assert p.filter_status == "candidate"


def test_jinju_company_seoul_work_excluded():
    # 진주 본사 기업의 수도권 근무 → 근무지 기준 제외 (회사 이름에 진주가 있어도)
    p = P("진주전력 전기설계 채용", "서울 강남구")
    assert p.filter_status == "excluded"


def test_unknown_region_needs_review_not_invented():
    p = P("전기기사 채용")
    assert p.filter_status == "needs_review"
    assert p.matched_region is None


def test_unified_public_recruit_needs_review():
    # 통합공채: 제목에 전기·진주가 없어도 버리지 않음
    p = P("2026년 하반기 신규직원 공개채용", "전국", source="alio")
    assert p.filter_status == "needs_review"
    assert p.is_unified_recruit


def test_assembly_job_excluded():
    p = P("생산직 단순 조립 사원", "경남 진주시")
    assert p.filter_status == "excluded"


def test_broad_keyword_kept_for_second_stage():
    # '전자제품 조립'은 1차에서 넓은 검색어 '전기'에 안 걸림, '전기제품 조립'은 걸려서 2차로 넘김
    p = P("전기제품 조립 사원", "경남 진주시")
    assert p.filter_status == "candidate"  # 2차(AI)에서 제외 판정 예정


def test_gyeongnam_without_city_needs_review():
    p = P("전기직 6급 채용", "경남", source="alio")
    assert p.filter_status == "needs_review"


def test_classify_region_other_province():
    assert classify_region("부산광역시")[0] == "out"


def test_other_gyeongnam_city_excluded():
    # 경남이어도 대상 시·군이 아니면 제외 (통영은 선택 확장지역, 기본 비활성)
    p = P("전기 설비 보조 모집", "경남 통영시")
    assert p.filter_status == "excluded"


def test_region_from_company_name():
    # 나라일터: 근무지 칸이 없어 기관명으로 판단
    p = apply_first_filter(Posting(source="gojobs", source_id="1", title="시설관리(전기) 기간제 채용",
                                   company="경상남도 진주시"))
    assert p.filter_status == "candidate" and p.region_basis == "기관명 기준"


def test_region_out_from_title():
    p = apply_first_filter(Posting(source="gojobs", source_id="2", title="서울구일초 전기 안전 강사 채용"))
    assert p.filter_status == "excluded"


def test_plain_job_notice_title_not_unified():
    # '채용 공고'라는 말만으로 통합공채로 보지 않음
    p = P("빙상장 기간제근로자 경력경쟁 모집 공고", "경남 진주시", source="cleaneye")
    assert not p.is_unified_recruit and p.filter_status == "excluded"


def test_gongmujik_kept_for_review():
    p = P("[공군 교육사령부] 26-5차 공무직근로자 채용 공고", None, source="gojobs")
    assert p.is_unified_recruit and p.filter_status == "needs_review"


def test_unified_recruit_in_jinju_shown_as_candidate():
    # 진주 공공기관 통합공채는 새 공고에 보이게(첨부 확인 표시)
    p = P("2026년 신입사원 공개채용", "경상남도 진주시", source="alio")
    assert p.is_unified_recruit and p.filter_status == "candidate"

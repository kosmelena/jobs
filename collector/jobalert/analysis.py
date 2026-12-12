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


# ───────────────────────── 적합도 점수 (무료 규칙 방식) ─────────────────────────
# 가중치(기획서 v2): 직무 35 · 자격·경력 35 · 근무지 20 · 급여·고용 10
# 공고 글에 적힌 단어만 보고 계산한다. 공고에 없는 조건은 지어내지 않고 '확인 필요'로 둔다.
import hashlib
import json
import re

from .filters import _squash

# 희망 직무(앱 '내 정보' 선택지) → 공고에서 찾을 단어
JOB_HINTS = {
    "전기설비 유지보수": ["유지보수", "설비관리", "설비보전", "전기보전", "전기설비", "보수"],
    "전기공사 시공": ["전기공사", "시공", "배선", "내선", "공사현장"],
    "전기안전관리": ["안전관리", "전기안전"],
    "시설·건물 관리": ["시설관리", "건물관리", "빌딩", "영선", "시설"],
    "전기설계·감리": ["설계", "감리", "CAD", "캐드"],
    "발전·변전 운영": ["발전", "변전", "송배전", "배전", "운전원"],
}
# 자격증: 위 등급을 가지면 아래 등급 요건도 채운 것으로 본다
CERT_COVERS = {
    "전기기사": {"전기기사", "전기산업기사", "전기기능사"},
    "전기산업기사": {"전기산업기사", "전기기능사"},
    "전기기능사": {"전기기능사"},
    "전기공사기사": {"전기공사기사", "전기공사산업기사"},
    "전기공사산업기사": {"전기공사산업기사"},
    "소방설비기사(전기)": {"소방설비기사(전기)"},
}
_CERT_PATTERNS = {
    "전기기사": re.compile(r"(?<!산업)(?<!공사)전기기사"),
    "전기산업기사": re.compile(r"(?<!공사)전기산업기사"),
    "전기기능사": re.compile(r"전기기능사"),
    "전기공사기사": re.compile(r"전기공사기사"),
    "전기공사산업기사": re.compile(r"전기공사산업기사"),
    "소방설비기사(전기)": re.compile(r"소방설비(?:산업)?기사(?:전기|\(전기\))"),
}
WEIGHTS = {"job": 35, "qual": 35, "region": 20, "pay": 10}


def profile_version(profile: dict | None) -> str | None:
    if not profile:
        return None
    clean = {k: v for k, v in profile.items() if k != "updated"}
    return hashlib.sha1(json.dumps(clean, ensure_ascii=False, sort_keys=True, default=str).encode()).hexdigest()[:10]


def _text(doc: dict) -> str:
    return " ".join(str(doc.get(k) or "") for k in
                    ("title", "job_field", "career", "education", "employment_type", "salary", "summary"))


def _posting_certs(sq: str) -> tuple[list[str], bool]:
    """공고가 말한 자격증 목록과 '우대'로만 적혔는지 여부."""
    found, all_pref = [], True
    for name, pat in _CERT_PATTERNS.items():
        for m in pat.finditer(sq):
            if name not in found:
                found.append(name)
            if "우대" not in sq[m.end():m.end() + 20]:
                all_pref = False
    return found, (all_pref if found else False)


def _career_need(doc: dict, sq: str) -> tuple[str, float | None]:
    """('무관'|'신입'|'경력'|'모름', 필요한 연수)"""
    src = _squash(doc.get("career") or "") + "|" + sq
    m = re.search(r"경력(\d+(?:\.\d+)?)년|(\d+(?:\.\d+)?)년이상", src)
    if m:
        return "경력", float(m.group(1) or m.group(2))
    if "무관" in src or "신입경력" in src or "신입/경력" in src:
        return "무관", 0
    if "신입" in src:
        return "신입", 0
    if "경력" in _squash(doc.get("career") or ""):
        return "경력", None
    return "모름", None


def _salary_max_manwon(text: str | None) -> float | None:
    """'연봉 3,000~3,500만원' → 3500, '월 250만원' → 3000(×12). 못 읽으면 None."""
    if not text:
        return None
    t = text.replace(",", "")
    nums = [float(x) for x in re.findall(r"(\d+(?:\.\d+)?)\s*만\s*원", t)]
    if not nums:
        nums = [float(x) / 10000 for x in re.findall(r"(\d{7,})\s*원", t)]
    if not nums:
        return None
    best = max(nums)
    if re.search(r"월\s*(급|급여)?\s*\d|월급|월\s*\d", t) and best < 1500:
        best *= 12
    return best


def rule_score(doc: dict, profile: dict | None) -> dict:
    """공고 1건의 적합도. 내 정보가 없으면 점수 없이 안내만 돌려준다."""
    if not profile:
        return {"score": None, "method": "rule", "reasons": ["설정 > 내 정보를 입력하면 적합도를 계산해요"],
                "qual_status": "확인 필요", "info": "부족"}
    raw = _text(doc)
    sq = _squash(raw)
    reasons, unknown = [], 0

    # 1) 직무 35
    wanted = profile.get("jobs") or []
    hits = [w for w in wanted if any(_squash(h) in sq for h in JOB_HINTS.get(w, [w]))]
    kw = doc.get("matched_keywords") or []
    strong = any(not k.startswith("NCS:") and k not in ("전기", "전력", "배전", "변전", "발전설비") for k in kw)
    if hits:
        job = 35
        reasons.append(f"💼 희망 직무({', '.join(hits[:2])})와 맞아요")
    elif strong:
        job = 28 if not wanted else 22
        reasons.append("💼 전기 직무예요" + ("" if not wanted else " (희망 직무와는 조금 달라요)"))
    elif kw:
        job = 15
        reasons.append("💼 전기 관련 단어만 보여서 실제 직무는 확인 필요해요")
        unknown += 1
    else:
        job = 10
        reasons.append("💼 모집표(첨부)에서 직무 확인이 필요해요")
        unknown += 1

    # 2) 자격·경력 35 (자격 20 + 경력 15)
    have = set()
    for c in profile.get("certs") or []:
        have |= CERT_COVERS.get(c, {c})
    need, only_pref = _posting_certs(sq)
    cert_status = "확인 필요"
    if need:
        ok = any(n in have for n in need)
        label = "·".join(need[:2])
        if ok:
            cert, cert_status = 20, "충족"
            reasons.append(f"📜 공고 자격({label}{' 우대' if only_pref else ''})을 갖췄어요")
        elif only_pref:
            cert, cert_status = 14, "충족"
            reasons.append(f"📜 {label}는 우대 조건이에요(필수 아님)")
        elif not profile.get("certs"):
            cert = 8
            reasons.append(f"📜 공고에 {label}가 적혀 있어요 · 내 자격증 미입력")
            unknown += 1
        else:
            cert, cert_status = 5, "미충족"
            reasons.append(f"📜 공고에 {label}가 적혀 있어요(아직 없음)")
    else:
        cert = 12
        unknown += 1

    kind, years = _career_need(doc, sq)
    mine = profile.get("career_years")
    career_status = "확인 필요"
    if kind in ("무관", "신입"):
        career, career_status = 15, "충족"
    elif kind == "경력" and years is not None and mine is not None:
        if mine >= years:
            career, career_status = 15, "충족"
        else:
            career, career_status = max(0, round(15 - (years - mine) * 5)), "미충족"
            reasons.append(f"🛠️ 경력 {years:g}년 이상 요구 · 봉원이 {mine:g}년")
    elif kind == "경력" and mine is not None and years is None:
        career = 11 if mine >= 1 else 5
        career_status = "충족" if mine >= 1 else "확인 필요"
    else:
        career = 8
        unknown += 1
    qual = cert + career
    qual_status = ("미충족" if "미충족" in (cert_status, career_status)
                   else "충족" if cert_status == "충족" and career_status == "충족"
                   else "확인 필요")

    # 3) 근무지 20
    rs = doc.get("region_status")
    place = doc.get("matched_region") or ""
    if rs == "core":
        region = 20
    elif rs == "adjacent":
        region = 15 if profile.get("commute", "adjacent") == "adjacent" else 4
        if region == 4:
            reasons.append(f"📍 {place}는 통근 범위(진주·사천) 밖이에요")
    elif rs == "out":
        region = 0
    else:
        region = 8
        unknown += 1

    # 4) 급여·고용 10 (고용형태 5 + 급여 5)
    want_emp = profile.get("employment") or []
    emp_text = _squash(" ".join(filter(None, [doc.get("employment_type"), doc.get("title")])))
    if not want_emp:
        emp = 5
    elif not emp_text or not any(x in emp_text for x in ("정규", "계약", "기간제", "무기")):
        emp = 3
    else:
        ok = False
        for w in want_emp:
            if w == "계약직":
                ok |= bool(re.search(r"(?<!무기)계약|기간제", emp_text))
            else:
                ok |= _squash(w)[:2] in emp_text
        emp = 5 if ok else 1
        if not ok:
            reasons.append("📝 원하는 고용형태와 달라요")
    want_pay = profile.get("salary_min")
    pay_max = _salary_max_manwon(doc.get("salary"))
    if not want_pay:
        pay_s = 5
    elif pay_max is None:
        pay_s = 3
    elif pay_max >= want_pay:
        pay_s = 5
    else:
        pay_s = 1
        reasons.append(f"💰 급여가 희망({want_pay:g}만원)보다 낮아 보여요")
    pay = emp + pay_s

    score = int(round(job + qual + region + pay))
    if unknown >= 3:
        reasons.append("🔎 공고에 적힌 정보가 적어서 원문 확인이 필요해요")
    return {
        "score": score, "method": "rule",
        "parts": {"job": job, "qual": qual, "region": region, "pay": pay},
        "qual_status": qual_status,
        "info": "부족" if unknown >= 3 else "충분",
        "reasons": reasons[:3],
    }

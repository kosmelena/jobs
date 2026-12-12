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
    # 단순 분류 10개 (2026-12-12, 건설·공사 / 운영·관리 / 전력·에너지)
    "전기 설계": ["전기설계", "설계", "CAD", "캐드", "도면", "견적", "적산"],
    "전기 시공": ["전기공사", "시공", "배선", "내선", "설치", "소방전기"],
    "전기 공무": ["공무", "현장관리", "공사관리"],
    "전기 감리": ["감리"],
    "전기 안전관리": ["안전관리", "전기안전", "선임"],
    "설비 보전": ["보전", "유지보수", "설비관리", "생산설비", "공무", "정비"],
    "시설 관리": ["시설관리", "건물관리", "빌딩", "영선", "시설", "기전", "아파트"],
    "자동제어·계장": ["계장", "PLC", "자동제어", "제어", "계측"],
    "발전·변전 운영": ["발전", "변전", "운전원", "수배전"],
    "송배전 선로": ["송배전", "송전", "배전", "선로", "전기원", "가공", "지중"],
    # 그 전(16개) 선택지 호환
    "전기설계": ["전기설계", "설계"],
    "전기CAD·도면": ["CAD", "캐드", "도면"],
    "전기견적·적산": ["견적", "적산"],
    "전력계통·전력기술": ["전력기술", "계통", "전력"],
    "전기공사 시공(현장)": ["전기공사", "시공", "배선", "내선", "현장"],
    "전기공사 공무·현장관리": ["공무", "현장관리", "공사관리"],
    "소방전기 시공": ["소방전기", "소방"],
    "공장 전기공무(설비보전)": ["공무", "보전", "공장", "설비"],
    "생산설비 유지보수": ["유지보수", "설비관리", "보수", "보전", "생산설비"],
    "계장·자동제어(PLC)": ["계장", "PLC", "자동제어", "제어"],
    "전기감리": ["감리"],
    "전기안전관리자(선임)": ["안전관리", "전기안전", "선임"],
    "건물·시설 전기관리": ["시설관리", "건물관리", "빌딩", "영선", "시설", "기전"],
    "발전소 운전·정비": ["발전", "운전원", "정비"],
    "변전소·배전 운영": ["변전", "배전", "수배전"],
    "송배전·선로(전기원)": ["송배전", "송전", "선로", "전기원", "가공"],
    # 예전 선택지(이미 저장된 내 정보 호환)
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


def profile_key(profile: dict | None) -> str | None:
    """앱(web/app.js profileKey)과 똑같은 모양의 '내 정보 열쇠'. 공고 fit.pk 에 넣어 두면
    앱이 '이 점수가 지금 내 정보로 계산된 것인지' 알 수 있다(다르면 앱이 바로 다시 계산해 보여 줌)."""
    if not profile:
        return None

    def num(v):
        if v in (None, ""):
            return None
        v = float(v)
        return int(v) if v.is_integer() else v

    def arr(v):
        return sorted(v or [])

    return json.dumps([arr(profile.get("jobs")), arr(profile.get("certs")), arr(profile.get("employment")),
                       num(profile.get("career_years")), profile.get("education") or None, num(profile.get("salary_min")),
                       profile.get("commute") or "adjacent"], ensure_ascii=False, separators=(",", ":"))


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
    commute = profile.get("commute", "adjacent")   # jinju(진주만) / core(진주·사천) / adjacent(인접 지역까지)
    if rs == "core" and (commute != "jinju" or place == "진주"):
        region = 20
    elif rs == "core":                                   # 진주만 원하는데 사천
        region = 6
        reasons.append(f"📍 {place}는 통근 범위(진주) 밖이에요")
    elif rs == "adjacent":
        region = 15 if commute == "adjacent" else 4
        if region == 4:
            reasons.append(f"📍 {place}는 통근 범위({'진주' if commute == 'jinju' else '진주·사천'}) 밖이에요")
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


# ───────────────────────── 제미나이 판단 (무료 등급, 선택) ─────────────────────────
# GEMINI_API_KEY(GitHub Secrets)가 있을 때만 쓴다. 없거나 한도에 걸리면 규칙 점수만 남긴다.
# 직무(35)·자격경력(35)만 AI가 판단하고, 근무지(20)·급여고용(10)은 규칙 점수를 그대로 쓴다.
# 무료 등급은 보낸 내용이 구글 제품 개선에 쓰일 수 있어, 이름 등 개인 식별 정보는 보내지 않는다.
import os

# 앞의 것이 한도(429)·없음(404)이면 다음 것. 2.5-flash-lite 는 새 사용자에게 막힘(2026-12-12 실측 404)
GEMINI_MODELS = ["gemini-3.1-flash-lite", "gemini-3.5-flash-lite"]
AI_JOB_CLASS = {"적합": "suitable", "확인 필요": "needs_review", "제외": "excluded"}

_AI_SCHEMA = {
    "type": "object",
    "properties": {
        "job_class": {"type": "string", "enum": ["적합", "확인 필요", "제외"],
                      "description": "실제 전기 기술직이면 적합, 글만으로 알 수 없으면 확인 필요, 전기 기술직이 아니면 제외"},
        "job_score": {"type": "integer", "minimum": 0, "maximum": 35},
        "qual_score": {"type": "integer", "minimum": 0, "maximum": 35},
        "qual_status": {"type": "string", "enum": ["충족", "미충족", "확인 필요"]},
        "reasons": {"type": "array", "items": {"type": "string"}, "minItems": 1, "maxItems": 3},
    },
    "required": ["job_class", "job_score", "qual_score", "qual_status", "reasons"],
}

_AI_PROMPT = """너는 경남 진주의 전기 기술직 구직자를 돕는 채용공고 분석가야.
아래 [공고]와 [구직자 정보]를 비교해서 JSON으로만 답해.

규칙
- [공고]에 적힌 내용만 근거로 써. 자격증·경력·급여·마감일을 지어내지 마. 공고에 없으면 '확인 필요'.
- job_class: 실제로 전기 설비·공사·안전관리·설계·감리·운영 같은 전기 기술 일을 하는 자리면 '적합',
  글만으로 알 수 없으면(예: 통합공채, 직무 설명 없음) '확인 필요', 전기 기술 일이 아니면(영업, 사무, 단순 판매 등) '제외'.
- job_score(0~35): 구직자의 희망 직무와 얼마나 맞는지.
- qual_score(0~35): 자격증(20)과 경력(15) 요건을 구직자가 얼마나 갖췄는지. 상위 자격(전기기사)은 하위 자격(전기산업기사·전기기능사) 요건을 채운 것으로 봐.
- qual_status: 필수 요건을 다 갖췄으면 '충족', 하나라도 확실히 못 갖췄으면 '미충족', 공고에 요건이 없거나 애매하면 '확인 필요'.
  필수 요건을 못 갖춰도 전기 기술직이면 job_class 를 '제외'로 하지 마.
- reasons: 한국어 2~3줄, 각 40자 이내, 존댓말(~요). 공고에 적힌 단어를 근거로.

[공고]
{posting}

[구직자 정보]
{profile}
"""


def _ai_inputs(doc: dict, profile: dict) -> tuple[str, str]:
    keys = [("제목", "title"), ("기관·회사", "company"), ("모집분야", "job_field"), ("근무지", "work_region"),
            ("경력", "career"), ("학력", "education"), ("고용형태", "employment_type"), ("급여", "salary"),
            ("내용", "summary")]
    posting = "\n".join(f"{k}: {str(doc.get(f))[:1500]}" for k, f in keys if doc.get(f))
    prof = {
        "희망 직무": profile.get("jobs") or "미입력",
        "자격증": profile.get("certs") or "미입력",
        "관련 경력(년)": profile.get("career_years") if profile.get("career_years") is not None else "미입력",
        "학력": profile.get("education") or "미입력",
        "원하는 고용형태": profile.get("employment") or "상관없음",
    }
    return posting, json.dumps(prof, ensure_ascii=False)


class QuotaExceeded(Exception):
    """무료 한도에 걸림 → 이번 실행에서는 AI 호출을 멈춘다."""


class GeminiReviewer:
    def __init__(self, api_key: str, models: list[str] | None = None, client=None):
        if client is None:
            from google import genai
            from google.genai import types
            client = genai.Client(api_key=api_key, http_options=types.HttpOptions(timeout=30_000))
        self.client = client
        self.models = list(models or GEMINI_MODELS)

    @classmethod
    def from_env(cls) -> "GeminiReviewer | None":
        key = (os.environ.get("GEMINI_API_KEY") or "").strip()
        if not key:
            return None
        extra = (os.environ.get("GEMINI_MODEL") or "").strip()
        models = [extra] + [m for m in GEMINI_MODELS if m != extra] if extra else None
        return cls(key, models)

    def _call(self, model: str, prompt: str) -> dict:
        resp = self.client.models.generate_content(
            model=model, contents=prompt,
            config={"response_mime_type": "application/json", "response_json_schema": _AI_SCHEMA,
                    "temperature": 0},
        )
        return json.loads(resp.text or "")

    def review(self, doc: dict, profile: dict) -> dict:
        posting, prof = _ai_inputs(doc, profile)
        prompt = _AI_PROMPT.format(posting=posting, profile=prof)
        last, saw_quota = None, False
        for model in list(self.models):
            try:
                out = self._call(model, prompt)
                return dict(_validate(out), model=model)
            except Exception as e:  # 모델 없음(404)·한도(429)면 다음 모델, 둘 다 한도면 멈춤
                code = getattr(e, "code", None)
                last = e
                if code == 404:
                    self.models.remove(model)
                    continue
                if code == 429:
                    saw_quota = True
                    continue
                raise
        if saw_quota:
            raise QuotaExceeded(str(last)[:200])
        raise RuntimeError(f"사용할 수 있는 제미나이 모델 없음: {str(last)[:200]}")


def _validate(out: dict) -> dict:
    def clamp(v, hi):
        return max(0, min(hi, int(v)))
    jc = out.get("job_class")
    qs = out.get("qual_status")
    if jc not in AI_JOB_CLASS or qs not in ("충족", "미충족", "확인 필요"):
        raise ValueError("AI 답 형식 오류")
    reasons = [str(r).strip()[:60] for r in (out.get("reasons") or []) if str(r).strip()][:3]
    return {"job_class": jc, "job": clamp(out["job_score"], 35), "qual": clamp(out["qual_score"], 35),
            "qual_status": qs, "reasons": reasons or ["AI 근거 없음"]}


def merge_ai(rule_fit: dict, ai: dict) -> dict:
    """규칙 점수에 AI 판단을 얹는다. 근무지·급여고용은 규칙 점수 그대로."""
    parts = dict(rule_fit.get("parts") or {})
    parts.update({"job": ai["job"], "qual": ai["qual"]})
    tail = [r for r in rule_fit.get("reasons", []) if r.startswith(("📍", "💰", "📝"))]
    return dict(rule_fit, parts=parts, score=int(sum(parts.values())), method="ai",
                qual_status=ai["qual_status"], job_class=ai["job_class"], model=ai.get("model"),
                reasons=(["🤖 " + ai["reasons"][0]] + ai["reasons"][1:] + tail)[:3],
                rule_score=rule_fit.get("score"))

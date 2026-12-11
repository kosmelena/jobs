"""0단계: 승인받은 공공데이터 API 4종 실제 호출 점검.

  python -m jobalert.check_apis [--out report_dir]

출처마다 1번(최소 건수) 호출해서
- 정상 응답인지, 오류라면 어떤 오류 코드인지
- 받은 건수, 첫 공고의 응답 칸 이름
- 표준 모델로 바꾼 결과(제목·기관·근무지·마감일·링크)와 1차 거르기 결과
를 보고서(report.md)와 샘플(samples/*.json, 앞 3건)로 남긴다. 인증키는 어디에도 기록하지 않는다.
성공하지 못한 출처는 '확인 필요'로 남긴다.
"""
from __future__ import annotations

import argparse
import json
import os

from .filters import apply_first_filter
from .sources import AlioSource, CleaneyeSource, GojobsSource, GyeongnamSource
from .sources.base import mask

GYEONGNAM_CANDIDATES = ["gyeongnamworkList", "getGyeongnamworkList", "gyeongnamworklist", "getList", "list"]


def check(source, out_dir: str) -> dict:
    row = {"source": source.name, "label": source.label}
    ok, why = source.is_enabled()
    if not ok and source.name == "gyeongnam" and "GYEONGNAM_PATH" in why:
        ok = True  # 점검에서는 꺼진 상태여도 주소를 시험한다
    if not ok:
        row.update(result="확인 필요", detail=f"비활성: {why}")
        return row
    try:
        items = source.fetch_raw()
    except Exception as e:
        row.update(result="확인 필요", detail=mask(f"{type(e).__name__}: {e}")[:400])
        return row
    row["count"] = len(items)
    if not items:
        row.update(result="확인 필요", detail="정상 응답이지만 0건 — 조회 조건·기능 경로 확인 필요")
        return row
    first = items[0]
    row["fields"] = sorted(first.keys()) if isinstance(first, dict) else str(type(first))
    # 칸 이름만으로 알 수 없는 값(지역 코드 등)을 보기 위해 앞 3건의 실제 값을 짧게 남긴다(공개 데이터)
    row["raw"] = [{k: (str(v)[:60] if v is not None else None) for k, v in it.items() if not isinstance(v, (list, dict))}
                  for it in items[:3] if isinstance(it, dict)]
    normalized = []
    for it in items[:3]:
        try:
            p = source.normalize(it)
        except Exception as e:
            normalized.append({"error": f"{type(e).__name__}: {e}"})
            continue
        if p is None:
            normalized.append({"error": "필수 칸(ID·제목) 없음 — 응답 칸 이름 확인 필요"})
            continue
        apply_first_filter(p)
        normalized.append({k: getattr(p, k) for k in
                           ("source_id", "title", "company", "work_region", "deadline", "url",
                            "filter_status", "filter_reason")})
    row["normalized"] = normalized
    bad = [n for n in normalized if "error" in n]
    row["result"] = "응답 확인(표준화 일부 실패)" if bad else "응답 확인"
    os.makedirs(os.path.join(out_dir, "samples"), exist_ok=True)
    with open(os.path.join(out_dir, "samples", f"{source.name}.json"), "w", encoding="utf-8") as f:
        json.dump(items[:3], f, ensure_ascii=False, indent=1)
    return row


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="api_check")
    args = ap.parse_args(argv)
    sources = [AlioSource(rows=20, max_pages=1), CleaneyeSource(), GojobsSource(window_days=3, rows=50),
               GyeongnamSource(rows=10, max_pages=1)]
    rows = [check(s, args.out) for s in sources]
    # 경남 일자리정보: 주소 뒤 기능 경로가 공식 페이지에 없어서, 코드 12(서비스 없음)가 나오면 흔한 이름 몇 개를 차례로 시험
    gn = rows[3]
    if gn["result"] == "확인 필요" and "12" in gn.get("detail", "") and not os.environ.get("GYEONGNAM_PATH"):
        probe = []
        for cand in GYEONGNAM_CANDIDATES:
            os.environ["GYEONGNAM_PATH"] = cand
            r = check(GyeongnamSource(rows=10, max_pages=1), args.out)
            probe.append(f"{cand} → {r['result']}")
            if r["result"].startswith("응답 확인"):
                r["detail"] = f"기능 경로 찾음: GYEONGNAM_PATH={cand} (GitHub Variables 에 넣어 주세요)"
                r["probe"] = probe
                rows[3] = r
                break
        else:
            gn["probe"] = probe
        os.environ.pop("GYEONGNAM_PATH", None)

    lines = ["# 0단계 API 점검 결과", "", "| 출처 | 결과 | 건수 | 비고 |", "| --- | --- | ---: | --- |"]
    for r in rows:
        lines.append(f"| {r['label']} | {r['result']} | {r.get('count', '-')} | {r.get('detail', '')} |")
    for r in rows:
        lines += ["", f"## {r['label']}", ""]
        if r.get("fields"):
            lines.append("응답 칸: `" + "`, `".join(r["fields"]) + "`")
        for n in r.get("normalized", []):
            lines.append("- " + json.dumps(n, ensure_ascii=False))
        for i, raw in enumerate(r.get("raw", []), 1):
            lines.append(f"<details><summary>원본 값 {i}</summary>\n\n```json\n{json.dumps(raw, ensure_ascii=False, indent=1)}\n```\n</details>")
        if r.get("probe"):
            lines.append("- 기능 경로 탐색: " + "; ".join(r["probe"]))
        if r.get("detail"):
            lines.append(f"- 상세: {r['detail']}")
    report = "\n".join(lines) + "\n"
    os.makedirs(args.out, exist_ok=True)
    with open(os.path.join(args.out, "report.md"), "w", encoding="utf-8") as f:
        f.write(report)
    print(report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

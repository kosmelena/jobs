"""명령줄 실행.

  python -m jobalert.run collect [--force]   수집 1회
  python -m jobalert.run status              출처별 상태 보기
"""
from __future__ import annotations

import argparse
import json
import sys

from .pipeline import run_all
from .sources import all_sources
from .store import get_store


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="jobalert")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("collect", help="수집 1회 실행")
    c.add_argument("--force", action="store_true", help="출처별 실행 간격을 무시하고 모두 실행")
    c.add_argument("--only", help="특정 출처만 (예: alio,gojobs)")
    sub.add_parser("status", help="출처별 마지막 상태")
    args = ap.parse_args(argv)

    store = get_store()
    if args.cmd == "collect":
        sources = all_sources()
        if args.only:
            names = set(args.only.split(","))
            sources = [s for s in sources if s.name in names]
        log = run_all(store, sources, force=args.force)
        print(json.dumps(log, ensure_ascii=False, indent=1))
        # 모든 활성 출처가 실패했을 때만 실패로 끝낸다(하나라도 되면 성공)
        statuses = [s.get("status") for s in log.get("sources", [])]
        if statuses and "error" in statuses and not any(s in ("ok", "skipped") for s in statuses):
            return 1
        return 0
    if args.cmd == "status":
        for s in all_sources():
            st = store.get_state(s.name)
            print(f"{s.label:24} 상태={st.get('last_status', '-'):9} 마지막성공={st.get('last_success', '-')} "
                  f"검증={'완료' if s.verified else '확인 필요'} 오류={st.get('last_error') or '-'}")
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())

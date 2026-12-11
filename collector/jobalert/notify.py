"""푸시 알림.

1단계 규칙: '테스트 알림'만 보낸다. 운영 알림(새 공고 알림)은 2차 판정(2단계)이 생긴 뒤
NOTIFY_MODE=live 로 켠다. 지금은 live 로 설정해도 켜지지 않게 막아 둔다.

  python -m jobalert.notify test     등록된 기기에 테스트 알림 1건
"""
from __future__ import annotations

import argparse
import json
from datetime import date, datetime, timedelta, timezone

from . import config
from .store import get_store

LIVE_NOTIFY_IMPLEMENTED = False  # 2단계에서 True
KST = timezone(timedelta(hours=9))


def posting_summary(doc: dict, today: date | None = None) -> tuple[str, str]:
    """알림 제목·본문(대충 요약). 제목: ⚡ 공고 제목 / 본문: 회사 · 📍지역 · ⏰마감."""
    today = today or datetime.now(KST).date()
    title = f"⚡ {doc.get('title') or '새 공고'}"
    parts = [doc.get("company") or "기관명 미기재"]
    region = doc.get("matched_region") or doc.get("work_region")
    if region:
        parts.append(f"📍{region}")
    dl = doc.get("deadline")
    if dl:
        try:
            left = (date.fromisoformat(dl) - today).days
            parts.append(f"⏰{dl[5:].replace('-', '/')} 마감" + (f" D-{left}" if left >= 0 else ""))
        except ValueError:
            pass
    else:
        parts.append("⏰상시·마감일 미기재")
    return title[:80], " · ".join(parts)[:150]


def _sample_posting() -> tuple[str, dict] | None:
    """테스트용: 가장 최근 '새 공고' 1건."""
    try:
        store = get_store()
        db = getattr(store, "db", None)
        if db is None:
            return None
        q = (db.collection("postings").where("filter_status", "==", "candidate")
             .order_by("first_seen", direction="DESCENDING").limit(1))
        for snap in q.stream():
            return snap.id, snap.to_dict()
    except Exception:
        return None
    return None


def send_test() -> dict:
    """테스트 알림 1건. 최근 새 공고 1건을 실제 알림 모양(요약 + 누르면 그 공고 화면)으로 보낸다."""
    import firebase_admin
    from firebase_admin import credentials, messaging

    raw = config.env("FIREBASE_SERVICE_ACCOUNT_JSON")
    if not raw:
        return {"status": "확인 필요", "message": "FIREBASE_SERVICE_ACCOUNT_JSON 미설정"}
    if not firebase_admin._apps:
        firebase_admin.initialize_app(credentials.Certificate(json.loads(raw)))
    tokens = get_store().list_device_tokens()
    if not tokens:
        return {"status": "확인 필요", "message": "등록된 기기 없음 — 앱에서 '알림 켜기'를 먼저 눌러 주세요"}
    sample = _sample_posting()
    if sample:
        pid, doc = sample
        title, body = posting_summary(doc)
        data = {"title": f"[테스트] {title}"[:90], "body": body, "posting_id": pid}
    else:
        data = {"title": "봉원이 취뽀 도우미❤️ 테스트", "body": "알림이 잘 도착했어요 (테스트)", "posting_id": ""}
    results = []
    for t in tokens:
        # 데이터만 보내고, 알림 모양은 앱의 서비스 워커가 만든다(누르면 그 공고 화면으로 이동).
        msg = messaging.Message(token=t, data=data, webpush=messaging.WebpushConfig(headers={"Urgency": "high"}))
        try:
            messaging.send(msg)
            results.append("보냄")
        except Exception as e:
            results.append(f"실패({type(e).__name__})")
    # '보냄'은 FCM 서버가 받았다는 뜻. 실제 아이폰 도착 여부는 기기에서 확인해야 한다.
    return {"status": "FCM 전달 요청 완료(기기 도착은 직접 확인)", "sample": data.get("title"), "results": results}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["test"])
    args = ap.parse_args(argv)
    if args.cmd == "test":
        print(json.dumps(send_test(), ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

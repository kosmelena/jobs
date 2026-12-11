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


def posting_summary(doc: dict) -> str:
    """알림 본문(대충 요약).

    아이폰은 알림 '제목'을 한 줄로 자르기 때문에 제목 칸은 비우고, 본문에 몰아 쓴다.
      1~2줄: 공고 제목
      3줄:   회사명 · 소재지 · 직무적합도
    직무적합도 점수는 2단계(AI 판정)에서 채운다. 그 전에는 '준비 중'으로 둔다(지어내지 않음).
    """
    title = (doc.get("title") or "새 공고").strip()
    region = doc.get("matched_region") or doc.get("work_region") or "소재지 미기재"
    score = doc.get("fit_score")
    fit = f"적합도 {score}점" if isinstance(score, (int, float)) else "적합도 준비 중"
    meta = " · ".join([doc.get("company") or "기관명 미기재", f"📍{region}", fit])
    return f"{title[:70]}\n{meta}"[:180]


def notification_title(doc: dict) -> str:
    """알림 맨 윗줄. 아이폰은 이 줄을 한 줄로 자르고, 비우면 앱 이름을 대신 넣는다.
    그래서 짧고 쓸모 있는 말로: '⚡ 진주 새 공고'."""
    region = doc.get("matched_region") or ""
    return f"⚡ {region} 새 공고".replace("  ", " ")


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
        data = {"title": "[테스트] " + notification_title(doc), "body": posting_summary(doc), "posting_id": pid}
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
    return {"status": "FCM 전달 요청 완료(기기 도착은 직접 확인)", "sample": data.get("body"), "results": results}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["test"])
    args = ap.parse_args(argv)
    if args.cmd == "test":
        print(json.dumps(send_test(), ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

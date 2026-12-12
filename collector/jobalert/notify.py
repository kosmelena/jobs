"""푸시 알림.

- 새 공고 알림: 수집 중 처음 발견한 '새 공고'(1차 통과, AI가 '제외'로 보지 않은 것)를 보낸다.
  적합도 점수가 붙은 뒤 보낸다. GitHub Variables NOTIFY_MODE=off 로 끌 수 있다.
- 한 번에 너무 많이 오지 않게 실행 1회당 최대 LIVE_MAX_PER_RUN 건(점수 높은 순), 나머지는 앱에서 확인.

  python -m jobalert.notify test     등록된 기기에 테스트 알림 1건
"""
from __future__ import annotations

import argparse
import json
from datetime import date, datetime, timedelta, timezone

from . import config
from .store import get_store

LIVE_NOTIFY_IMPLEMENTED = True
LIVE_MAX_PER_RUN = 5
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
    그래서 짧게 '⚡ New' 로 쓴다(사용자 요청)."""
    return "⚡ New"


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


def _fcm_sender():
    """firebase-admin 으로 보내는 함수. (토큰, 데이터) → None, 실패하면 예외."""
    import firebase_admin
    from firebase_admin import credentials, messaging

    if not firebase_admin._apps:
        raw = config.env("FIREBASE_SERVICE_ACCOUNT_JSON")
        if not raw:
            return None
        firebase_admin.initialize_app(credentials.Certificate(json.loads(raw)))

    def send(token: str, data: dict) -> None:
        messaging.send(messaging.Message(token=token, data=data,
                                         webpush=messaging.WebpushConfig(headers={"Urgency": "high"})))
    return send


def live_enabled() -> bool:
    return LIVE_NOTIFY_IMPLEMENTED and (config.env("NOTIFY_MODE", "live") or "live").lower() != "off"


def send_live(store, docs: dict[str, dict], sender=None) -> dict:
    """새 공고 알림. docs 중 notify_state == 'pending' 인 것만 보내고 상태를 바꿔 저장한다."""
    todo = {k: d for k, d in docs.items() if d.get("notify_state") == "pending"}
    stats = {"sent": 0, "held": 0, "status": "nothing"}
    if not todo:
        return stats
    if not live_enabled():
        stats["status"] = "off"
        return stats
    for d in todo.values():
        if d.get("job_class") == "excluded":
            d["notify_state"] = "skipped_ai_excluded"
    ready = [(k, d) for k, d in todo.items() if d["notify_state"] == "pending"]
    ready.sort(key=lambda kd: kd[1].get("fit_score") if isinstance(kd[1].get("fit_score"), (int, float)) else -1,
               reverse=True)
    tokens = store.list_device_tokens()
    sender = sender or (_fcm_sender() if tokens else None)
    now = datetime.now(KST).isoformat(timespec="seconds")
    for i, (pid, d) in enumerate(ready):
        if i >= LIVE_MAX_PER_RUN:
            d["notify_state"] = "held_bulk"          # 너무 많아서 알림 생략(앱 목록에는 있음)
            stats["held"] += 1
            continue
        if not tokens or sender is None:
            d["notify_state"] = "no_device"
            continue
        data = {"title": notification_title(d), "body": posting_summary(d), "posting_id": pid}
        ok = 0
        for t in tokens:
            try:
                sender(t, data)
                ok += 1
            except Exception as e:
                print(f"[notify] 전송 실패: {type(e).__name__}", flush=True)
        d["notify_state"] = "sent" if ok else "failed"
        d["notified_at"] = now
        stats["sent"] += 1 if ok else 0
    store.put_postings(todo)
    stats["status"] = "ok"
    return stats


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["test"])
    args = ap.parse_args(argv)
    if args.cmd == "test":
        print(json.dumps(send_test(), ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

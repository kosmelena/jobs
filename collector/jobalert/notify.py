"""푸시 알림.

1단계 규칙: '테스트 알림'만 보낸다. 운영 알림(새 공고 알림)은 2차 판정(2단계)이 생긴 뒤
NOTIFY_MODE=live 로 켠다. 지금은 live 로 설정해도 켜지지 않게 막아 둔다.

  python -m jobalert.notify test     등록된 기기에 테스트 알림 1건
"""
from __future__ import annotations

import argparse
import json

from . import config
from .store import get_store

LIVE_NOTIFY_IMPLEMENTED = False  # 2단계에서 True


def send_test(title: str = "봉원이 취뽀 도우미♥ 테스트", body: str = "알림이 잘 도착했어요 (테스트)") -> dict:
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
    results = []
    for t in tokens:
        msg = messaging.Message(
            token=t,
            webpush=messaging.WebpushConfig(
                notification=messaging.WebpushNotification(title=title, body=body, icon="/icons/icon-192.png"),
                fcm_options=messaging.WebpushFCMOptions(link="/"),
            ),
        )
        try:
            messaging.send(msg)
            results.append("보냄")
        except Exception as e:
            results.append(f"실패({type(e).__name__})")
    # '보냄'은 FCM 서버가 받았다는 뜻. 실제 아이폰 도착 여부는 기기에서 확인해야 한다.
    return {"status": "FCM 전달 요청 완료(기기 도착은 직접 확인)", "results": results}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["test"])
    args = ap.parse_args(argv)
    if args.cmd == "test":
        print(json.dumps(send_test(), ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""수집 한 번 실행: 출처별 수집 → 표준화 → 1차 거르기 → 중복 제거·저장 → 실행 기록."""
from __future__ import annotations

import hashlib
import json
import os
import time
from datetime import datetime, timedelta, timezone

from . import dedup
from .analysis import AI_JOB_CLASS, GeminiReviewer, QuotaExceeded, merge_ai, profile_key, profile_version, rule_score
from .filters import apply_first_filter
from .models import Posting
from .sources.base import Source, mask
from .store.base import Store

KST = timezone(timedelta(hours=9))

# 출처별 최소 실행 간격(분). 예약은 10분마다 돌지만 호출 한도를 아끼기 위해 출처마다 다르게 둔다.
MIN_INTERVAL = {"alio": 10, "gojobs": 30, "cleaneye": 30, "gyeongnam": 60, "giba": 30, "work24": 60, "incruit": 60}

# 내용이 바뀌었는지 볼 때 비교하는 칸
_WATCHED = ["title", "company", "deadline", "work_region", "job_field", "employment_type", "salary", "url"]


def now_iso() -> str:
    return datetime.now(KST).isoformat(timespec="seconds")


# 사이트 등록·수정 시각: 바뀌면 저장은 하되 '내용 변경' 기록에는 넣지 않는다
_SITE_TIME = ["site_updated", "site_updated_kind"]


def content_hash(p: Posting) -> str:
    raw = json.dumps({k: getattr(p, k) for k in _WATCHED + _SITE_TIME}, ensure_ascii=False, sort_keys=True)
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]


def _due(store: Store, source: Source, force: bool) -> bool:
    if force:
        return True
    state = store.get_state(source.name)
    last = state.get("last_attempt")
    if not last:
        return True
    # 지난번에 접속 실패했으면 정해진 간격(30·60분)을 기다리지 않고 다음 차례(10분 뒤)에 바로 다시 시도
    minutes = 10 if state.get("last_status") == "error" else MIN_INTERVAL.get(source.name, 10)
    gap = timedelta(minutes=minutes - 1)
    return datetime.now(KST) - datetime.fromisoformat(last) >= gap


def score_doc(doc: dict, profile: dict | None, pv: str | None) -> None:
    """공고 문서에 적합도(fit)를 붙인다. 1차 제외 공고는 계산하지 않는다."""
    if doc.get("filter_status") in ("excluded", "merged"):
        return
    fit = rule_score(doc, profile)
    fit["pv"] = pv
    fit["pk"] = profile_key(profile)
    doc["fit"] = fit
    doc["fit_score"] = fit["score"]


AI_QUEUE_MAX = 1000


def ai_pass(store: Store, profile: dict | None, new_ids: list[str], reviewer=None, limit: int | None = None) -> dict:
    """규칙 점수가 붙은 공고를 제미나이로 다시 본다. 한 번에 limit 건까지, 남은 건 다음 실행으로."""
    stats = {"reviewed": 0, "queued": 0, "status": "off"}
    meta = store.get_meta("ai_queue")
    queue = list(dict.fromkeys(list(new_ids) + list(meta.get("ids", []))))[:AI_QUEUE_MAX]
    if not profile:
        queue = []
    reviewer = reviewer if reviewer is not None else GeminiReviewer.from_env()
    if reviewer and queue:
        limit = limit or int(os.environ.get("GEMINI_MAX_PER_RUN") or 20)
        pv = profile_version(profile)
        take, queue = queue[:limit], queue[limit:]
        docs = store.get_postings(take)
        done: dict[str, dict] = {}
        stats["status"] = "ok"
        pause = float(os.environ.get("GEMINI_PAUSE_SEC") or 4) if limit > 1 else 0
        for i, doc_id in enumerate(take):
            doc = docs.get(doc_id)
            fit = (doc or {}).get("fit") or {}
            if not doc or fit.get("pv") != pv or fit.get("method") != "rule" or fit.get("score") is None:
                continue
            if i and pause and getattr(reviewer, "pace", True):
                time.sleep(pause)                  # 무료 등급 분당 한도에 덜 걸리게 천천히
            try:
                ai = reviewer.review(doc, profile)
            except QuotaExceeded:
                stats["status"] = "quota"
                queue = take[i:] + queue          # 한도에 걸림 → 남은 건 다음 실행에서
                break
            except Exception as e:
                print(f"[ai] {doc_id} 판단 실패: {mask(f'{type(e).__name__}: {e}')[:150]}", flush=True)
                stats["status"] = "partial"
                continue
            doc["fit"] = merge_ai(fit, ai)
            doc["fit_score"] = doc["fit"]["score"]
            doc["job_class"] = AI_JOB_CLASS[ai["job_class"]]
            done[doc_id] = doc
        if done:
            store.put_postings(done)
        stats["reviewed"] = len(done)
    stats["queued"] = len(queue)
    if queue != meta.get("ids", []):
        store.put_meta("ai_queue", {"ids": queue, "at": now_iso()})
    return stats


def rescore_if_profile_changed(store: Store, profile: dict | None, new_ids: list[str] | None = None) -> int:
    """내 정보가 바뀌면 남아 있는 공고 전부를 다시 계산한다(바뀌지 않으면 읽지 않음)."""
    pv = profile_version(profile)
    meta = store.get_meta("score")
    if meta.get("pv") == pv:
        if profile and not meta.get("pk"):
            # 한 번만: 예전에 계산된 점수(AI 판단 포함)는 그대로 두고 '내 정보 열쇠'만 붙인다
            docs = {k: d for k, d in store.scorable_postings().items() if (d.get("fit") or {}).get("pv") == pv}
            for d in docs.values():
                d["fit"]["pk"] = profile_key(profile)
            if docs:
                store.put_postings(docs)
            store.put_meta("score", dict(meta, pk=True))
        return 0
    docs = store.scorable_postings()
    for d in docs.values():
        score_doc(d, profile, pv)
    if new_ids is not None:
        new_ids.extend(sorted(docs, key=lambda k: str(docs[k].get("first_seen") or ""), reverse=True))
    if docs:
        store.put_postings(docs)
    store.put_meta("score", {"pv": pv, "at": now_iso(), "count": len(docs), "pk": True})
    return len(docs)


def process_source(store: Store, source: Source, force: bool = False, profile: dict | None = None,
                   scored_ids: list[str] | None = None, created_ids: list[str] | None = None) -> dict:
    stats = {"source": source.name, "status": "skipped", "message": "", "fetched": 0,
             "new": 0, "updated": 0, "unchanged": 0, "merged": 0,
             "candidate": 0, "needs_review": 0, "excluded": 0}
    state = store.get_state(source.name)
    if not _due(store, source, force):
        stats["message"] = "실행 간격 전 — 건너뜀"
        return stats

    started = now_iso()
    result = source.run()
    stats["status"] = result.status
    stats["message"] = result.message
    stats["fetched"] = result.raw_count
    state.update({"label": source.label, "last_attempt": started, "last_status": result.status,
                  "verified": source.verified})
    if result.status != "ok":
        if result.status == "error":
            state["last_error"] = mask(result.message)[:500]
            state["consecutive_failures"] = state.get("consecutive_failures", 0) + 1
        store.put_state(source.name, state)
        return stats

    index = store.load_index(source.name)
    # 1) 바뀐 것만 고르기
    todo = []
    for p in result.postings:
        apply_first_filter(p, result.extra_codes.get(p.source_id))
        stats[p.filter_status] += 1
        h = content_hash(p)
        known = index.get(p.source_id)
        if known and known[1] == h:
            stats["unchanged"] += 1
            continue
        todo.append((p, h, known, known[0] if known else dedup.fingerprint(p)))

    # 2) 기존 문서를 한 번에 읽고(묶음 요청), 합친 결과를 한 번에 저장(묶음 쓰기)
    existing_map = store.get_postings(list({t[3] for t in todo})) if todo else {}
    pending: dict[str, dict] = {}
    by_company: dict[str, dict[str, dict]] = {}   # 회사별 기존 공고(이번 실행 안에서 한 번만 읽음)
    for p, h, known, doc_id in todo:
        existing = pending.get(doc_id) or existing_map.get(doc_id)
        if existing is None and not known:
            # 지문이 안 맞아도 같은 회사·비슷한 제목·같은 마감일이면 다른 사이트의 같은 공고로 묶는다
            cn = dedup.norm_company(p.company)
            if cn:
                if cn not in by_company:
                    by_company[cn] = store.find_by_company(cn)
                group = dict(by_company[cn])
                group.update({k: v for k, v in pending.items() if v.get("company_norm") == cn})
                dup = dedup.find_duplicate(p, group)
                if dup:
                    doc_id = dup
                    existing = group[dup]
        doc = _merge(existing, p, h, started)
        score_doc(doc, profile, profile_version(profile))
        if scored_ids is not None and profile and doc.get("filter_status") != "excluded":
            scored_ids.append(doc_id)
        if existing is None:
            stats["new"] += 1
            if created_ids is not None:
                created_ids.append(doc_id)
        elif not known:
            stats["merged"] += 1     # 다른 출처에서 이미 본 공고 → 하나로 묶음(새 알림 없음)
        else:
            stats["updated"] += 1
        pending[doc_id] = doc
        if doc.get("company_norm") and doc["company_norm"] in by_company:
            by_company[doc["company_norm"]][doc_id] = doc
        index[p.source_id] = [doc_id, h]
    if pending:
        store.put_postings(pending)
    store.save_index(source.name, index)

    state.update({"last_success": started, "last_error": None, "consecutive_failures": 0,
                  "last_count": result.raw_count})
    store.put_state(source.name, state)
    return stats


def _merge(existing: dict | None, p: Posting, h: str, seen_at: str) -> dict:
    doc = _merge_inner(existing, p, h, seen_at)
    doc["company_norm"] = dedup.norm_company(doc.get("company"))
    return dedup.apply_primary(doc)


def _merge_inner(existing: dict | None, p: Posting, h: str, seen_at: str) -> dict:
    # posted: 그 사이트에 올라온 날(원출처를 모를 때 '가장 먼저 올라온 곳'을 고르는 데 씀)
    ref = {"source": p.source, "source_id": p.source_id, "url": p.url, "last_seen": seen_at,
           "posted": p.posted_date or (p.site_updated or "")[:10] or None}
    if existing is None:
        doc = p.to_dict()
        doc.update({
            "owner": f"{p.source}:{p.source_id}",   # 제목·마감일 등 본문 칸을 채운 출처
            "sources": [dict(ref, first_seen=seen_at)],
            "first_seen": seen_at, "last_seen": seen_at, "content_hash": h,
            "changes": [],
            # 1차 통과한 새 공고만 알림 대기. 점수(규칙·AI)를 붙인 뒤 notify.send_live 가 보낸다.
            "notify_state": "pending" if p.filter_status == "candidate" else "not_sent",
        })
        return doc

    doc = dict(existing)
    sources = [s for s in doc.get("sources", []) if not (s["source"] == p.source and s["source_id"] == p.source_id)]
    prev = next((s for s in doc.get("sources", []) if s["source"] == p.source and s["source_id"] == p.source_id), None)
    sources.append(dict(ref, first_seen=(prev or {}).get("first_seen", seen_at)))
    doc["sources"] = sources
    doc["last_seen"] = seen_at
    first = (existing.get("sources") or [{}])[0]
    owner = existing.get("owner") or f"{first.get('source')}:{first.get('source_id')}"
    if (prev is not None and owner == f"{p.source}:{p.source_id}") or not doc.get("site_updated"):
        for k in _SITE_TIME:
            doc[k] = getattr(p, k)

    # 본문을 채운 출처에서 내용이 바뀐 경우 변경 이력 기록(묶인 다른 사이트의 표기 차이는 무시)
    if prev is not None and owner == f"{p.source}:{p.source_id}":
        # 링크(url)는 출처별 목록에 따로 있고, 대표 링크는 원출처 규칙으로 다시 고르므로 여기서는 비교하지 않음
        changed = {k: [existing.get(k), getattr(p, k)] for k in _WATCHED
                   if k != "url" and existing.get(k) != getattr(p, k)}
        if changed:
            doc.setdefault("changes", []).append({"at": seen_at, "fields": changed})
            doc["changes"] = doc["changes"][-10:]
            for k, (_, new) in changed.items():
                doc[k] = new
            # 필터 결과도 새 내용 기준으로 갱신
            for k in ("filter_status", "filter_reason", "region_status", "matched_region", "matched_keywords",
                      "is_unified_recruit"):
                doc[k] = getattr(p, k)
    elif prev is None:
        # 다른 출처의 같은 공고: 비어 있던 칸만 채운다(있는 값은 덮어쓰지 않음)
        for k, v in p.to_dict().items():
            if doc.get(k) in (None, "", []) and v not in (None, "", []):
                doc[k] = v
        # 새로 묶인 사이트 쪽 정보로 1차 통과가 된다면(예: 근무지가 이쪽에만 적힘) 더 좋은 판정을 따른다
        rank = {"candidate": 0, "needs_review": 1, "excluded": 2}
        if rank.get(p.filter_status, 9) < rank.get(existing.get("filter_status"), 9):
            for k in ("filter_status", "filter_reason", "region_status", "matched_region", "matched_keywords"):
                doc[k] = getattr(p, k)
    doc["content_hash"] = h
    return doc


DEDUP_VERSION = 2


def _absorb(a: dict, b: dict) -> None:
    """이미 따로 저장된 같은 공고 b 를 a 에 합친다(a 가 남음)."""
    have = {(s.get("source"), s.get("source_id")) for s in a.get("sources", [])}
    a["sources"] = a.get("sources", []) + [s for s in b.get("sources", []) if (s.get("source"), s.get("source_id")) not in have]
    for k, v in b.items():
        if k in ("sources", "changes", "fit", "fit_score", "notify_state", "owner") or k.startswith("ai"):
            continue
        if a.get(k) in (None, "", []) and v not in (None, "", []):
            a[k] = v
    rank = {"candidate": 0, "needs_review": 1, "excluded": 2}
    if rank.get(b.get("filter_status"), 9) < rank.get(a.get("filter_status"), 9):
        for k in ("filter_status", "filter_reason", "region_status", "matched_region", "matched_keywords"):
            a[k] = b.get(k)
        if b.get("fit"):
            a["fit"], a["fit_score"] = b.get("fit"), b.get("fit_score")
    a["first_seen"] = min(filter(None, [a.get("first_seen"), b.get("first_seen")]), default=a.get("first_seen"))


def tidy_duplicates(store: Store) -> dict | None:
    """한 번만: 예전 기준으로 따로 저장된 같은 공고를 하나로 합치고, 회사 이름 칸·원출처 링크를 채운다.

    합쳐진 쪽은 지우지 않고 filter_status='merged', merged_into=남은 공고ID 로 표시만 한다(앱에서 안 보임).
    찜·관심없음·삭제 표시는 남은 공고로 옮긴다.
    """
    if store.get_meta("dedup").get("v") == DEDUP_VERSION:
        return None
    docs = store.all_postings()
    changed: dict[str, dict] = {}
    for doc_id, d in docs.items():
        before = (d.get("company_norm"), d.get("url"), d.get("primary_source"), d.get("owner"))
        d["company_norm"] = dedup.norm_company(d.get("company"))
        if not d.get("owner") and d.get("sources"):
            f = d["sources"][0]
            d["owner"] = f"{f.get('source')}:{f.get('source_id')}"
            f.setdefault("posted", d.get("posted_date") or (d.get("site_updated") or "")[:10] or None)
        dedup.apply_primary(d)
        if before != (d.get("company_norm"), d.get("url"), d.get("primary_source"), d.get("owner")):
            changed[doc_id] = d

    groups: dict[str, list[str]] = {}
    for doc_id, d in docs.items():
        if d.get("company_norm") and d.get("filter_status") != "merged":
            groups.setdefault(d["company_norm"], []).append(doc_id)
    moved: dict[str, str] = {}
    for ids in groups.values():
        if len(ids) < 2:
            continue
        ids.sort(key=lambda i: str(docs[i].get("first_seen") or ""))
        kept: list[str] = []
        for b in ids:
            a = next((k for k in kept if dedup.docs_same(docs[k], docs[b])), None)
            if a is None:
                kept.append(b)
                continue
            _absorb(docs[a], docs[b])
            dedup.apply_primary(docs[a])
            docs[b].update({"filter_status": "merged", "merged_into": a})
            changed[a], changed[b] = docs[a], docs[b]
            moved[b] = a

    if moved:
        # 출처별 색인이 남은 공고를 가리키게 → 다음 수집부터 그 공고에 합쳐짐
        idx_cache: dict[str, dict] = {}
        for b, a in moved.items():
            for s in docs[b].get("sources", []):
                src = s.get("source")
                if src not in idx_cache:
                    idx_cache[src] = store.load_index(src)
                for sid, v in idx_cache[src].items():
                    if v and v[0] == b:
                        v[0] = a
        for src, idx in idx_cache.items():
            store.save_index(src, idx)
        for uid, items in store.get_marks().items():
            add = {moved[b]: m for b, m in items.items() if b in moved and moved[b] not in items}
            if add:
                store.put_marks(uid, add)
    if changed:
        store.put_postings(changed)
    info = {"v": DEDUP_VERSION, "at": now_iso(), "merged": len(moved), "updated": len(changed)}
    store.put_meta("dedup", info)
    return info


REGION_VERSION = 3


def tidy_regions(store: Store) -> int | None:
    """한 번만: 진주·사천만 남기기로 바꾸기 전에 들어온 인접 지역 공고를 제외 처리(지우지는 않음)."""
    from . import config
    if store.get_meta("region").get("v") == REGION_VERSION:
        return None
    keep = set(config.enabled_optional_regions())
    changed = {}
    for doc_id, d in store.all_postings().items():
        if (d.get("filter_status") == "needs_review" and d.get("is_unified_recruit")
                and d.get("region_status") == "core"):
            # 진주·사천 공공기관 통합공채는 새 공고에 보이게(v3)
            d.update({"filter_status": "candidate",
                      "filter_reason": f"{d.get('matched_region')} 공공기관 통합공채: 첨부(모집표)에서 전기 직렬 확인 필요"})
            changed[doc_id] = d
            continue
        if d.get("region_status") == "adjacent" and d.get("matched_region") not in keep:
            d.update({"region_status": "out", "filter_status": "excluded",
                      "filter_reason": f"근무지가 대상 지역 아님({d.get('matched_region') or '인접 지역'} — 진주·사천만 수집)"})
            changed[doc_id] = d
    if changed:
        store.put_postings(changed)
    store.put_meta("region", {"v": REGION_VERSION, "at": now_iso(), "excluded": len(changed)})
    return len(changed)


def run_all(store: Store, sources: list[Source], force: bool = False) -> dict:
    owner = f"run-{now_iso()}"
    if not store.acquire_lock(owner):
        return {"status": "locked", "message": "다른 수집이 실행 중이라 이번 차례는 건너뜀"}
    try:
        started = now_iso()
        per_source = []
        scored_ids: list[str] = []
        created_ids: list[str] = []
        try:
            profile = store.get_profile()
        except Exception as e:  # 내 정보를 못 읽어도 수집은 계속
            print(f"[score] 내 정보 읽기 실패: {type(e).__name__}", flush=True)
            profile = None
        try:
            tidy = tidy_duplicates(store)
            if tidy:
                print(f"[dedup] 예전 중복 공고 정리: 합침 {tidy['merged']}건 · 고친 문서 {tidy['updated']}건", flush=True)
        except Exception as e:  # 정리에 실패해도 수집은 계속(다음 실행에서 다시 시도)
            print(f"[dedup] 정리 실패: {mask(f'{type(e).__name__}: {e}')[:200]}", flush=True)
        try:
            n = tidy_regions(store)
            if n is not None:
                print(f"[region] 진주·사천 외 지역 공고 {n}건 제외 처리", flush=True)
        except Exception as e:
            print(f"[region] 정리 실패: {mask(f'{type(e).__name__}: {e}')[:200]}", flush=True)
        for s in sources:
            try:
                t0 = datetime.now(KST)
                st = process_source(store, s, force, profile, scored_ids, created_ids)
                per_source.append(st)
                print(f"[{s.name}] {st.get('status')} 받음 {st.get('fetched', 0)} · 새 {st.get('new', 0)} · "
                      f"변경 {st.get('updated', 0)} · 묶음 {st.get('merged', 0)} · "
                      f"{(datetime.now(KST) - t0).seconds}초 {st.get('message', '')}", flush=True)
            except Exception as e:  # 저장 단계 오류도 다른 출처에 영향 없게
                per_source.append({"source": s.name, "status": "error", "message": mask(f"{type(e).__name__}: {e}")[:500]})
        rescored = 0
        try:
            rescored = rescore_if_profile_changed(store, profile, scored_ids)
            if rescored:
                print(f"[score] 내 정보가 바뀌어 공고 {rescored}건 적합도 다시 계산", flush=True)
        except Exception as e:
            print(f"[score] 다시 계산 실패: {mask(f'{type(e).__name__}: {e}')[:200]}", flush=True)
        try:
            ai = ai_pass(store, profile, scored_ids)
            if ai["status"] != "off":
                print(f"[ai] 제미나이 판단 {ai['reviewed']}건 · 남은 {ai['queued']}건 · {ai['status']}", flush=True)
        except Exception as e:
            ai = {"status": "error", "message": mask(f"{type(e).__name__}: {e}")[:200]}
            print(f"[ai] 실패: {ai['message']}", flush=True)
        notified = {"status": "nothing"}
        if created_ids:
            try:
                from .notify import send_live
                notified = send_live(store, store.get_postings(created_ids))
                print(f"[notify] 새 공고 알림 {notified.get('sent', 0)}건 · 생략 {notified.get('held', 0)}건 · "
                      f"{notified['status']}", flush=True)
            except Exception as e:
                notified = {"status": "error", "message": mask(f"{type(e).__name__}: {e}")[:200]}
                print(f"[notify] 실패: {notified['message']}", flush=True)
        log = {"started": started, "finished": now_iso(), "sources": per_source, "rescored": rescored, "ai": ai,
               "notify": notified}
        store.add_run_log(log)
        return log
    finally:
        store.release_lock(owner)

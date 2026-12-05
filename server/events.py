"""이용 기록 (2026-12-04)

이용자 화면이 곡 고르기 · 재생 · 다른 앱에서 듣기 같은 동작을 모아 POST /api/events 로 보낸다.
navigator.sendBeacon 으로 text/plain 본문을 보내므로 CORS 사전 확인 없이 들어온다. 응답 본문은 쓰지 않는다.

개인을 알아볼 수 있는 값은 받지도 두지도 않는다: IP · 브라우저 정보 · 쿠키 없음.
sid 는 이용자 화면이 탭마다 새로 만드는 임의 값(방문 한 번을 묶는 용도).
엉뚱한 값이 쌓이지 않게: 허용한 주소(Origin)에서 온 것만, 정해진 종류 · 값만, 한 번에 30개까지, 탭 하나당 시간당 400개까지.
"""
from __future__ import annotations

import json
import re
import threading
import time

from fastapi import APIRouter, Depends, HTTPException, Request, Response

from server.app import ALLOW_ORIGINS, Actor, need_actor, tx

router = APIRouter()

KINDS = {"visit", "select", "play", "listen_open", "listen"}
VIA = {"map", "label", "near", "search", "list", "mood", "url", "chain", "other"}
SVC = {"melon", "genie", "bugs", "flo", "ytmusic", "spotify", "apple"}
DEV = {"m", "d"}
SID = re.compile(r"^[a-z0-9]{12,40}$")
MAX_BODY = 8000
MAX_EV = 30
PER_SID_HOUR = 400

_lock = threading.Lock()
_count: dict[str, list] = {}           # sid → [창 시작 시각, 개수]
_live = {"at": 0.0, "id": None, "ids": set()}


def _live_ids():
    """지금 공개 중인 판 번호와 곡 번호들(1분 동안 기억)"""
    if time.time() - _live["at"] < 60:
        return _live["id"], _live["ids"]
    with tx() as c:
        r = c.execute("""SELECT s.id, s.data FROM sm.publish_log l JOIN sm.snapshots s ON s.id = l.snapshot_id
                         ORDER BY l.id DESC LIMIT 1""").fetchone()
    _live.update(at=time.time(), id=r["id"] if r else None, ids={x["id"] for x in r["data"]["songs"]} if r else set())
    return _live["id"], _live["ids"]


def _allow(sid: str, n: int) -> bool:
    now = time.time()
    with _lock:
        if len(_count) > 20000:
            for k in [k for k, v in _count.items() if now - v[0] > 3600]:
                _count.pop(k, None)
        w = _count.get(sid)
        if not w or now - w[0] > 3600:
            w = _count[sid] = [now, 0]
        if w[1] + n > PER_SID_HOUR:
            return False
        w[1] += n
        return True


@router.post("/api/events", status_code=204)
async def collect(request: Request):
    if request.headers.get("origin") not in ALLOW_ORIGINS:
        return Response(status_code=204)          # 다른 곳에서 온 것은 조용히 버림
    raw = await request.body()
    if len(raw) > MAX_BODY:
        return Response(status_code=204)
    try:
        d = json.loads(raw)
        sid, dev, evs = d["sid"], d.get("dev"), d["ev"]
    except (ValueError, KeyError, TypeError):
        return Response(status_code=204)
    if not isinstance(sid, str) or not SID.match(sid) or not isinstance(evs, list) or not evs:
        return Response(status_code=204)
    evs = evs[:MAX_EV]
    if not _allow(sid, len(evs)):
        return Response(status_code=204)
    snap, ids = _live_ids()
    rows = []
    for e in evs:
        if not isinstance(e, dict) or e.get("k") not in KINDS:
            continue
        song = e.get("s")
        song = song if isinstance(song, int) and song in ids else None
        via = e.get("v") if e.get("v") in VIA else None
        svc = e.get("svc") if e.get("svc") in SVC else None
        rows.append((sid, e["k"], song, via, svc, dev if dev in DEV else None, snap))
    if rows:
        with tx() as c:
            with c.cursor() as cur:
                cur.executemany("""INSERT INTO sm.events (sid, kind, song_id, via, svc, dev, snapshot_id)
                                   VALUES (%s, %s, %s, %s, %s, %s, %s)""", rows)
    return Response(status_code=204)


# ── 관리자: 통계 ─────────────────────────────────────

@router.get("/api/admin/stats")
def stats(days: int = 7, a: Actor = Depends(need_actor)):
    if days not in (1, 7, 30, 90):
        raise HTTPException(422, "기간은 1 · 7 · 30 · 90일 중에서 고릅니다.")
    since = f"now() - interval '{days} days'"
    # 합계 식: 이번 기간과 바로 앞 같은 길이 기간(비교용)에 같이 씀. visits_* 는 그 동작을 한 번이라도 한 방문 수(깔때기)
    TOT = """count(DISTINCT sid) FILTER (WHERE kind = 'visit') AS visits,
             count(*) FILTER (WHERE kind = 'select') AS selects,
             count(*) FILTER (WHERE kind = 'play') AS plays,
             count(*) FILTER (WHERE kind = 'listen_open') AS listen_opens,
             count(*) FILTER (WHERE kind = 'listen') AS listens,
             count(DISTINCT sid) FILTER (WHERE kind = 'select') AS visits_selecting,
             count(DISTINCT sid) FILTER (WHERE kind = 'play') AS visits_playing,
             count(DISTINCT sid) FILTER (WHERE kind = 'listen') AS visits_listening"""
    with tx() as c:
        total = c.execute(f"SELECT {TOT} FROM sm.events WHERE at >= {since}").fetchone()
        prev = c.execute(f"""SELECT {TOT} FROM sm.events
                             WHERE at >= now() - interval '{2 * days} days' AND at < {since}""").fetchone()
        hourly = c.execute(f"""SELECT extract(hour FROM at AT TIME ZONE 'Asia/Seoul')::int AS h, count(DISTINCT sid) AS n
                               FROM sm.events WHERE at >= {since} AND kind = 'visit' GROUP BY 1 ORDER BY 1""").fetchall()
        daily = c.execute(f"""SELECT to_char(date_trunc('day', at AT TIME ZONE 'Asia/Seoul'), 'YYYY-MM-DD') AS day,
                                     count(DISTINCT sid) FILTER (WHERE kind = 'visit') AS visits,
                                     count(*) FILTER (WHERE kind = 'select') AS selects,
                                     count(*) FILTER (WHERE kind = 'play') AS plays,
                                     count(*) FILTER (WHERE kind = 'listen') AS listens
                              FROM sm.events WHERE at >= {since} GROUP BY 1 ORDER BY 1""").fetchall()
        dev = c.execute(f"""SELECT coalesce(dev, '?') AS dev, count(DISTINCT sid) AS n FROM sm.events
                            WHERE at >= {since} AND kind = 'visit' GROUP BY 1 ORDER BY 2 DESC""").fetchall()
        via = c.execute(f"""SELECT coalesce(via, 'other') AS via, count(*) AS n FROM sm.events
                            WHERE at >= {since} AND kind = 'select' GROUP BY 1 ORDER BY 2 DESC""").fetchall()
        svc = c.execute(f"""SELECT svc, count(*) AS n FROM sm.events
                            WHERE at >= {since} AND kind = 'listen' AND svc IS NOT NULL GROUP BY 1 ORDER BY 2 DESC""").fetchall()
        top = c.execute(f"""SELECT song_id, count(*) FILTER (WHERE kind = 'select') AS selects,
                                   count(*) FILTER (WHERE kind = 'play') AS plays,
                                   count(*) FILTER (WHERE kind = 'listen') AS listens
                            FROM sm.events WHERE at >= {since} AND song_id IS NOT NULL
                            GROUP BY 1 ORDER BY 2 DESC, 3 DESC LIMIT 30""").fetchall()
    return {"days": days, "total": total, "prev": prev, "hourly": hourly, "daily": daily, "dev": dev, "via": via, "svc": svc, "top": top}

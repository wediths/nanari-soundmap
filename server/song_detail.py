"""곡 상세 (2026-12-05): 한 곡에 관한 것을 한 번에

관리자 '곡' 탭의 곡 상세 화면이 쓴다. 따로 흩어져 있던 것(공개 중인 지도에서의 결과, 하이라이트, 태그,
데이터 상태, 계산 재료, 이용 수치)을 모아 돌려준다. 읽기만 한다.

  GET /api/admin/songs/{id}/detail
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException

from server.app import Actor, need_actor, tx
from server.engine import size_level
from server.materials import setlist_source

router = APIRouter(prefix="/api/admin")


@router.get("/songs/{sid}/detail")
def detail(sid: int, a: Actor = Depends(need_actor)):
    with tx() as c:
        ms = c.execute("SELECT song_id, kind, seq, included, note FROM sm.map_songs WHERE song_id = %s", (sid,)).fetchone()
        if not ms:
            raise HTTPException(404, "지도 곡 목록에 없는 곡입니다.")
        have = {}
        for t, col in (("song_sound", "uploaded_at"), ("song_lyrics", "uploaded_at"), ("song_lyrics_v2", "uploaded_at"),
                       ("song_tags", "uploaded_at"), ("song_descs", "uploaded_at"), ("highlights", "updated_at")):
            r = c.execute(f"SELECT {col} AS at FROM sm.{t} WHERE song_id = %s", (sid,)).fetchone()
            have[t] = r["at"] if r else None
        hl = c.execute("SELECT type, source, video, start_s, end_s, updated_by, updated_at FROM sm.highlights WHERE song_id = %s", (sid,)).fetchone()
        tg = c.execute("SELECT tags_full, reason_full, tags_short, reason_short, model, uploaded_at FROM sm.song_tags WHERE song_id = %s", (sid,)).fetchone()
        ds = c.execute("SELECT lyric_desc, model, uploaded_at FROM sm.song_descs WHERE song_id = %s", (sid,)).fetchone()

        # 공개 중인 판에서의 이 곡
        cur = c.execute("SELECT snapshot_id FROM sm.publish_log ORDER BY id DESC LIMIT 1").fetchone()
        live = None
        if cur:
            d = c.execute("SELECT data FROM sm.snapshots WHERE id = %s", (cur["snapshot_id"],)).fetchone()["data"]
            cl = {x["id"]: {"name": x["name"], "color": x["color"]} for x in d["clusters"]}
            s = next((x for x in d["songs"] if x["id"] == sid), None)
            if s:
                hl_live = {"type": hl["type"], "video": hl["video"], "start": hl["start_s"], "end": hl["end_s"]} if hl else None
                live = {"snapshot_id": cur["snapshot_id"], "label": d["version"].get("label"),
                        "cluster": s["cluster"], "mix": s.get("mix"), "edge": s.get("edge"), "energy": s.get("energy"), "size": s.get("size"),
                        "near": s.get("near") or [], "tags": s.get("tags") or [], "tags_short": s.get("tags_short") or [], "lyric_desc": s.get("lyric_desc") or "", "highlight": s.get("highlight"),
                        "near_of": [x["id"] for x in d["songs"] if sid in (x.get("near") or [])],
                        "pending": {"highlight": hl_live is not None and s.get("highlight") != hl_live,
                                    "tags": tg is not None and ((s.get("tags") or []) != tg["tags_full"] or s.get("tags_short") != tg["tags_short"]),
                                    "desc": ds is not None and s.get("lyric_desc") != ds["lyric_desc"]},
                        "clusters": cl}
            else:
                live = {"snapshot_id": cur["snapshot_id"], "label": d["version"].get("label"), "missing": True}

        # 계산 재료: 반영 공연 수(공연 단위) · 팬 시리즈
        src = setlist_source(c)
        n_shows = c.execute("SELECT count(DISTINCT show_no) AS n FROM sm.setlist_sections WHERE source = %s AND %s = ANY(song_ids)",
                            (src, sid)).fetchone()["n"] if src else 0
        fg = c.execute("SELECT id, name, active FROM sm.fan_groups WHERE %s = ANY(song_ids) ORDER BY id", (sid,)).fetchall()

        # 이용(최근 30일): 이 곡과 전체 곡 중 순위(고르기 기준)
        us = c.execute("""SELECT count(*) FILTER (WHERE kind = 'select') AS selects, count(*) FILTER (WHERE kind = 'play') AS plays,
                                 count(*) FILTER (WHERE kind = 'listen_open') AS listen_opens
                          FROM sm.events WHERE song_id = %s AND at > now() - interval '30 days'""", (sid,)).fetchone()
        rank = c.execute("""SELECT 1 + count(*) AS r FROM (SELECT song_id FROM sm.events WHERE kind = 'select' AND at > now() - interval '30 days'
                            GROUP BY song_id HAVING count(*) > %s) t""", (us["selects"],)).fetchone()["r"] if us["selects"] else None
    return {"song": ms, "have": have, "highlight": hl, "tags": tg, "desc": ds, "live": live,
            "shows": {"n": n_shows, "size": size_level(n_shows), "source": src}, "fan_groups": fg,
            "usage": {**us, "rank": rank, "days": 30}}

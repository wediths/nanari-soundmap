"""곡 패널 태그 (2026-12-05)

분석가 PoC(음악 큐레이션 프리뷰/poc_keyword/tags.py)가 곡마다 만든 태그를 sm.song_tags 에 둔다.
긴 버전은 공개 판 songs[].tags 에 쓰고(가사 계산 방식 v1/v2 와 상관없이), 짧은 버전은 저장만 한다.
지도 계산에는 쓰지 않는다. 맥에서 pipeline/upload_tags.py 가 올린다(관리자 '맥 연결 키').

  GET  /api/admin/tags                 지도 곡마다 태그(긴 · 짧은 버전) · 없는 곡
  POST /api/admin/songs/{id}/tags      한 곡 올리기(있으면 바꿈)
  GET  /api/admin/lyric-desc           가사 해설 있는 곡 · 없는 곡
  POST /api/admin/songs/{id}/lyric-desc  가사 해설 한 곡 올리기(있으면 바꿈). 공개 판 songs[].lyric_desc
  GET  /api/admin/tags/pending         공개 중인 판과 태그가 다른 곡
  POST /api/admin/publish-tags         공개 중인 판에 태그만 바꿔 넣은 새 판을 만들고 바로 공개(세션만)
  GET  /api/admin/pending              반영 대기: 하이라이트 · 태그가 공개 중인 판과 다른 곡
  POST /api/admin/publish-pending      반영 대기를 한 판으로 같이 반영하고 바로 공개(세션만)

공개 (로그인 없이 읽기, 2026-12-07 — 다른 서비스 화면용):
  GET  /api/song-tags                  지도 곡마다 태그 긴 · 짧은 버전과 가사 해설
  GET  /api/song-tags?ids=248,249      고른 곡만
  값은 공개 중인 판(/api/map 과 같은 판)에서 읽는다(2026-12-07 바꿈). 태그 · 해설을 고쳐 올려도 관리자 '공개' 탭에서
  '사이트에 반영'을 누르기 전에는 여기에 나오지 않는다. 지도에 들어가기 전인 새 곡도 나오지 않는다.
"""
from __future__ import annotations

import json

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field

from server.app import Actor, need_actor, need_session, sha256, tx
from server.materials import song_descs, song_tags, song_tags_short

router = APIRouter(prefix="/api/admin")
public_router = APIRouter()
MAX_TAG = 20        # 태그 하나 글자 수 상한(지금 긴 버전 최대 13)


class TagSet(BaseModel):
    tags: list[str] = Field(min_length=1, max_length=3)
    reason: str = Field(default="", max_length=1000)


class TagsIn(BaseModel):
    full: TagSet
    short: TagSet
    model: str = Field(min_length=1, max_length=200)



@public_router.get("/api/song-tags")
def public_song_tags(response: Response, ids: str | None = Query(default=None, max_length=2000)):
    want = None
    if ids:
        try:
            want = sorted({int(x) for x in ids.split(",") if x.strip()})
        except ValueError:
            raise HTTPException(422, "ids 는 곡 번호를 쉼표로 이은 값입니다 (예: 248,249)")
        if len(want) > 500:
            raise HTTPException(422, "ids 는 한 번에 500곡까지입니다")
    with tx() as c:
        cur = c.execute("SELECT snapshot_id FROM sm.publish_log ORDER BY id DESC LIMIT 1").fetchone()
        if not cur:
            raise HTTPException(404, "아직 공개한 버전이 없습니다.")
        d = c.execute("SELECT data FROM sm.snapshots WHERE id = %s", (cur["snapshot_id"],)).fetchone()["data"]
    w = set(want) if want is not None else None
    rows = sorted((s for s in d["songs"] if s.get("tags") and (w is None or s["id"] in w)), key=lambda s: s["id"])
    response.headers["Cache-Control"] = "public, max-age=60, stale-while-revalidate=600"
    return {"version": d["version"].get("label"),
            "songs": [{"song_id": s["id"], "tags": s["tags"], "tags_short": s.get("tags_short"), "lyric_desc": s.get("lyric_desc")} for s in rows]}


@router.get("/tags")
def list_tags(a: Actor = Depends(need_actor)):
    with tx() as c:
        rows = c.execute("""SELECT m.song_id, t.tags_full, t.tags_short, t.reason_full, t.model, t.uploaded_at
                            FROM sm.map_songs m LEFT JOIN sm.song_tags t USING (song_id) WHERE m.included ORDER BY m.seq""").fetchall()
    return {"songs": len(rows), "ids": [r["song_id"] for r in rows], "ready": sum(1 for r in rows if r["tags_full"] is not None),
            "missing": [r["song_id"] for r in rows if r["tags_full"] is None], "tags": [r for r in rows if r["tags_full"] is not None]}


@router.post("/songs/{sid}/tags")
def put_tags(sid: int, body: TagsIn, a: Actor = Depends(need_actor)):
    for name, ts in (("긴 버전", body.full), ("짧은 버전", body.short)):
        t = [x.strip() for x in ts.tags]
        if any(not x or len(x) > MAX_TAG for x in t) or len(set(t)) != len(t):
            raise HTTPException(422, f"{name}: 태그는 1~{MAX_TAG}글자, 서로 달라야 합니다 {ts.tags}")
        ts.tags = t
    with tx() as c:
        _allowed(c, sid)
        c.execute("""INSERT INTO sm.song_tags (song_id, tags_full, reason_full, tags_short, reason_short, model, uploaded_by)
                     VALUES (%s, %s, %s, %s, %s, %s, %s)
                     ON CONFLICT (song_id) DO UPDATE SET tags_full = EXCLUDED.tags_full, reason_full = EXCLUDED.reason_full,
                       tags_short = EXCLUDED.tags_short, reason_short = EXCLUDED.reason_short, model = EXCLUDED.model,
                       uploaded_by = EXCLUDED.uploaded_by, uploaded_at = now()""",
                  (sid, Jsonb(body.full.tags), body.full.reason, Jsonb(body.short.tags), body.short.reason, body.model, a.label))
    return {"ok": True}


def _allowed(c, sid: int):
    """지도 곡 목록에 있는 곡, 또는 아직 넣기 전인 추가 후보(add_song.py 가 소리 · 가사와 함께 올림)"""
    if c.execute("SELECT 1 FROM sm.map_songs WHERE song_id = %s", (sid,)).fetchone():
        return
    from server.newsongs import _candidate   # 후보가 아니면 404 · 409
    _candidate(sid)


class DescIn(BaseModel):
    lyric_desc: str = Field(min_length=1, max_length=300)
    model: str = Field(min_length=1, max_length=200)


@router.get("/lyric-desc")
def list_descs(a: Actor = Depends(need_actor)):
    with tx() as c:
        rows = c.execute("""SELECT m.song_id, d.song_id IS NOT NULL AS has FROM sm.map_songs m
                            LEFT JOIN sm.song_descs d USING (song_id) WHERE m.included ORDER BY m.seq""").fetchall()
    return {"songs": len(rows), "ids": [r["song_id"] for r in rows], "ready": sum(1 for r in rows if r["has"]),
            "missing": [r["song_id"] for r in rows if not r["has"]]}


@router.post("/songs/{sid}/lyric-desc")
def put_desc(sid: int, body: DescIn, a: Actor = Depends(need_actor)):
    t = " ".join(body.lyric_desc.split())
    if not t:
        raise HTTPException(422, "해설이 비었습니다.")
    with tx() as c:
        _allowed(c, sid)
        c.execute("""INSERT INTO sm.song_descs (song_id, lyric_desc, model, uploaded_by) VALUES (%s, %s, %s, %s)
                     ON CONFLICT (song_id) DO UPDATE SET lyric_desc = EXCLUDED.lyric_desc, model = EXCLUDED.model,
                       uploaded_by = EXCLUDED.uploaded_by, uploaded_at = now()""", (sid, t, body.model, a.label))
    return {"ok": True, "len": len(t)}


# ── 태그만 사이트에 반영 ─────────────────────────────
# 하이라이트만 반영(admin.publish-highlights)과 같은 방식: 공개 중인 판을 복사해 태그만 바꾸고 새 판으로 공개.
# 좌표 · 무드 · 비슷한 곡은 그대로. 새 태그가 있는 곡만 바꾼다(없는 곡은 공개 중인 태그를 그대로 둠).

def _diff(c, d=None):
    cur = c.execute("SELECT snapshot_id FROM sm.publish_log ORDER BY id DESC LIMIT 1").fetchone()
    if not cur:
        raise HTTPException(404, "아직 공개한 버전이 없습니다.")
    sid = cur["snapshot_id"]
    if d is None:
        d = c.execute("SELECT data FROM sm.snapshots WHERE id = %s", (sid,)).fetchone()["data"]
    tg = song_tags(c)
    sh = song_tags_short(c)
    changed = [s for s in d["songs"] if s["id"] in tg and (s.get("tags") != tg[s["id"]] or s.get("tags_short") != sh.get(s["id"]))]
    for s in changed:          # 반영할 때 같이 넣도록 짧은 버전을 붙여 둠(공개 판 사본에는 반영 때만 씀)
        s["_short"] = sh.get(s["id"])
    return sid, d, tg, changed


def _put_short(s):
    v = s.pop("_short", None)
    if v:
        s["tags_short"] = v
    else:
        s.pop("tags_short", None)


def _desc_diff(c, d):
    """해설이 저장한 값과 다른 곡(새로 생긴 곡 포함). 해설이 없는 곡은 건드리지 않음"""
    ds = song_descs(c)
    return ds, [s for s in d["songs"] if s["id"] in ds and s.get("lyric_desc") != ds[s["id"]]]


@router.get("/tags/pending")
def tags_pending(a: Actor = Depends(need_actor)):
    with tx() as c:
        sid, d, tg, changed = _diff(c)
    return {"live_id": sid, "changed": [{"song_id": s["id"], "title": s["title"], "before": s.get("tags") or [], "after": tg[s["id"]],
                                         "before_short": s.get("tags_short") or [], "after_short": s.get("_short") or []} for s in changed],
            "no_tags": [{"song_id": s["id"], "title": s["title"]} for s in d["songs"] if s["id"] not in tg]}


@router.post("/publish-tags")
def tags_apply(a: Actor = Depends(need_session)):
    from server.snapshot import check as check_snapshot
    with tx() as c:
        c.execute("LOCK TABLE sm.publish_log IN SHARE ROW EXCLUSIVE MODE")   # 동시에 두 번 눌러도 한 번만
        sid, d, tg, changed = _diff(c)
        ds, dch = _desc_diff(c, d)
        if not changed and not dch:
            return {"ok": True, "unchanged": True, "live_id": sid}
        for s in changed:
            s["tags"] = tg[s["id"]]
            _put_short(s)
        for s in dch:
            s["lyric_desc"] = ds[s["id"]]
        d["version"]["source"] = f"{d['version'].get('source', '')} · 버전 {sid}에 태그 {len(changed)}곡 · 해설 {len(dch)}곡 반영"
        d["version"]["tags_source"] = "sm.song_tags(긴 버전)"
        errs = check_snapshot(d)
        if errs:
            raise HTTPException(422, {"message": "공개본 형식이 맞지 않습니다.", "errors": errs})
        canon = json.dumps(d, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        note = f"버전 {sid}에 태그 {len(changed)}곡 · 해설 {len(dch)}곡만 반영"
        n = c.execute("""INSERT INTO sm.snapshots (label, note, schema, data, sha256, song_count, created_by)
                         VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id""",
                      (d["version"]["label"], note, d["schema"], Jsonb(d), sha256(canon), len(d["songs"]), a.label)).fetchone()
        c.execute("INSERT INTO sm.publish_log (snapshot_id, action, note, by_user) VALUES (%s, 'publish', %s, %s)",
                  (n["id"], note, a.label))
    print(f"[tags] 버전 {sid} → {n['id']} 태그 {len(changed)}곡 반영 · {a.label}", flush=True)
    return {"ok": True, "from": sid, "live_id": n["id"], "changed": len(changed), "descs": len(dch)}


# ── 반영 대기 한 번에 (2026-12-05) ───────────────────
# 관리자 '공개' 탭: 저장했지만 사이트에 아직 안 나간 하이라이트 · 태그를 한 판으로 같이 반영한다.

@router.get("/pending")
def pending(a: Actor = Depends(need_actor)):
    from server.admin import _hl_diff
    with tx() as c:
        sid, d, hl, hch = _hl_diff(c)
        _, _, tg, tch = _diff(c)
        ds, dch = _desc_diff(c, d)
    cur = {s["id"]: s for s in d["songs"]}
    return {"live_id": sid,
            "highlights": [{"song_id": s["id"], "title": s["title"], "before": cur[s["id"]].get("highlight"), "after": hl[s["id"]]} for s in hch],
            "tags": [{"song_id": s["id"], "title": s["title"], "before": s.get("tags") or [], "after": tg[s["id"]],
                      "before_short": s.get("tags_short") or [], "after_short": s.get("_short") or []} for s in tch],
            "descs": [{"song_id": s["id"], "title": s["title"], "before": s.get("lyric_desc") or "", "after": ds[s["id"]]} for s in dch]}


@router.post("/publish-pending")
def pending_apply(a: Actor = Depends(need_session)):
    from server.admin import _hl_diff
    from server.snapshot import check as check_snapshot
    with tx() as c:
        c.execute("LOCK TABLE sm.publish_log IN SHARE ROW EXCLUSIVE MODE")
        sid, d, hl, hch = _hl_diff(c)
        _, _, tg, tch = _diff(c, d)
        ds, dch = _desc_diff(c, d)
        if not hch and not tch and not dch:
            return {"ok": True, "unchanged": True, "live_id": sid}
        for s in hch:
            s["highlight"] = hl[s["id"]]
        for s in tch:
            s["tags"] = tg[s["id"]]
            _put_short(s)
        for s in dch:
            s["lyric_desc"] = ds[s["id"]]
        parts = [f"하이라이트 {len(hch)}곡"] * bool(hch) + [f"태그 {len(tch)}곡"] * bool(tch) + [f"해설 {len(dch)}곡"] * bool(dch)
        d["version"]["source"] = f"{d['version'].get('source', '')} · 버전 {sid}에 {' · '.join(parts)} 반영"
        if tch:
            d["version"]["tags_source"] = "sm.song_tags(긴 버전)"
        errs = check_snapshot(d)
        if errs:
            raise HTTPException(422, {"message": "공개본 형식이 맞지 않습니다.", "errors": errs})
        canon = json.dumps(d, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        note = f"버전 {sid}에 {' · '.join(parts)}만 반영"
        n = c.execute("""INSERT INTO sm.snapshots (label, note, schema, data, sha256, song_count, created_by)
                         VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id""",
                      (d["version"]["label"], note, d["schema"], Jsonb(d), sha256(canon), len(d["songs"]), a.label)).fetchone()
        c.execute("INSERT INTO sm.publish_log (snapshot_id, action, note, by_user) VALUES (%s, 'publish', %s, %s)",
                  (n["id"], note, a.label))
    print(f"[pending] 버전 {sid} → {n['id']} {' · '.join(parts)} 반영 · {a.label}", flush=True)
    return {"ok": True, "from": sid, "live_id": n["id"], "highlights": len(hch), "tags": len(tch), "descs": len(dch)}

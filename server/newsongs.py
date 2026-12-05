"""곡 추가 (2026-12-04)

새 곡을 지도에 넣는 순서
  1. 관리자 "곡 목록" 탭의 추가 후보: 음악 DB에 있는데 지도 곡 목록(sm.map_songs)에 없는 곡.
     지도 곡과 같은 앨범 주인(그룹 · 멤버)의 곡 중 원곡만(다른 판 · 반주 · 이미 지도에 있는 곡의 원곡은 뺌).
  2. 맥에서 pipeline/add_song.py <곡 번호>: 음악 보관함의 음원으로 소리 벡터를 만들고, 가사를 채점해 숫자만 올린다.
     (음원 · 가사 채점 도구는 맥에만 있음. 서버에는 결과 숫자만 온다.)
  3. 관리자 화면에서 하이라이트 입력 → "지도에 넣기"(세 가지가 다 있어야 함) → 지도 조정에서 계산 → 버전 공개.
  후보에 둘 필요가 없는 곡은 "후보에서 빼기": 지도 곡 목록에 넣지 않음(included=false)으로 기록한다.

  GET  /api/admin/candidates             추가 후보와 곡마다 준비된 재료
  GET  /api/admin/songs/{id}/lyrics-text  채점할 가사 줄(맥 명령이 읽음)
  POST /api/admin/songs/{id}/sound        소리 벡터 올리기(맥 명령)
  POST /api/admin/songs/{id}/lyrics       가사 채점 올리기(맥 명령)
  (태그 · 가사 해설도 맥 명령이 함께 만들어 song_tags 의 POST 로 올림. 지도에 넣는 조건은 아님)
  POST /api/admin/songs/{id}/add          지도 곡 목록에 넣기
  POST /api/admin/songs/{id}/skip         후보에서 빼기
  POST /api/admin/songs/{id}/unskip       뺀 곡을 다시 후보로(지도에 넣은 적 없는 곡만)
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field

from server import engine as E
from server import simdb
from server.app import Actor, need_actor, tx

router = APIRouter(prefix="/api/admin")

SKIP_TITLE = ("inst", "instrumental", "mr")


def _sim():
    if not simdb.configured():
        raise HTTPException(503, "음악 DB 연결 설정이 없습니다.")
    return simdb.connect()


def _candidates(sc, known: set[int]) -> list[dict]:
    """지도 곡 목록(넣은 곡 · 뺀 곡)에 없는 원곡. known: sm.map_songs 의 곡 번호 전부"""
    root = simdb.root_map(sc)
    known_roots = {root.get(s, s) for s in known}
    rows = sc.execute("""
        WITH own AS (SELECT DISTINCT o.group_id, o.artist_id FROM song s JOIN album_owner o USING (album_id)
                     WHERE s.song_id = ANY(%s))
        SELECT s.song_id, s.title, a.title AS album, a.album_type, a.release_date,
               EXISTS (SELECT 1 FROM album_owner o WHERE o.album_id = a.album_id AND o.group_id IS NOT NULL) AS is_group,
               EXISTS (SELECT 1 FROM lyrics l WHERE l.song_id = s.song_id) AS has_lyrics
        FROM song s JOIN album a USING (album_id)
        WHERE s.original_song_id IS NULL AND NOT (s.song_id = ANY(%s))
          AND a.release_date <= current_date
          AND EXISTS (SELECT 1 FROM album_owner o JOIN own w ON (o.group_id = w.group_id OR o.artist_id = w.artist_id)
                      WHERE o.album_id = a.album_id)
        ORDER BY a.release_date DESC, s.song_id""", (list(known), list(known))).fetchall()
    out = []
    for r in rows:
        t = r["title"].lower()
        if any(f"({k}" in t or f"{k}.)" in t for k in SKIP_TITLE):
            continue
        if root.get(r["song_id"], r["song_id"]) in known_roots:
            continue
        out.append({"song_id": r["song_id"], "title": r["title"], "album": r["album"], "album_type": r["album_type"],
                    "release_date": r["release_date"].isoformat(), "kind": "group" if r["is_group"] else "solo",
                    "has_lyrics": r["has_lyrics"]})
    return out


def _ready(c, ids: list[int]) -> dict[int, dict]:
    have = {}
    for t, k in (("song_sound", "sound"), ("song_lyrics", "lyrics"), ("highlights", "highlight")):
        for r in c.execute(f"SELECT song_id FROM sm.{t} WHERE song_id = ANY(%s)", (ids,)):
            have.setdefault(r["song_id"], {})[k] = True
    return {s: {k: have.get(s, {}).get(k, False) for k in ("sound", "lyrics", "highlight")} for s in ids}


def _known(c) -> set[int]:
    return {r["song_id"] for r in c.execute("SELECT song_id FROM sm.map_songs")}


def _candidate(sid: int) -> dict:
    """후보인 곡만(지도에 이미 있거나 후보가 아닌 곡은 404)"""
    with tx() as c:
        known = _known(c)
    if sid in known:
        raise HTTPException(409, "이미 지도 곡 목록에 있는 곡입니다.")
    with _sim() as sc:
        for r in _candidates(sc, known):
            if r["song_id"] == sid:
                return r
    raise HTTPException(404, "추가 후보가 아닌 곡입니다(다른 판 · 반주 · 지도에 없는 아티스트 등).")


@router.get("/candidates")
def candidates(a: Actor = Depends(need_actor)):
    with tx() as c:
        known = _known(c)
    with _sim() as sc:
        rows = _candidates(sc, known)
    with tx() as c:
        ready = _ready(c, [r["song_id"] for r in rows])
        ids = [r["song_id"] for r in rows]
        tg = {r["song_id"] for r in c.execute("SELECT song_id FROM sm.song_tags WHERE song_id = ANY(%s)", (ids,))}
        ds = {r["song_id"] for r in c.execute("SELECT song_id FROM sm.song_descs WHERE song_id = ANY(%s)", (ids,))}
        hl = {h["song_id"]: h for h in c.execute(
            "SELECT song_id, type, source, video, start_s, end_s FROM sm.highlights WHERE song_id = ANY(%s)",
            ([r["song_id"] for r in rows],))}
    for r in rows:
        r.update(ready[r["song_id"]], hl=hl.get(r["song_id"]), tags=r["song_id"] in tg, desc=r["song_id"] in ds)
    return {"candidates": rows}


@router.get("/songs/{sid}/lyrics-text")
def lyrics_text(sid: int, a: Actor = Depends(need_actor)):
    cand = _candidate(sid)
    with _sim() as sc:
        r = sc.execute("""
            WITH k AS (SELECT coalesce(isrc, 'x' || song_id) AS k FROM song WHERE song_id = %s)
            SELECT l.lyrics FROM lyrics l JOIN song s USING (song_id)
            WHERE coalesce(s.isrc, 'x' || s.song_id) = (SELECT k FROM k) ORDER BY length(l.lyrics) DESC LIMIT 1""", (sid,)).fetchone()
    if not r:
        raise HTTPException(404, "음악 DB에 이 곡의 가사가 없습니다.")
    lines = [x.strip() for x in r["lyrics"].splitlines() if x.strip()]
    return {"song_id": sid, "title": cand["title"], "album": cand["album"], "year": cand["release_date"][:4], "lines": lines}


class SoundIn(BaseModel):
    blocks: dict[str, list[float]]
    info: dict
    analyzer: str = Field(min_length=1, max_length=200)


@router.post("/songs/{sid}/sound")
def put_sound(sid: int, body: SoundIn, a: Actor = Depends(need_actor)):
    _candidate(sid)
    if set(body.blocks) != set(E.SOUND_BLOCKS):
        raise HTTPException(422, f"소리 블록은 {', '.join(E.SOUND_BLOCKS)} 여섯 개여야 합니다.")
    with tx() as c:
        ref = c.execute("SELECT blocks FROM sm.song_sound LIMIT 1").fetchone()
        if ref:
            bad = [k for k in E.SOUND_BLOCKS if len(body.blocks[k]) != len(ref["blocks"][k])]
            if bad:
                raise HTTPException(422, "기존 곡과 길이가 다른 블록: " + ", ".join(f"{k}({len(body.blocks[k])}≠{len(ref['blocks'][k])})" for k in bad))
        c.execute("""INSERT INTO sm.song_sound (song_id, blocks, info, analyzer, uploaded_by) VALUES (%s, %s, %s, %s, %s)
                     ON CONFLICT (song_id) DO UPDATE SET blocks = EXCLUDED.blocks, info = EXCLUDED.info, analyzer = EXCLUDED.analyzer,
                     uploaded_by = EXCLUDED.uploaded_by, uploaded_at = now()""",
                  (sid, Jsonb(body.blocks), Jsonb(body.info), body.analyzer, a.label))
    return {"ok": True}


class LyricsIn(BaseModel):
    parsed: dict
    lines: list[str]
    taxonomy: str = "v2"
    model: str = ""


@router.post("/songs/{sid}/lyrics")
def put_lyrics(sid: int, body: LyricsIn, a: Actor = Depends(need_actor)):
    _candidate(sid)
    miss = [k for k in E.LYRIC_DOMS if k not in body.parsed]
    if miss:
        raise HTTPException(422, "가사 채점에 빠진 영역: " + ", ".join(miss))
    with tx() as c:
        if not c.execute("SELECT 1 FROM sm.taxonomies WHERE version = %s", (body.taxonomy,)).fetchone():
            raise HTTPException(422, f"가사 분류 체계 {body.taxonomy} 가 없습니다.")
        c.execute("""INSERT INTO sm.song_lyrics (song_id, parsed, lines, taxonomy, model, uploaded_by) VALUES (%s, %s, %s, %s, %s, %s)
                     ON CONFLICT (song_id) DO UPDATE SET parsed = EXCLUDED.parsed, lines = EXCLUDED.lines, taxonomy = EXCLUDED.taxonomy,
                     model = EXCLUDED.model, uploaded_by = EXCLUDED.uploaded_by, uploaded_at = now()""",
                  (sid, Jsonb(body.parsed), Jsonb(body.lines), body.taxonomy, body.model, a.label))
    return {"ok": True}


@router.post("/songs/{sid}/add")
def add_song(sid: int, a: Actor = Depends(need_actor)):
    cand = _candidate(sid)
    with tx() as c:
        miss = [k for k, ok in _ready(c, [sid])[sid].items() if not ok]
        if miss:
            ko = {"sound": "소리 벡터", "lyrics": "가사 채점", "highlight": "하이라이트"}
            raise HTTPException(409, "아직 없는 재료: " + ", ".join(ko[k] for k in miss))
        seq = c.execute("SELECT coalesce(max(seq), 0) + 1 AS n FROM sm.map_songs").fetchone()["n"]
        c.execute("""INSERT INTO sm.map_songs (song_id, kind, seq, included, note, updated_by) VALUES (%s, %s, %s, true, '', %s)""",
                  (sid, cand["kind"], seq, a.label))
    return {"ok": True, "seq": seq}


class SkipIn(BaseModel):
    note: str = Field(min_length=1, max_length=100)


@router.post("/songs/{sid}/skip")
def skip_song(sid: int, body: SkipIn, a: Actor = Depends(need_actor)):
    cand = _candidate(sid)
    with tx() as c:
        seq = c.execute("SELECT coalesce(max(seq), 0) + 1 AS n FROM sm.map_songs").fetchone()["n"]
        c.execute("""INSERT INTO sm.map_songs (song_id, kind, seq, included, note, updated_by) VALUES (%s, %s, %s, false, %s, %s)""",
                  (sid, cand["kind"], seq, body.note.strip(), a.label))
    return {"ok": True}


@router.post("/songs/{sid}/unskip")
def unskip_song(sid: int, a: Actor = Depends(need_actor)):
    with tx() as c:
        r = c.execute("SELECT included FROM sm.map_songs WHERE song_id = %s", (sid,)).fetchone()
        if not r:
            raise HTTPException(404, "뺀 곡 목록에 없는 곡입니다.")
        if r["included"]:
            raise HTTPException(409, "지도에 들어 있는 곡입니다.")
        used = c.execute("""SELECT 1 FROM sm.snapshots WHERE data->'songs' @> %s LIMIT 1""",
                         (Jsonb([{"id": sid}]),)).fetchone()
        if used:
            raise HTTPException(409, "예전에 지도에 들어간 적이 있는 곡이라 여기서 되돌리지 않습니다.")
        c.execute("DELETE FROM sm.map_songs WHERE song_id = %s AND NOT included", (sid,))
    return {"ok": True}

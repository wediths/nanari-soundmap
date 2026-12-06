"""SOUND MAP DB(sm 스키마)에서 지도 계산 재료를 읽어 engine.Materials 로 만든다."""
from __future__ import annotations

import os

import numpy as np
import psycopg
from psycopg.rows import tuple_row

from . import engine as E


def connect():
    return psycopg.connect(host=os.environ.get("POSTGRES_HOST", "soundmap-db"), port=os.environ.get("POSTGRES_PORT", "5432"),
                           dbname=os.environ.get("POSTGRES_DB", "soundmap"), user=os.environ.get("POSTGRES_USER", "soundmap"),
                           password=os.environ["POSTGRES_PASSWORD"], connect_timeout=5)


def status(c) -> dict:
    """곡 재료 상태: 지도에 올릴 곡마다 무엇이 빠졌는지"""
    rows = c.cursor(row_factory=tuple_row).execute("""
        SELECT m.song_id, m.seq, s.song_id IS NOT NULL, l.song_id IS NOT NULL, h.song_id IS NOT NULL
        FROM sm.map_songs m
        LEFT JOIN sm.song_sound s USING (song_id) LEFT JOIN sm.song_lyrics l USING (song_id) LEFT JOIN sm.highlights h USING (song_id)
        WHERE m.included ORDER BY m.seq""").fetchall()
    missing = {r[0]: [k for k, ok in (("sound", r[2]), ("lyrics", r[3]), ("highlight", r[4])) if not ok] for r in rows}
    return {"songs": len(rows), "ready": sum(1 for v in missing.values() if not v),
            "missing": {s: v for s, v in missing.items() if v}}


def load(c, taxonomy: str = "v2") -> E.Materials:
    """계산할 수 있는 곡(소리 · 가사가 다 있는 곡)만 계산 순서대로. 하이라이트는 계산에 쓰지 않음."""
    c = c.cursor(row_factory=tuple_row)
    ids = [r[0] for r in c.execute("""
        SELECT m.song_id FROM sm.map_songs m JOIN sm.song_sound USING (song_id) JOIN sm.song_lyrics USING (song_id)
        WHERE m.included ORDER BY m.seq""")]
    idset = set(ids)
    sound, info = {}, {}
    for sid, blocks, inf in c.execute("SELECT song_id, blocks, info FROM sm.song_sound WHERE song_id = ANY(%s)", (ids,)):
        sound[sid] = {k: np.asarray(blocks[k], dtype=float) for k in E.SOUND_BLOCKS}
        info[sid] = inf
    lyr, lines = {}, {}
    for sid, parsed, ln in c.execute("SELECT song_id, parsed, lines FROM sm.song_lyrics WHERE song_id = ANY(%s)", (ids,)):
        lyr[sid] = parsed; lines[sid] = ln
    tax = c.execute("SELECT domains FROM sm.taxonomies WHERE version = %s", (taxonomy,)).fetchone()
    if not tax:
        raise RuntimeError(f"가사 분류 체계 {taxonomy} 가 DB에 없습니다.")
    src = setlist_source(c)
    secs = [(show, [s for s in sids if s in idset]) for show, sids in c.execute(
        "SELECT show_no, song_ids FROM sm.setlist_sections WHERE source = %s ORDER BY show_no, section_no", (src,))]
    fg = [[s for s in sids if s in idset] for (sids,) in c.execute(
        "SELECT song_ids FROM sm.fan_groups WHERE active ORDER BY id")]
    m = E.Materials(ids=ids, sound=sound, lyrics=lyr, lines=lines, taxonomy=tax[0], sections=secs,
                       fan_groups=fg, info=info)
    m.lyrics_v2 = load_v2(c, ids)
    m.setlist_source = src
    return m


def load_v2(c, ids) -> dict:
    """새 가사 분석(sm.song_lyrics_v2). 벡터는 float32 바이트 → 배열"""
    cols = ", ".join(E.V2_VECS)
    out = {}
    for r in c.execute(f"SELECT song_id, {cols}, addressee, stage, bright FROM sm.song_lyrics_v2 WHERE song_id = ANY(%s)", (ids,)):
        out[r[0]] = {"vecs": {k: np.frombuffer(bytes(b), dtype="<f4") for k, b in zip(E.V2_VECS, r[1:8])},
                     "addressee": r[8], "stage": r[9], "bright": r[10]}
    return out


def _cur(c):
    """연결이든 커서든 tuple_row 커서로"""
    return c if isinstance(c, psycopg.Cursor) and c.row_factory is tuple_row else c.connection.cursor(row_factory=tuple_row) \
        if isinstance(c, psycopg.Cursor) else c.cursor(row_factory=tuple_row)


def setlist_source(c) -> str | None:
    """지금 계산에 쓰는 세트리스트 출처. 정해 둔 값이 없으면 처음 넣은 출처(엑셀)."""
    c = _cur(c)
    r = c.execute("SELECT value #>> '{}' FROM sm.app_state WHERE key = 'setlist_source'").fetchone()
    if r:
        return r[0]
    return first_setlist_source(c)


def first_setlist_source(c) -> str | None:
    """처음 넣은 세트리스트 출처(엑셀). v1 공개본은 이것으로 계산됐다."""
    r = _cur(c).execute(
        "SELECT source FROM sm.setlist_sections GROUP BY source ORDER BY min(imported_at) LIMIT 1").fetchone()
    return r[0] if r else None


def song_tags(c) -> dict[int, list[str]]:
    """곡 id → 곡 패널 태그(sm.song_tags 긴 버전). 지도 계산(compute.build)과 태그만 반영(song_tags.py)에서 같이 쓴다."""
    from psycopg.rows import tuple_row
    return dict(c.cursor(row_factory=tuple_row).execute("SELECT song_id, tags_full FROM sm.song_tags").fetchall())


def song_tags_short(c) -> dict[int, list[str]]:
    """곡 id → 태그 짧은 버전(2026-12-07). 공개 판 songs[].tags_short 로 들어가 /api/song-tags 가 내보낸다(/api/map 에는 안 나감)."""
    from psycopg.rows import tuple_row
    return dict(c.cursor(row_factory=tuple_row).execute("SELECT song_id, tags_short FROM sm.song_tags").fetchall())


def song_descs(c) -> dict[int, str]:
    """곡 id → 가사 해설(sm.song_descs). 지도 계산과 태그 · 해설만 반영에서 같이 쓴다."""
    from psycopg.rows import tuple_row
    return dict(c.cursor(row_factory=tuple_row).execute("SELECT song_id, lyric_desc FROM sm.song_descs").fetchall())

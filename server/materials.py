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
    secs = [(show, [s for s in sids if s in idset]) for show, sids in c.execute(
        "SELECT show_no, song_ids FROM sm.setlist_sections ORDER BY show_no, section_no")]
    fg = [[s for s in sids if s in idset] for (sids,) in c.execute(
        "SELECT song_ids FROM sm.fan_groups WHERE active ORDER BY id")]
    return E.Materials(ids=ids, sound=sound, lyrics=lyr, lines=lines, taxonomy=tax[0], sections=secs,
                       fan_groups=fg, info=info)

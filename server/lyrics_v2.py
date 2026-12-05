"""새 가사 분석 올리기 (2026-12-05)

분석가 PoC(음악 큐레이션 프리뷰/poc_keyword)의 결과를 곡마다 숫자로 받아 sm.song_lyrics_v2 에 둔다.
맥에서 pipeline/upload_lyrics_v2.py 가 부른다(관리자 '맥 연결 키'). 거리는 지도 계산 때 만든다(engine.v2_blocks).

  GET  /api/admin/lyrics-v2/status        지도 곡 중 새 분석이 있는 곡 · 없는 곡
  POST /api/admin/songs/{id}/lyrics-v2    한 곡 올리기(있으면 바꿈)
"""
from __future__ import annotations

import base64
import math

import numpy as np
from fastapi import APIRouter, Depends, HTTPException
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field

from server import engine as E
from server.app import Actor, need_actor, tx

router = APIRouter(prefix="/api/admin")


class V2In(BaseModel):
    vecs: dict[str, str]                 # 이름 → float32 리틀엔디언 바이트의 base64 (길이 1로 맞춘 값)
    addressee: dict[str, float]          # 갈래 → 확신도
    stage: str
    bright: dict[str, float]             # overall, start, end, intensity
    parsed: dict
    model: str = Field(min_length=1, max_length=200)
    embed_model: str = Field(min_length=1, max_length=200)


@router.get("/lyrics-v2/status")
def status(_=Depends(need_actor)):
    with tx() as c:
        rows = c.execute("""SELECT m.song_id, v.song_id IS NOT NULL AS has FROM sm.map_songs m
                            LEFT JOIN sm.song_lyrics_v2 v USING (song_id) WHERE m.included ORDER BY m.seq""").fetchall()
    return {"songs": len(rows), "ids": [r["song_id"] for r in rows], "ready": sum(1 for r in rows if r["has"]), "missing": [r["song_id"] for r in rows if not r["has"]]}


@router.post("/songs/{sid}/lyrics-v2")
def put_v2(sid: int, body: V2In, a: Actor = Depends(need_actor)):
    if set(body.vecs) != set(E.V2_VECS):
        raise HTTPException(422, "벡터는 " + ", ".join(E.V2_VECS) + " 일곱 개여야 합니다.")
    arr = {}
    for k in E.V2_VECS:
        try:
            raw = base64.b64decode(body.vecs[k], validate=True)
        except Exception:
            raise HTTPException(422, f"{k}: base64 가 아닙니다.")
        if len(raw) % 4:
            raise HTTPException(422, f"{k}: float32 바이트 길이가 아닙니다.")
        v = np.frombuffer(raw, dtype="<f4")
        if not np.isfinite(v).all() or abs(float(np.linalg.norm(v)) - 1) > 1e-3:
            raise HTTPException(422, f"{k}: 길이 1로 맞춘 유한한 값이어야 합니다.")
        arr[k] = raw
    dims = {len(r) // 4 for r in arr.values()}
    if len(dims) != 1:
        raise HTTPException(422, "벡터 길이가 서로 다릅니다.")
    dim = dims.pop()
    bad = set(body.addressee) - set(E.ADDRESSEE)
    if bad or any(not 0 <= x <= 1 for x in body.addressee.values()):
        raise HTTPException(422, f"말 거는 대상은 정해 둔 8갈래, 확신도 0~1 입니다. 모르는 갈래: {sorted(bad)}")
    if body.stage not in E.STAGES:
        raise HTTPException(422, "이야기 단계는 " + ", ".join(E.STAGES) + " 중 하나입니다.")
    if set(body.bright) != {"overall", "start", "end", "intensity"} or any(not math.isfinite(x) for x in body.bright.values()):
        raise HTTPException(422, "밝기는 overall, start, end, intensity 네 숫자입니다.")
    with tx() as c:
        if not c.execute("SELECT 1 FROM sm.map_songs WHERE song_id = %s", (sid,)).fetchone():
            raise HTTPException(404, "지도 곡 목록에 없는 곡입니다.")
        ref = c.execute("SELECT dim FROM sm.song_lyrics_v2 WHERE song_id <> %s LIMIT 1", (sid,)).fetchone()
        if ref and ref["dim"] != dim:
            raise HTTPException(422, f"기존 곡과 벡터 길이가 다릅니다({dim}≠{ref['dim']}).")
        cols = ", ".join(E.V2_VECS)
        c.execute(f"""INSERT INTO sm.song_lyrics_v2 (song_id, {cols}, dim, addressee, stage, bright, parsed, model, embed_model, uploaded_by)
                      VALUES (%s, {', '.join(['%s'] * 7)}, %s, %s, %s, %s, %s, %s, %s, %s)
                      ON CONFLICT (song_id) DO UPDATE SET {', '.join(f'{k} = EXCLUDED.{k}' for k in E.V2_VECS)},
                      dim = EXCLUDED.dim, addressee = EXCLUDED.addressee, stage = EXCLUDED.stage, bright = EXCLUDED.bright,
                      parsed = EXCLUDED.parsed, model = EXCLUDED.model, embed_model = EXCLUDED.embed_model,
                      uploaded_by = EXCLUDED.uploaded_by, uploaded_at = now()""",
                  (sid, *[arr[k] for k in E.V2_VECS], dim, Jsonb(body.addressee), body.stage, Jsonb(body.bright),
                   Jsonb(body.parsed), body.model, body.embed_model, a.label))
    return {"ok": True, "dim": dim}

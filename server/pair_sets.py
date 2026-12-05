"""가깝게 묶기 · 멀리 떼기 목록 저장 · 불러오기 (2026-12-05)

설정과 따로 이름을 붙여 두고, 다른 설정을 고칠 때 불러와 바꾸거나 더한다.
설정처럼 고치지 않고 새 번호로 쌓는다(지우지 않음).

  GET  /api/admin/pair-sets        저장한 목록들(이름 · 쌍 개수)
  GET  /api/admin/pair-sets/{id}   한 목록(pins · apart)
  POST /api/admin/pair-sets        지금 목록을 새 이름으로 저장
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field

from server.app import Actor, need_actor, tx

router = APIRouter(prefix="/api/admin")


class PairSetIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    pins: list[list[int]] = []
    apart: list[list[int]] = []
    note: str = ""


@router.get("/pair-sets")
def list_sets(a: Actor = Depends(need_actor)):
    with tx() as c:
        rs = c.execute("""SELECT id, name, note, jsonb_array_length(pins) AS n_pins, jsonb_array_length(apart) AS n_apart,
                                 created_by, created_at FROM sm.pair_sets ORDER BY id DESC""").fetchall()
    return {"sets": rs}


@router.get("/pair-sets/{pid}")
def get_set(pid: int, a: Actor = Depends(need_actor)):
    with tx() as c:
        r = c.execute("SELECT id, name, note, pins, apart, created_by, created_at FROM sm.pair_sets WHERE id = %s", (pid,)).fetchone()
    if not r:
        raise HTTPException(404, "없는 목록입니다.")
    return r


@router.post("/pair-sets")
def save_set(body: PairSetIn, a: Actor = Depends(need_actor)):
    if not body.pins and not body.apart:
        raise HTTPException(422, "저장할 쌍이 없습니다.")
    errs = []
    for key, pairs in (("가깝게 묶기", body.pins), ("멀리 떼기", body.apart)):
        for p in pairs:
            if len(p) != 2 or p[0] == p[1]:
                errs.append(f"{key}: 서로 다른 두 곡이어야 합니다 {p}")
    if errs:
        raise HTTPException(422, {"message": "목록이 맞지 않습니다.", "errors": errs})
    with tx() as c:
        r = c.execute("INSERT INTO sm.pair_sets (name, pins, apart, note, created_by) VALUES (%s, %s, %s, %s, %s) RETURNING id, created_at",
                      (body.name.strip(), Jsonb(body.pins), Jsonb(body.apart), body.note[:500], a.label)).fetchone()
    return r

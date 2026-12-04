"""관리자 API (I4). 로그인(세션) 또는 Claude 토큰. 공개 · 되돌리기는 app.py 의 /api/snapshots/{id}/publish (세션만).

  GET  /api/admin/materials             곡 재료 상태(곡마다 빠진 것)
  GET  /api/admin/settings              설정 목록      GET /api/admin/settings/{id}  설정값
  POST /api/admin/settings              새 설정 저장(고칠 때도 새 번호로)
  POST /api/admin/preview               빠른 미리보기(무리 · 비슷한 곡, 좌표 없음, 저장 안 함)
  GET  /api/admin/songs                 지도 곡 목록(제목 포함)
  POST /api/admin/compute               설정으로 계산 시작 → 시안 판 (기준: 지금 공개 중인 판)
  GET  /api/admin/compute               계산 기록      GET /api/admin/compute/{id}   진행 · 결과 · 차이 요약
  GET  /api/admin/highlights            하이라이트 목록
  POST /api/admin/highlights/{song_id}  하이라이트 고치기(고친 기록 남김)
  GET  /api/admin/highlights/pending    공개 중인 판과 하이라이트가 다른 곡
  POST /api/admin/publish-highlights     공개 중인 판에 하이라이트만 바꿔 넣은 새 판을 만들고 바로 공개(세션만)
  GET  /api/admin/fan-groups            팬 묶음
  POST /api/admin/fan-groups            새 팬 묶음     POST /api/admin/fan-groups/{id}  고치기 · 끄기(active)
  POST /api/admin/snapshots/{id}/clusters  무리 이름 · 색만 바꾼 새 판 만들기
  GET  /api/admin/shows                 셀 공연 목록 + 고를 수 있는 회차(음악 DB) + 세트리스트 출처 (ID-23)
  POST /api/admin/shows                 셀 공연 더하기  POST /api/admin/shows/{schedule_id}/remove  빼기
  GET  /api/admin/shows/{id}/setlist     회차의 세트리스트 항목 · 뺀 항목   POST /api/admin/shows/{id}/entries  뺄 항목 저장
  POST /api/admin/setlists/sync         셀 공연의 세트리스트를 음악 DB에서 다시 읽어 계산 재료로 씀
"""
from __future__ import annotations

import json
import re
import threading
import traceback

from fastapi import APIRouter, Depends, HTTPException
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field

from server import compute, simdb
from server.app import Actor, need_actor, need_session, sha256, tx
from server.materials import connect, status

router = APIRouter(prefix="/api/admin")
_run_lock = threading.Lock()
_preview_lock = threading.Lock()   # 미리보기 캐시를 한 번에 하나만 채움


# ── 재료 ─────────────────────────────────────────────

@router.get("/materials")
def materials(a: Actor = Depends(need_actor)):
    with tx() as c:
        st = status(c)
        excl = c.execute("SELECT song_id, note FROM sm.map_songs WHERE NOT included ORDER BY seq").fetchall()
        n = {k: c.execute(f"SELECT count(*) AS n FROM sm.{k}").fetchone()["n"]
             for k in ("song_sound", "song_lyrics", "highlights", "setlist_sections")}
        n["fan_groups"] = c.execute("SELECT count(*) AS n FROM sm.fan_groups WHERE active").fetchone()["n"]
    return {**st, "excluded": excl, "counts": n}


# ── 설정 ─────────────────────────────────────────────

class SettingIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    data: dict
    note: str = ""


@router.get("/settings")
def list_settings(a: Actor = Depends(need_actor)):
    with tx() as c:
        rs = c.execute("SELECT id, name, note, created_by, created_at FROM sm.settings ORDER BY id DESC").fetchall()
    return {"settings": rs}


@router.get("/settings/{sid}")
def get_setting(sid: int, a: Actor = Depends(need_actor)):
    with tx() as c:
        r = c.execute("SELECT id, name, data, note, created_by, created_at FROM sm.settings WHERE id = %s", (sid,)).fetchone()
    if not r:
        raise HTTPException(404, "없는 설정입니다.")
    return r


@router.post("/settings")
def save_setting(body: SettingIn, a: Actor = Depends(need_actor)):
    with tx() as c:
        ids = {r["song_id"] for r in c.execute("SELECT song_id FROM sm.map_songs WHERE included")}
        errs = compute.check_setting(body.data, ids)
        if errs:
            raise HTTPException(422, {"message": "설정값이 맞지 않습니다.", "errors": errs})
        data = {k: v for k, v in body.data.items() if k != "view"}
        r = c.execute("INSERT INTO sm.settings (name, data, note, created_by) VALUES (%s, %s, %s, %s) RETURNING id, created_at",
                      (body.name, Jsonb(data), body.note[:500], a.label)).fetchone()
    return r


# ── 계산 ─────────────────────────────────────────────

class ComputeIn(BaseModel):
    setting_id: int
    note: str = ""


def _run(run_id: int, setting: dict, base_id: int | None, by: str, note: str):
    try:
        with connect() as c:
            base = c.execute("SELECT data FROM sm.snapshots WHERE id = %s", (base_id,)).fetchone()[0] if base_id else None
            snap, summary = compute.build(c, setting, base, f"서버 계산 {run_id}")
            canon = json.dumps(snap, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
            sid = c.execute("""INSERT INTO sm.snapshots (label, note, schema, data, sha256, song_count, created_by)
                               VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id""",
                            (snap["version"]["label"], note or f"서버 계산 {run_id}", snap["schema"], Jsonb(snap),
                             sha256(canon), len(snap["songs"]), by)).fetchone()[0]
            c.execute("""UPDATE sm.compute_runs SET status = 'done', snapshot_id = %s, song_count = %s, summary = %s,
                         finished_at = now() WHERE id = %s""", (sid, len(snap["songs"]), Jsonb(summary), run_id))
    except Exception as e:  # noqa: BLE001  계산 실패는 기록에 남기고 화면에 보여 준다
        msg = str(e) if isinstance(e, ValueError) else f"{type(e).__name__}: {e}\n{traceback.format_exc()[-1500:]}"
        with connect() as c:
            c.execute("UPDATE sm.compute_runs SET status = 'failed', error = %s, finished_at = now() WHERE id = %s", (msg, run_id))
    finally:
        _run_lock.release()


@router.post("/compute", status_code=202)
def start_compute(body: ComputeIn, a: Actor = Depends(need_actor)):
    if not _run_lock.acquire(blocking=False):
        raise HTTPException(409, "다른 계산이 돌고 있습니다. 끝난 뒤에 다시 해 주세요.")
    try:
        with tx() as c:
            # 서버가 계산 중에 다시 켜졌다면 남은 'running' 은 실패로 정리
            c.execute("""UPDATE sm.compute_runs SET status = 'failed', error = '서버가 다시 켜져 계산이 멈췄습니다.', finished_at = now()
                         WHERE status = 'running'""")
            st = c.execute("SELECT id, name, data FROM sm.settings WHERE id = %s", (body.setting_id,)).fetchone()
            if not st:
                raise HTTPException(404, "없는 설정입니다.")
            live = c.execute("SELECT snapshot_id FROM sm.publish_log ORDER BY id DESC LIMIT 1").fetchone()
            base_id = live["snapshot_id"] if live else None
            run = c.execute("""INSERT INTO sm.compute_runs (setting_id, align_to, status, by_user)
                               VALUES (%s, %s, 'running', %s) RETURNING id""", (st["id"], base_id, a.label)).fetchone()
    except BaseException:
        _run_lock.release()
        raise
    threading.Thread(target=_run, args=(run["id"], dict(st), base_id, a.label, body.note[:500]), daemon=True).start()
    return {"run_id": run["id"], "status": "running", "align_to": base_id}


class PreviewIn(BaseModel):
    data: dict


@router.post("/preview")
def preview(body: PreviewIn, a: Actor = Depends(need_actor)):
    """값을 바꿀 때마다 부르는 빠른 미리보기(좌표 없음, 저장 안 함). 기준: 지금 공개 중인 판."""
    with connect() as c:
        live = c.execute("SELECT snapshot_id FROM sm.publish_log ORDER BY id DESC LIMIT 1").fetchone()
        base = c.execute("SELECT data FROM sm.snapshots WHERE id = %s", (live[0],)).fetchone()[0] if live else None
        try:
            with _preview_lock:
                return {"base_id": live[0] if live else None, **compute.preview(c, body.data, base)}
        except ValueError as e:
            raise HTTPException(422, {"message": "설정값이 맞지 않습니다.", "errors": str(e).split("; ")})


@router.get("/songs")
def songs(a: Actor = Depends(need_actor)):
    """지도 곡 목록(뺀 곡 포함). 제목 등은 음악 DB에서(연결 설정이 없으면 지금 공개 중인 판에서)."""
    with tx() as c:
        live = c.execute("SELECT snapshot_id FROM sm.publish_log ORDER BY id DESC LIMIT 1").fetchone()
        meta = {}
        if live:
            d = c.execute("SELECT data FROM sm.snapshots WHERE id = %s", (live["snapshot_id"],)).fetchone()["data"]
            meta = {s["id"]: s for s in d["songs"]}
        rs = c.execute("SELECT song_id, kind, seq, included, note FROM sm.map_songs ORDER BY seq").fetchall()
    if simdb.configured():
        try:
            with simdb.connect() as sc_:
                meta.update(simdb.song_meta(sc_, [r["song_id"] for r in rs]))
        except Exception:  # noqa: BLE001  음악 DB가 잠시 안 되면 공개 판 정보만으로 보여 줌
            pass
    for r in rs:
        s = meta.get(r["song_id"], {})
        r.update(title=s.get("title"), album=s.get("album"), year=s.get("year"), artist=s.get("artist"))
    return {"songs": rs}


@router.get("/compute")
def list_runs(a: Actor = Depends(need_actor)):
    with tx() as c:
        rs = c.execute("""SELECT r.id, r.setting_id, s.name AS setting_name, r.align_to, r.status, r.snapshot_id, r.song_count,
                                 r.by_user, r.started_at, r.finished_at, left(r.error, 300) AS error
                          FROM sm.compute_runs r JOIN sm.settings s ON s.id = r.setting_id ORDER BY r.id DESC LIMIT 100""").fetchall()
    return {"runs": rs}


@router.get("/compute/{rid}")
def get_run(rid: int, a: Actor = Depends(need_actor)):
    with tx() as c:
        r = c.execute("""SELECT r.*, s.name AS setting_name FROM sm.compute_runs r JOIN sm.settings s ON s.id = r.setting_id
                         WHERE r.id = %s""", (rid,)).fetchone()
    if not r:
        raise HTTPException(404, "없는 계산입니다.")
    return r


# ── 하이라이트 ───────────────────────────────────────

YT_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")


class HighlightIn(BaseModel):
    type: str
    source: str = Field(min_length=1, max_length=60)
    video: str
    start_s: int = Field(ge=0)
    end_s: int | None = None


@router.get("/highlights")
def list_highlights(a: Actor = Depends(need_actor)):
    with tx() as c:
        rs = c.execute("""SELECT h.song_id, h.type, h.source, h.video, h.start_s, h.end_s, h.updated_by, h.updated_at
                          FROM sm.highlights h JOIN sm.map_songs m USING (song_id) ORDER BY m.seq""").fetchall()
    return {"highlights": rs}


@router.post("/highlights/{song_id}")
def save_highlight(song_id: int, body: HighlightIn, a: Actor = Depends(need_actor)):
    if body.type not in ("mv", "audio"):
        raise HTTPException(422, "type 은 mv 또는 audio")
    if not YT_ID.match(body.video):
        raise HTTPException(422, "video 는 유튜브 영상 id(11자)")
    if body.end_s is not None and body.end_s <= body.start_s:
        raise HTTPException(422, "끝 시각은 시작보다 뒤여야 합니다.")
    with tx() as c:
        on_map = c.execute("SELECT 1 FROM sm.map_songs WHERE song_id = %s", (song_id,)).fetchone()
    if not on_map:
        from server.newsongs import _candidate
        _candidate(song_id)          # 추가 후보 곡이면 지도에 넣기 전에 하이라이트를 먼저 넣을 수 있음
    with tx() as c:
        before = c.execute("SELECT type, source, video, start_s, end_s FROM sm.highlights WHERE song_id = %s", (song_id,)).fetchone()
        after = body.model_dump()
        if before == after:
            return {"ok": True, "unchanged": True}
        c.execute("""INSERT INTO sm.highlights (song_id, type, source, video, start_s, end_s, updated_by) VALUES (%s, %s, %s, %s, %s, %s, %s)
                     ON CONFLICT (song_id) DO UPDATE SET type = EXCLUDED.type, source = EXCLUDED.source, video = EXCLUDED.video,
                     start_s = EXCLUDED.start_s, end_s = EXCLUDED.end_s, updated_by = EXCLUDED.updated_by, updated_at = now()""",
                  (song_id, body.type, body.source, body.video, body.start_s, body.end_s, a.label))
        c.execute("INSERT INTO sm.highlight_log (song_id, before, after, by_user) VALUES (%s, %s, %s, %s)",
                  (song_id, Jsonb(before) if before else None, Jsonb(after), a.label))
    return {"ok": True}



# ── 하이라이트만 사이트에 반영 (2026-12-04) ──────────
# 지도 계산 없이: 지금 공개 중인 판을 복사해 곡마다 highlight 만 sm.highlights 값으로 바꾸고 새 판으로 공개한다.
# 좌표 · 무드 · 비슷한 곡은 그대로. 공개한 판은 지우지 않으므로 '버전 · 공개' 탭에서 되돌릴 수 있다.

def _hl_diff(c):
    cur = c.execute("SELECT snapshot_id FROM sm.publish_log ORDER BY id DESC LIMIT 1").fetchone()
    if not cur:
        raise HTTPException(404, "아직 공개한 버전이 없습니다.")
    sid = cur["snapshot_id"]
    d = c.execute("SELECT data FROM sm.snapshots WHERE id = %s", (sid,)).fetchone()["data"]
    hl = {r["song_id"]: {"type": r["type"], "video": r["video"], "start": r["start_s"], "end": r["end_s"]}
          for r in c.execute("SELECT song_id, type, video, start_s, end_s FROM sm.highlights")}
    changed = [s for s in d["songs"] if s["id"] in hl and s.get("highlight") != hl[s["id"]]]
    return sid, d, hl, changed


@router.get("/highlights/pending")
def highlights_pending(a: Actor = Depends(need_actor)):
    with tx() as c:
        sid, _, _, changed = _hl_diff(c)
    return {"live_id": sid, "changed": [{"song_id": s["id"], "title": s["title"]} for s in changed]}


@router.post("/publish-highlights")
def highlights_apply(a: Actor = Depends(need_session)):
    from server.snapshot import check as check_snapshot
    with tx() as c:
        c.execute("LOCK TABLE sm.publish_log IN SHARE ROW EXCLUSIVE MODE")   # 동시에 두 번 눌러도 한 번만
        sid, d, hl, changed = _hl_diff(c)
        if not changed:
            return {"ok": True, "unchanged": True, "live_id": sid}
        for s in changed:
            s["highlight"] = hl[s["id"]]
        d["version"]["source"] = f"{d['version'].get('source', '')} · 버전 {sid}에 하이라이트 {len(changed)}곡 반영"
        errs = check_snapshot(d)
        if errs:
            raise HTTPException(422, {"message": "공개본 형식이 맞지 않습니다.", "errors": errs})
        canon = json.dumps(d, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        note = f"버전 {sid}에 하이라이트만 반영: " + ", ".join(s["title"] for s in changed)
        n = c.execute("""INSERT INTO sm.snapshots (label, note, schema, data, sha256, song_count, created_by)
                         VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id""",
                      (d["version"]["label"], note[:500], d["schema"], Jsonb(d), sha256(canon), len(d["songs"]), a.label)).fetchone()
        c.execute("INSERT INTO sm.publish_log (snapshot_id, action, note, by_user) VALUES (%s, 'publish', %s, %s)",
                  (n["id"], note[:500], a.label))
    print(f"[highlights] 버전 {sid} → {n['id']} 하이라이트 {len(changed)}곡 반영 · {a.label}", flush=True)
    return {"ok": True, "from": sid, "live_id": n["id"], "changed": [s["title"] for s in changed]}


# ── 팬 묶음 ──────────────────────────────────────────

class FanGroupIn(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    song_ids: list[int] | None = None
    active: bool | None = None


def _check_songs(c, ids: list[int]):
    if len(set(ids)) < 2:
        raise HTTPException(422, "팬 시리즈에는 곡을 2개 이상 넣습니다.")
    have = {r["song_id"] for r in c.execute("SELECT song_id FROM sm.map_songs WHERE song_id = ANY(%s)", (ids,))}
    if set(ids) - have:
        raise HTTPException(422, f"지도 곡 목록에 없는 곡: {sorted(set(ids) - have)}")


@router.get("/fan-groups")
def list_fan_groups(a: Actor = Depends(need_actor)):
    with tx() as c:
        rs = c.execute("SELECT id, name, song_ids, active, updated_by, updated_at FROM sm.fan_groups ORDER BY id").fetchall()
    return {"fan_groups": rs}


@router.post("/fan-groups")
def add_fan_group(body: FanGroupIn, a: Actor = Depends(need_actor)):
    if not body.name or body.song_ids is None:
        raise HTTPException(422, "시리즈 이름과 곡을 넣습니다.")
    with tx() as c:
        _check_songs(c, body.song_ids)
        r = c.execute("INSERT INTO sm.fan_groups (name, song_ids, updated_by) VALUES (%s, %s, %s) RETURNING id",
                      (body.name, list(dict.fromkeys(body.song_ids)), a.label)).fetchone()
    return r


@router.post("/fan-groups/{gid}")
def edit_fan_group(gid: int, body: FanGroupIn, a: Actor = Depends(need_actor)):
    with tx() as c:
        g = c.execute("SELECT id FROM sm.fan_groups WHERE id = %s", (gid,)).fetchone()
        if not g:
            raise HTTPException(404, "없는 팬 시리즈입니다.")
        if body.song_ids is not None:
            _check_songs(c, body.song_ids)
        c.execute("""UPDATE sm.fan_groups SET name = coalesce(%s, name), song_ids = coalesce(%s, song_ids),
                     active = coalesce(%s, active), updated_by = %s, updated_at = now() WHERE id = %s""",
                  (body.name, list(dict.fromkeys(body.song_ids)) if body.song_ids is not None else None, body.active, a.label, gid))
    return {"ok": True}


# ── 판의 무리 이름 · 색 ──────────────────────────────
# 판은 고치지 않으므로(ID-11), 무리 이름 · 색만 바꾼 새 판을 만든다. 공개는 따로(세션 로그인).

HEX = re.compile(r"^#[0-9a-fA-F]{6}$")


class ClusterIn(BaseModel):
    id: str
    name: str = Field(min_length=1, max_length=40)
    color: str
    color_note: str = ""
    color_dark: str | None = None


class ClustersIn(BaseModel):
    clusters: list[ClusterIn]
    note: str = ""


@router.post("/snapshots/{sid}/clusters")
def relabel_clusters(sid: int, body: ClustersIn, a: Actor = Depends(need_actor)):
    from server.snapshot import check as check_snapshot
    with tx() as c:
        r = c.execute("SELECT data FROM sm.snapshots WHERE id = %s", (sid,)).fetchone()
        if not r:
            raise HTTPException(404, "없는 버전입니다.")
        d = r["data"]
        have = {x["id"]: x for x in d["clusters"]}
        for x in body.clusters:
            if x.id not in have:
                raise HTTPException(422, f"이 버전에 없는 무드: {x.id}")
            if not HEX.match(x.color) or (x.color_dark and not HEX.match(x.color_dark)):
                raise HTTPException(422, f"무드 {x.id}: 색은 #rrggbb 형식으로 넣습니다.")
            have[x.id].update(name=x.name, color=x.color, color_note=x.color_note, color_dark=x.color_dark)
        d["version"]["source"] = f"{d['version'].get('source', '')} · 버전 {sid}의 무드 이름 · 색 수정"
        errs = check_snapshot(d)
        if errs:
            raise HTTPException(422, {"message": "공개본 형식이 맞지 않습니다.", "errors": errs})
        canon = json.dumps(d, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        n = c.execute("""INSERT INTO sm.snapshots (label, note, schema, data, sha256, song_count, created_by)
                         VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id""",
                      (d["version"]["label"], body.note[:500] or f"버전 {sid}의 무드 이름 · 색 수정", d["schema"], Jsonb(d),
                       sha256(canon), len(d["songs"]), a.label)).fetchone()
    return {"id": n["id"], "from": sid}


# ── 무드 이름 · 색 방향 추천 (Claude API, 2026-12-04) ──────────
# 오래 걸릴 수 있어(모델에 따라 1분 넘게) 뒤에서 돌리고 화면은 결과를 다시 묻는다.
# 저장하지 않는다. 결과는 서버 메모리에 잠시만 둔다(서버를 다시 켜면 사라짐).

class SuggestIn(BaseModel):
    model: str


_sug: dict[str, dict] = {}
_sug_lock = threading.Lock()


@router.get("/namer")
def namer_info(a: Actor = Depends(need_actor)):
    from server import namer
    return {"enabled": namer.enabled(), "models": namer.MODELS}


@router.post("/snapshots/{sid}/suggest-names")
def suggest_names(sid: int, body: SuggestIn, a: Actor = Depends(need_actor)):
    from server import namer
    if body.model not in namer.MODEL_IDS:
        raise HTTPException(422, "고를 수 없는 모델입니다.")
    if not namer.enabled():
        raise HTTPException(503, "서버에 ANTHROPIC_API_KEY 가 없어 추천 기능이 꺼져 있습니다.")
    with tx() as c:
        r = c.execute("SELECT data FROM sm.snapshots WHERE id = %s", (sid,)).fetchone()
    if not r:
        raise HTTPException(404, "없는 버전입니다.")
    import secrets
    jid = secrets.token_hex(8)
    with _sug_lock:
        if sum(1 for j in _sug.values() if j["status"] == "running") >= 3:
            raise HTTPException(429, "추천이 이미 여러 개 돌고 있습니다. 끝난 뒤 다시 누릅니다.")
        for k in [k for k, j in _sug.items() if j["status"] != "running"][:-20]:
            _sug.pop(k, None)
        _sug[jid] = {"status": "running", "snapshot": sid, "model": body.model, "by": a.label}

    def _go(d=r["data"], model=body.model):
        try:
            res = namer.suggest(d, model)
            _sug[jid].update(status="done", result=res)
        except namer.NamerError as e:
            _sug[jid].update(status="error", error=str(e))
        except Exception:
            traceback.print_exc()
            _sug[jid].update(status="error", error="추천하지 못했습니다. 서버 로그를 확인합니다.")

    threading.Thread(target=_go, daemon=True).start()
    return {"job": jid, "status": "running"}


@router.get("/suggest-names/{jid}")
def suggest_status(jid: str, a: Actor = Depends(need_actor)):
    j = _sug.get(jid)
    if not j:
        raise HTTPException(404, "추천 작업을 찾지 못했습니다. 다시 누릅니다.")
    return {k: v for k, v in j.items() if k != "by"}


# ── 셀 공연 · 세트리스트 (ID-23) ────────────────────────
# 셀 공연은 관리자가 고르고(sm.map_shows), 세트리스트 내용은 음악 DB에서 읽는다(읽기만).
# 읽은 결과는 sm.setlist_sections 에 source 'sim' 으로 넣고, 그 뒤 계산은 이 출처를 쓴다.
# 세트리스트가 바뀌면 좌표 계산 재료가 바뀌므로, 다음 시안은 좌표를 다시 계산해 지금 지도에 맞춰 돌린다.

SIM_SOURCE = "sim"


def _need_sim():
    if not simdb.configured():
        raise HTTPException(503, "음악 DB 연결 설정이 없습니다(SIM_POSTGRES_*).")


@router.get("/shows")
def shows(a: Actor = Depends(need_actor)):
    from server.materials import setlist_source
    with tx() as c:
        sel = c.execute("SELECT schedule_id, note, added_by, added_at, skip_entries FROM sm.map_shows ORDER BY schedule_id").fetchall()
        src = setlist_source(c)
        synced = c.execute("""SELECT count(DISTINCT show_no) AS shows, count(*) AS sections, max(imported_at) AS at
                              FROM sm.setlist_sections WHERE source = %s""", (SIM_SOURCE,)).fetchone()
        state = c.execute("SELECT value, updated_by, updated_at FROM sm.app_state WHERE key = 'setlist_sync'").fetchone()
    sched = []
    if simdb.configured():
        try:
            with simdb.connect() as sc_:
                sched = simdb.schedules(sc_)
        except Exception as e:  # noqa: BLE001
            raise HTTPException(502, f"음악 DB를 읽지 못했습니다: {type(e).__name__}")
    picked = {r["schedule_id"] for r in sel}
    for r in sched:
        r["picked"] = r["schedule_id"] in picked
    info = {r["schedule_id"]: r for r in sched}
    for r in sel:
        r["schedule"] = info.get(r["schedule_id"])
    return {"source": src, "sim_source": SIM_SOURCE, "synced": synced, "last_sync": state, "selected": sel, "schedules": sched}


class ShowIn(BaseModel):
    schedule_id: int
    note: str = ""


@router.post("/shows")
def add_show(body: ShowIn, a: Actor = Depends(need_actor)):
    _need_sim()
    with simdb.connect() as sc_:
        ok = sc_.execute("SELECT 1 FROM schedule WHERE schedule_id = %s", (body.schedule_id,)).fetchone()
    if not ok:
        raise HTTPException(404, "음악 DB에 없는 회차입니다.")
    with tx() as c:
        n = c.execute("""INSERT INTO sm.map_shows (schedule_id, note, added_by) VALUES (%s, %s, %s)
                         ON CONFLICT DO NOTHING""", (body.schedule_id, body.note[:300], a.label)).rowcount
    return {"added": bool(n), "note": "반영 목록에 넣었습니다. 세트리스트를 다시 불러오면 계산에 반영됩니다." if n else "이미 반영 목록에 있는 회차입니다."}


@router.post("/shows/{schedule_id}/remove")
def remove_show(schedule_id: int, a: Actor = Depends(need_actor)):
    with tx() as c:
        n = c.execute("DELETE FROM sm.map_shows WHERE schedule_id = %s", (schedule_id,)).rowcount
    if not n:
        raise HTTPException(404, "반영 목록에 없는 회차입니다.")
    return {"removed": True, "note": "반영 목록에서 뺐습니다. 세트리스트를 다시 불러오면 계산에서 빠집니다."}


@router.get("/shows/{schedule_id}/setlist")
def show_setlist(schedule_id: int, a: Actor = Depends(need_actor)):
    """한 회차의 세트리스트 항목과, 계산에서 뺀 항목(skip_entries)"""
    _need_sim()
    with tx() as c:
        row = c.execute("SELECT skip_entries FROM sm.map_shows WHERE schedule_id = %s", (schedule_id,)).fetchone()
        map_ids = [r["song_id"] for r in c.execute("SELECT song_id FROM sm.map_songs")]
    with simdb.connect() as sc_:
        entries = simdb.show_setlist(sc_, schedule_id, map_ids)
    return {"schedule_id": schedule_id, "picked": row is not None,
            "skip_entries": sorted(row["skip_entries"]) if row else [], "entries": entries}


class SkipIn(BaseModel):
    skip_entries: list[int]


@router.post("/shows/{schedule_id}/entries")
def save_show_entries(schedule_id: int, body: SkipIn, a: Actor = Depends(need_actor)):
    """회차에서 고른 곡을 저장한다. 고를 수 있는 곡 중 skip_entries 에 없는 곡이 하나라도 있으면 반영 목록에 넣고(없으면 더함),
    하나도 없으면 반영 목록에서 뺀다. 세트리스트를 다시 불러와야 계산에 반영된다."""
    _need_sim()
    with tx() as c:
        map_ids = [r["song_id"] for r in c.execute("SELECT song_id FROM sm.map_songs")]
    with simdb.connect() as sc_:
        if not sc_.execute("SELECT 1 FROM schedule WHERE schedule_id = %s", (schedule_id,)).fetchone():
            raise HTTPException(404, "음악 DB에 없는 회차입니다.")
        entries = simdb.show_setlist(sc_, schedule_id, map_ids)
    have = {e["entry_id"] for e in entries}
    bad = sorted(set(body.skip_entries) - have)
    if bad:
        raise HTTPException(422, f"이 회차에 없는 세트리스트 항목입니다: {bad[:5]}")
    selectable = {e["entry_id"] for e in entries if not e["auto_skip"]}
    skip = sorted(set(body.skip_entries) & selectable)
    kept = len(selectable) - len(skip)
    with tx() as c:
        if kept == 0:
            n = c.execute("DELETE FROM sm.map_shows WHERE schedule_id = %s", (schedule_id,)).rowcount
            return {"picked": False, "kept": 0, "skipped": len(skip),
                    "note": ("고른 곡이 없어 반영 목록에서 뺐습니다." if n else "고른 곡이 없습니다.") + " 세트리스트를 다시 불러오면 계산에 반영됩니다."}
        c.execute("""INSERT INTO sm.map_shows (schedule_id, note, added_by, skip_entries) VALUES (%s, '', %s, %s)
                     ON CONFLICT (schedule_id) DO UPDATE SET skip_entries = EXCLUDED.skip_entries""",
                  (schedule_id, a.label, skip))
    return {"picked": True, "kept": kept, "skipped": len(skip),
            "note": f"{kept}곡을 반영하도록 저장했습니다. 세트리스트를 다시 불러오면 계산에 반영됩니다."}


@router.post("/setlists/sync")
def sync_setlists(a: Actor = Depends(need_actor)):
    """고른 회차의 세트리스트를 음악 DB에서 다시 읽어 바꿔 넣는다. 지도는 바로 바뀌지 않고, 다음 시안 계산부터 쓰인다."""
    _need_sim()
    with tx() as c:
        shows_ = c.execute("SELECT schedule_id, skip_entries FROM sm.map_shows ORDER BY schedule_id").fetchall()
        sel = [r["schedule_id"] for r in shows_]
        skip = [e for r in shows_ for e in r["skip_entries"]]
        map_ids = [r["song_id"] for r in c.execute("SELECT song_id FROM sm.map_songs")]
        before = {(r["show_no"], r["section_no"]): r["song_ids"] for r in c.execute(
            "SELECT show_no, section_no, song_ids FROM sm.setlist_sections WHERE source = %s", (SIM_SOURCE,))}
    if not sel:
        raise HTTPException(422, "반영할 공연 회차가 없습니다.")
    with simdb.connect() as sc_:
        secs, spoiler = simdb.setlist_sections(sc_, sel, map_ids, skip)
    got = {x["schedule_id"] for x in secs}
    empty = [s for s in sel if s not in got and s not in spoiler]
    after = {(x["schedule_id"], x["section_no"]): x["song_ids"] for x in secs}
    with tx() as c:
        c.execute("DELETE FROM sm.setlist_sections WHERE source = %s", (SIM_SOURCE,))
        for x in secs:
            c.execute("""INSERT INTO sm.setlist_sections (show_no, section_no, song_ids, source) VALUES (%s, %s, %s, %s)""",
                      (x["schedule_id"], x["section_no"], x["song_ids"], SIM_SOURCE))
        res = {"shows": len(got), "sections": len(secs), "spoiler_skipped": spoiler, "empty": empty, "ids": sel, "skips": {str(r["schedule_id"]): sorted(r["skip_entries"]) for r in shows_ if r["skip_entries"]},
               "changed_sections": sum(1 for k in set(before) | set(after) if before.get(k) != after.get(k))}
        for k, v in (("setlist_source", SIM_SOURCE), ("setlist_sync", res)):
            c.execute("""INSERT INTO sm.app_state (key, value, updated_by) VALUES (%s, %s, %s)
                         ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, updated_by = EXCLUDED.updated_by, updated_at = now()""",
                      (k, Jsonb(v), a.label))
    return res

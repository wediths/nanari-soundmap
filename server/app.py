"""NANARI SOUND MAP 서버 (soundmap-api.nanari.today).

- 공개:   GET /api/map             지금 공개 중인 판(공개본 JSON). 이용자 화면이 받는다.
- 관리자: 로그인(세션 쿠키) · Claude 토큰(Authorization: Bearer ...)
          GET  /api/snapshots              판 목록
          GET  /api/snapshots/{id}         판 내용 (시안 미리 보기)
          POST /api/snapshots              새 판 올리기 (공개되지 않음). 메모는 x-note 헤더(퍼센트 인코딩)
          POST /api/snapshots/{id}/publish 공개 · 되돌리기 (사람 로그인만)
          GET  /api/publish-log            공개 기록
          /api/admin/...                   재료 · 설정 · 계산 · 하이라이트 · 팬 묶음 (server/admin.py)

규칙 (nanari-sim 과 같음)
- PUT · DELETE 는 쓰지 않는다. 모든 쓰기는 POST.
- 판 내용은 바꾸지 않는다(ID-11). 고칠 것이 있으면 새 판을 올린다. 공개한 판은 지우지 않고, 공개한 적 없는 시안만 지울 수 있다(2026-12-04).
- 공개 · 되돌리기는 브라우저 로그인으로만. Claude 토큰은 올리기 · 조회까지.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import time
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

import psycopg
import psycopg.conninfo
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool
from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from pydantic import BaseModel

from server.snapshot import check as check_snapshot, public_view


def db_conninfo() -> str:
    return psycopg.conninfo.make_conninfo(
        host=os.environ.get("POSTGRES_HOST", "soundmap-db"), port=os.environ.get("POSTGRES_PORT", "5432"),
        dbname=os.environ.get("POSTGRES_DB", "soundmap"), user=os.environ.get("POSTGRES_USER", "soundmap"),
        password=os.environ["POSTGRES_PASSWORD"], connect_timeout="5")


COOKIE_SECURE = os.environ.get("COOKIE_SECURE", "1") == "1"
SESSION_DAYS = int(os.environ.get("SESSION_DAYS", "14"))
TOKEN_DAYS = int(os.environ.get("TOKEN_DAYS", "7"))
MAX_SNAPSHOT = 8 * 1024 * 1024
COOKIE = "soundmap_session"
# 이용자 화면 주소(쉼표로 여럿). 맥 시험용 주소는 .env 에서 더한다.
ALLOW_ORIGINS = [o.strip() for o in os.environ.get("ALLOW_ORIGINS", "https://soundmap.nanari.today").split(",") if o.strip()]

pool = ConnectionPool(db_conninfo(), min_size=1, max_size=6, kwargs={"row_factory": dict_row},
                      check=ConnectionPool.check_connection, open=True)

app = FastAPI(title="nanari-soundmap", docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(GZipMiddleware, minimum_size=2048)
# 공개 지도(/api/map)만 다른 주소에서 읽는다. 관리자 API는 같은 주소에서만 쓰므로 쿠키를 넘기지 않는다.
app.add_middleware(CORSMiddleware, allow_origins=ALLOW_ORIGINS, allow_methods=["GET"], allow_credentials=False,
                   expose_headers=["ETag", "X-Snapshot-Id"])


# ── 공통 ─────────────────────────────────────────────

def now() -> datetime:
    return datetime.now(timezone.utc)


def sha256(s: str | bytes) -> str:
    return hashlib.sha256(s.encode() if isinstance(s, str) else s).hexdigest()


def check_pw(pw: str, stored: str) -> bool:
    try:
        _, salt_b, h_b = stored.split("$")
        salt, h = base64.b64decode(salt_b), base64.b64decode(h_b)
    except ValueError:
        return False
    got = hashlib.scrypt(pw.encode(), salt=salt, n=2**14, r=8, p=1, dklen=len(h))
    return hmac.compare_digest(got, h)


def header_text(v: str) -> str:
    """헤더 값의 한글: 퍼센트 인코딩(권장) 또는 UTF-8 바이트 그대로 둘 다 받는다(헤더는 latin-1 로 풀려 들어옴)."""
    from urllib.parse import unquote
    try:
        v = v.encode("latin-1").decode("utf-8")
    except (UnicodeEncodeError, UnicodeDecodeError):
        pass
    return unquote(v) if "%" in v else v


@contextmanager
def tx():
    with pool.connection() as conn:
        with conn.transaction():
            yield conn


class Actor(BaseModel):
    user_id: int
    username: str
    via: str            # session / token
    scope: str          # user / claude

    @property
    def label(self) -> str:
        return "claude" if self.scope == "claude" else f"user:{self.username}"


def current_actor(request: Request) -> Actor | None:
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        with tx() as c:
            r = c.execute(
                """SELECT t.id, t.scope, u.id AS uid, u.username FROM sm.api_tokens t JOIN sm.users u ON u.id = t.user_id
                   WHERE t.token_hash = %s AND t.revoked_at IS NULL AND t.expires_at > now()""",
                (sha256(auth[7:].strip()),)).fetchone()
            if not r:
                return None
            c.execute("UPDATE sm.api_tokens SET last_used_at = now() WHERE id = %s", (r["id"],))
        return Actor(user_id=r["uid"], username=r["username"], via="token", scope=r["scope"])
    sid = request.cookies.get(COOKIE)
    if sid:
        with tx() as c:
            r = c.execute("""SELECT u.id, u.username FROM sm.sessions s JOIN sm.users u ON u.id = s.user_id
                             WHERE s.token_hash = %s AND s.expires_at > now()""", (sha256(sid),)).fetchone()
        if r:
            return Actor(user_id=r["id"], username=r["username"], via="session", scope="user")
    return None


def need_actor(request: Request) -> Actor:
    a = current_actor(request)
    if not a:
        raise HTTPException(401, "로그인이 필요합니다.")
    return a


def need_session(a: Actor = Depends(need_actor)) -> Actor:
    if a.via != "session":
        raise HTTPException(403, "브라우저 로그인으로만 할 수 있습니다.")
    return a


# ── 공개 지도 ────────────────────────────────────────

_cache: dict = {"id": None, "log": None, "body": b"", "etag": ""}


def current_published() -> dict | None:
    with tx() as c:
        return c.execute("""SELECT l.id AS log_id, l.snapshot_id FROM sm.publish_log l ORDER BY l.id DESC LIMIT 1""").fetchone()


@app.get("/api/map")
def public_map(request: Request):
    cur = current_published()
    if not cur:
        raise HTTPException(404, "아직 공개한 버전이 없습니다.")
    if _cache["log"] != cur["log_id"]:
        with tx() as c:
            r = c.execute("SELECT id, data, sha256 FROM sm.snapshots WHERE id = %s", (cur["snapshot_id"],)).fetchone()
        body = json.dumps(public_view(r["data"]), ensure_ascii=False, separators=(",", ":")).encode()
        _cache.update(id=r["id"], log=cur["log_id"], body=body, etag=f'"{r["sha256"][:16]}-{cur["log_id"]}"')
    hdr = {"ETag": _cache["etag"], "X-Snapshot-Id": str(_cache["id"]),
           "Cache-Control": "public, max-age=60, stale-while-revalidate=600"}
    if request.headers.get("if-none-match") == _cache["etag"]:
        return Response(status_code=304, headers=hdr)
    return Response(_cache["body"], media_type="application/json", headers=hdr)


# ── 로그인 ───────────────────────────────────────────

class LoginIn(BaseModel):
    username: str
    password: str


@app.post("/api/login")
def login(body: LoginIn, response: Response):
    with tx() as c:
        u = c.execute("SELECT id, pw_hash FROM sm.users WHERE username = %s", (body.username,)).fetchone()
        if not u or not check_pw(body.password, u["pw_hash"]):
            time.sleep(1.0)
            raise HTTPException(401, "아이디나 비밀번호가 맞지 않습니다.")
        sid = secrets.token_urlsafe(32)
        exp = now() + timedelta(days=SESSION_DAYS)
        c.execute("INSERT INTO sm.sessions (token_hash, user_id, expires_at) VALUES (%s, %s, %s)", (sha256(sid), u["id"], exp))
        c.execute("DELETE FROM sm.sessions WHERE expires_at < now()")
    response.set_cookie(COOKIE, sid, max_age=SESSION_DAYS * 86400, httponly=True, samesite="lax", secure=COOKIE_SECURE, path="/")
    return {"ok": True}


@app.post("/api/logout")
def logout(request: Request, response: Response):
    sid = request.cookies.get(COOKIE)
    if sid:
        with tx() as c:
            c.execute("DELETE FROM sm.sessions WHERE token_hash = %s", (sha256(sid),))
    response.delete_cookie(COOKIE, path="/")
    return {"ok": True}


@app.get("/api/me")
def me(a: Actor = Depends(need_actor)):
    return {"id": a.user_id, "username": a.username, "via": a.via, "scope": a.scope}


class TokenIn(BaseModel):
    label: str | None = None


@app.post("/api/tokens")
def make_token(body: TokenIn, a: Actor = Depends(need_session)):
    tok = "nsm_" + secrets.token_urlsafe(32)
    exp = now() + timedelta(days=TOKEN_DAYS)
    with tx() as c:
        r = c.execute("INSERT INTO sm.api_tokens (token_hash, user_id, scope, label, expires_at) VALUES (%s, %s, 'claude', %s, %s) RETURNING id",
                      (sha256(tok), a.user_id, body.label or "Claude", exp)).fetchone()
    return {"id": r["id"], "token": tok, "expires_at": exp.isoformat()}


@app.post("/api/tokens/{tid}/revoke")
def revoke_token(tid: int, a: Actor = Depends(need_session)):
    with tx() as c:
        c.execute("UPDATE sm.api_tokens SET revoked_at = now() WHERE id = %s AND user_id = %s AND revoked_at IS NULL", (tid, a.user_id))
    return {"ok": True}


# ── 판 ───────────────────────────────────────────────

@app.get("/api/snapshots")
def list_snapshots(a: Actor = Depends(need_actor)):
    cur = current_published()
    with tx() as c:
        rs = c.execute("""SELECT s.id, s.label, s.note, s.schema, s.song_count, s.sha256, s.created_by, s.created_at,
                                 (SELECT max(at) FROM sm.publish_log l WHERE l.snapshot_id = s.id) AS last_published_at
                          FROM sm.snapshots s ORDER BY s.id DESC""").fetchall()
    for r in rs:
        r["live"] = bool(cur and r["id"] == cur["snapshot_id"])
    return {"snapshots": rs, "live_id": cur["snapshot_id"] if cur else None}


@app.get("/api/snapshots/{sid}")
def get_snapshot(sid: int, a: Actor = Depends(need_actor)):
    with tx() as c:
        r = c.execute("SELECT data::text AS body FROM sm.snapshots WHERE id = %s", (sid,)).fetchone()
    if not r:
        raise HTTPException(404, "없는 버전입니다.")
    return Response(r["body"], media_type="application/json", headers={"Cache-Control": "no-store"})


@app.post("/api/snapshots")
async def upload_snapshot(request: Request, a: Actor = Depends(need_actor)):
    raw = await request.body()
    if len(raw) > MAX_SNAPSHOT:
        raise HTTPException(413, "버전 파일이 너무 큽니다.")
    try:
        d = json.loads(raw)
    except ValueError:
        raise HTTPException(400, "JSON 이 아닙니다.")
    errs = check_snapshot(d)
    if errs:
        raise HTTPException(422, {"message": "공개본 형식이 맞지 않습니다.", "errors": errs})
    canon = json.dumps(d, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    h = sha256(canon)
    note = header_text(request.headers.get("x-note", ""))[:500]
    with tx() as c:
        same = c.execute("SELECT id FROM sm.snapshots WHERE sha256 = %s ORDER BY id LIMIT 1", (h,)).fetchone()
        r = c.execute("""INSERT INTO sm.snapshots (label, note, schema, data, sha256, song_count, created_by)
                         VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id, created_at""",
                      (d["version"]["label"], note, d["schema"], Jsonb(d), h, len(d["songs"]), a.label)).fetchone()
    return {"id": r["id"], "created_at": r["created_at"], "song_count": len(d["songs"]),
            "same_as": same["id"] if same else None}


@app.delete("/api/snapshots/{sid}")
def delete_snapshot(sid: int, a: Actor = Depends(need_session)):
    """공개한 적 없는 시안 버전만 지운다(ID-11: 공개한 판은 모두 보관). 되돌릴 수 없다.
    계산 기록(compute_runs)은 남기고 그 버전을 가리키던 칸만 비운다."""
    with tx() as c:
        r = c.execute("SELECT id, label FROM sm.snapshots WHERE id = %s FOR UPDATE", (sid,)).fetchone()
        if not r:
            raise HTTPException(404, "없는 버전입니다.")
        if c.execute("SELECT 1 FROM sm.publish_log WHERE snapshot_id = %s LIMIT 1", (sid,)).fetchone():
            raise HTTPException(409, "공개한 적 있는 버전은 되돌리기용으로 보관하므로 지울 수 없습니다.")
        if c.execute("SELECT 1 FROM sm.compute_runs WHERE status = 'running' AND align_to = %s LIMIT 1", (sid,)).fetchone():
            raise HTTPException(409, "이 버전에 맞춰 계산 중인 시안이 있습니다. 끝난 뒤 지웁니다.")
        c.execute("UPDATE sm.compute_runs SET snapshot_id = NULL WHERE snapshot_id = %s", (sid,))
        c.execute("UPDATE sm.compute_runs SET align_to = NULL WHERE align_to = %s", (sid,))
        c.execute("DELETE FROM sm.snapshots WHERE id = %s", (sid,))
    print(f"[snapshot] 버전 {sid} ({r['label']}) 삭제 · {a.label}", flush=True)
    return {"ok": True, "deleted": sid}


class PublishIn(BaseModel):
    note: str = ""


@app.post("/api/snapshots/{sid}/publish")
def publish(sid: int, body: PublishIn, a: Actor = Depends(need_session)):
    with tx() as c:
        if not c.execute("SELECT 1 FROM sm.snapshots WHERE id = %s", (sid,)).fetchone():
            raise HTTPException(404, "없는 버전입니다.")
        cur = c.execute("SELECT snapshot_id FROM sm.publish_log ORDER BY id DESC LIMIT 1").fetchone()
        if cur and cur["snapshot_id"] == sid:
            return {"ok": True, "unchanged": True}
        before = c.execute("SELECT 1 FROM sm.publish_log WHERE snapshot_id = %s LIMIT 1", (sid,)).fetchone()
        action = "rollback" if before else "publish"
        c.execute("INSERT INTO sm.publish_log (snapshot_id, action, note, by_user) VALUES (%s, %s, %s, %s)",
                  (sid, action, body.note[:500], a.label))
    return {"ok": True, "action": action, "live_id": sid}


@app.get("/api/publish-log")
def publish_log(a: Actor = Depends(need_actor)):
    with tx() as c:
        rs = c.execute("""SELECT l.id, l.snapshot_id, s.label, l.action, l.note, l.by_user, l.at
                          FROM sm.publish_log l JOIN sm.snapshots s ON s.id = l.snapshot_id ORDER BY l.id DESC LIMIT 200""").fetchall()
    return {"log": rs}


@app.get("/api/health")
def health():
    with tx() as c:
        c.execute("SELECT 1")
    return {"ok": True}


# 관리자 화면 (I4 4단계). 빌드 없이 파일 하나. 로그인은 화면 안에서.
_ADMIN_HTML = os.path.join(os.path.dirname(__file__), "admin_ui", "index.html")


@app.get("/admin")
def admin_page():
    with open(_ADMIN_HTML, encoding="utf-8") as f:
        body = f.read()
    return Response(body, media_type="text/html; charset=utf-8",
                    headers={"Cache-Control": "no-store", "X-Frame-Options": "DENY", "X-Content-Type-Options": "nosniff",
                             "Referrer-Policy": "same-origin"})


# 관리자 API (I4). app 의 인증 · DB 도구를 쓰므로 맨 끝에서 붙인다.
from server import admin, events, lyrics_v2, newsongs, pair_sets, song_detail, song_tags  # noqa: E402

app.include_router(admin.router)
app.include_router(events.router)
app.include_router(newsongs.router)  # 이용 기록 받기 · 통계 (2026-12-04)
app.include_router(lyrics_v2.router)  # 새 가사 분석 올리기 (2026-12-05)
app.include_router(pair_sets.router)  # 묶기 · 떼기 목록 저장 · 불러오기 (2026-12-05)
app.include_router(song_tags.router)  # 곡 패널 태그 (2026-12-05)
app.include_router(song_tags.public_router)  # 공개: 곡 태그 긴 · 짧은 버전 · 가사 해설 (2026-12-07)
app.include_router(song_detail.router)  # 곡 상세 (2026-12-05)

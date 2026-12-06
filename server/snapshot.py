"""공개본(snapshot) v1 검사. 서버(올리기)와 pipeline(만들기) 양쪽에서 쓴다. 형식: docs/공개본_형식_v1.md"""
from __future__ import annotations

SCHEMA = "soundmap.snapshot/1"
LETTERS = set("ABCDEFGHIJKL")  # 무드 최대 12개 (2026-12-04)
SITES = {"melon", "genie", "bugs", "flo", "ytmusic", "spotify", "apple"}


def check(d: dict) -> list[str]:
    """문제 목록을 돌려준다. 빈 목록이면 통과."""
    e: list[str] = []
    if not isinstance(d, dict) or d.get("schema") != SCHEMA:
        return [f"schema 는 {SCHEMA} 이어야 합니다."]
    v = d.get("version")
    if not isinstance(v, dict) or not v.get("label"):
        e.append("version.label 이 없습니다.")
    cl = d.get("clusters")
    if not isinstance(cl, list) or not cl:
        return e + ["clusters 가 비어 있습니다."]
    cids = set()
    for c in cl:
        if c.get("id") not in LETTERS or c["id"] in cids:
            e.append(f"무드 id 가 올바르지 않습니다: {c.get('id')!r}")
        cids.add(c.get("id"))
        if not c.get("name") or not str(c.get("color", "")).startswith("#"):
            e.append(f"무드 {c.get('id')}: name · color 가 필요합니다.")
    songs = d.get("songs")
    if not isinstance(songs, list) or not songs:
        return e + ["songs 가 비어 있습니다."]
    ids = [s.get("id") for s in songs]
    idset = set(ids)
    if len(idset) != len(ids):
        e.append("곡 id 가 겹칩니다.")
    for s in songs:
        k = f"곡 {s.get('id')}"
        if not isinstance(s.get("id"), int) or not s.get("title"):
            e.append(f"{k}: id(정수) · title 이 필요합니다.")
        if s.get("kind") not in ("group", "solo"):
            e.append(f"{k}: kind 는 group/solo")
        if s.get("cluster") not in cids:
            e.append(f"{k}: 없는 무드 {s.get('cluster')!r}")
        m = s.get("mix")
        if m is not None and (m.get("with") not in cids or not 0 <= float(m.get("ratio", -1)) <= 0.5):
            e.append(f"{k}: mix 가 이상합니다.")
        if s.get("energy") not in (1, 2, 3):
            e.append(f"{k}: energy 는 1~3")
        if s.get("size") not in (1, 2, 3, 4):
            e.append(f"{k}: size 는 1~4")
        p = s.get("p")
        if not (isinstance(p, list) and len(p) == 3 and all(isinstance(x, (int, float)) for x in p)):
            e.append(f"{k}: p 는 숫자 3개")
        p2 = s.get("p2")
        if p2 is not None and not (isinstance(p2, list) and len(p2) == 2 and all(isinstance(x, (int, float)) for x in p2)):
            e.append(f"{k}: p2 는 숫자 2개")
        nb = s.get("near") or []
        if any(j not in idset or j == s.get("id") for j in nb):
            e.append(f"{k}: near 에 없는 곡이나 자기 자신이 있습니다.")
        h = s.get("highlight")
        if h is not None and (h.get("type") not in ("mv", "audio") or not h.get("video") or not isinstance(h.get("start"), int)):
            e.append(f"{k}: highlight 가 이상합니다.")
        ts = s.get("tags_short")
        if ts is not None and not (isinstance(ts, list) and 1 <= len(ts) <= 3 and all(isinstance(x, str) and 0 < len(x) <= 20 for x in ts)):
            e.append(f"{k}: tags_short 는 1~20자 글 1~3개")
        ld = s.get("lyric_desc")
        if ld is not None and not (isinstance(ld, str) and 0 < len(ld.strip()) <= 300):
            e.append(f"{k}: lyric_desc 는 1~300자 글")
        if set((s.get("links") or {})) - SITES:
            e.append(f"{k}: 모르는 링크 이름 {sorted(set(s['links']) - SITES)}")
        if len(e) > 50:
            e.append("… 더 있음")
            break
    return e


# ── 공개 응답 (ID-26) ─────────────────────────────────
# /api/map 과 정적 사본은 화면에 쓰는 값만 내보낸다. 판 전체(계산 설정 · 메모 · 3D 좌표 · 진하기 등)는 관리자 API에서만.
PUBLIC_SCHEMA = "soundmap.map/1"
PUBLIC_CLUSTER = ("id", "name", "color", "color_dark", "n")
PUBLIC_SONG = ("id", "title", "album", "year", "kind", "cluster", "mix", "size", "p2", "near", "tags", "highlight", "links")
PUBLIC_SONG_OPT = ("lyric_desc",)   # 있는 곡만 내보냄(가사 해설, 2026-12-05)
# songs[].tags_short(2026-12-07)는 판에만 있고 여기엔 없음: 지도 화면이 안 쓰므로 /api/song-tags 로만 내보낸다


def public_view(d: dict) -> dict:
    v = d.get("version") or {}
    return {"schema": PUBLIC_SCHEMA,
            "version": {"label": v.get("label"), "created_at": v.get("created_at")},
            "clusters": [{k: c.get(k) for k in PUBLIC_CLUSTER} for c in d["clusters"]],
            "songs": [{**{k: s.get(k) for k in PUBLIC_SONG}, **{k: s[k] for k in PUBLIC_SONG_OPT if s.get(k)}} for s in d["songs"]]}

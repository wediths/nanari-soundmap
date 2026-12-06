"""설정 하나로 지도를 계산해 공개본 시안(판)을 만든다. 관리자 API 의 '계산' 이 부른다.

- 좌표: 설정 · 곡 목록이 기준 판과 같으면 기준 판 좌표를 그대로 쓴다(ID-20).
        다르면 새로 계산하고 기준 판(지금 공개 중인 판)에 맞춰 돌린다(ID-18).
- 무리 글자: 기준 판 무리와 곡이 가장 많이 겹치는 글자를 이어 받는다. 이름 · 색도 이어 받고, 새 무리는 '이름 정하기 전'.
- 곡 정보(제목 · 앨범 · 연도 · 부른 이름 · 링크): 음악 DB(nanari-sim-db, 읽기 전용)에서 읽는다(ID-09, ID-22).
  연결 설정이 없으면(맥 시험 등) 기준 판에서 이어 받는다.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta, timezone

import numpy as np
from scipy.optimize import linear_sum_assignment

from . import engine as E
from . import simdb
from .materials import first_setlist_source, load, song_descs, song_tags, song_tags_short
from .snapshot import SCHEMA, check as check_snapshot

LETTERS = "ABCDEFGHIJKL"
# 새 무드의 기본색(밝은 화면): 이용자 화면 web/src/palette.js 의 16색 표와 같은 값 (2026-12-04)
# 어두운 화면 색은 비워 두면 이용자 화면이 표에서 짝을 찾아 채움
PALETTE = dict(zip("ABCDEFGHIJKLMNOP", ["#6541f2", "#ff4242", "#ff9200", "#008dcf", "#00bf40", "#e846cd", "#9c5800", "#ff9b61",
                                        "#48ad00", "#878a93", "#6c3a7e", "#04707c", "#827f00", "#e26b1b", "#786107", "#7885f8"]))
N_NEAR = 10
LYRIC_V1 = ["가사 · " + E.DOM_KO[d] for d in E.LYRIC_DOMS]
# 가사 계산 방식 (2026-12-05): 기존(v1, 분류표 채점)과 새 방식(v2, 키워드 · 상황 흐름 · 밝기)은 섞지 않고 하나만 고른다.
# 설정에 lyric_method 가 없으면 v1(기존 설정 · 공개 판 그대로).
LYRIC_METHODS = {"v1": LYRIC_V1, "v2": list(E.V2_BLOCKS)}
BLOCKS = [*("소리 · " + b for b in E.SOUND_BLOCKS), *LYRIC_V1, *E.V2_BLOCKS]
NUM_KEYS = {"mix": (0, 100), "k": (2, 12), "cb": (0, 10), "setw": (0, 10), "setT": (1, 50), "fgw": (0, 10),
            "pinw": (0, 10), "apw": (0, 10)}
# 없어도 되는 값(빠지면 기본값). 비슷한 곡 거리 기준 · 경계 곡 기준 (2026-12-04)
OPT_KEYS = {"near_pct": (1, 50), "near_min": (0, 10), "edge_pct": (5, 50)}
DEFAULTS = {"near_pct": 5, "near_min": 3, "edge_pct": 25}


def opt(st: dict, k: str):
    return st.get(k, DEFAULTS[k])


def near_rule(st: dict) -> str:
    return (f"가까운 순 최대 {N_NEAR}곡 중 실제 거리가 전체 곡 쌍의 가까운 {opt(st, 'near_pct')}% 안쪽인 곡만"
            f" (가까운 {opt(st, 'near_min')}곡은 늘 남김)")


def edge_rule(st: dict) -> str:
    return (f"무드 안 곡들과의 평균 거리가 전체 곡 쌍의 가까운 {opt(st, 'edge_pct')}% 기준보다 멀거나,"
            " 다른 무드 곡들과 더 가까우면 경계 곡")


def check_setting(d: dict, song_ids: set[int] | None = None) -> list[str]:
    """설정값 검사. 빈 목록이면 통과."""
    e = []
    if not isinstance(d, dict):
        return ["설정은 JSON 객체여야 합니다."]
    for k, (lo, hi) in NUM_KEYS.items():
        v = d.get(k)
        if not isinstance(v, (int, float)) or isinstance(v, bool) or not lo <= v <= hi:
            e.append(f"{k} 는 {lo}~{hi} 숫자")
    for k, (lo, hi) in OPT_KEYS.items():
        if k in d:
            v = d[k]
            if not isinstance(v, (int, float)) or isinstance(v, bool) or not lo <= v <= hi:
                e.append(f"{k} 는 {lo}~{hi} 숫자")
    if isinstance(d.get("near_min"), float) and not float(d["near_min"]).is_integer():
        e.append("비슷한 곡 최소 개수(near_min)는 정수로 넣습니다.")
    if isinstance(d.get("k"), float) and not float(d["k"]).is_integer():
        e.append("무드 개수(k)는 정수로 넣습니다.")
    w = d.get("w")
    lm = d.get("lyric_method", "v1")
    if lm not in LYRIC_METHODS:
        e.append("가사 계산 방식(lyric_method)은 v1(기존) 또는 v2(새 방식)입니다.")
    if not isinstance(w, dict) or set(w) - set(BLOCKS):
        e.append(f"w 는 블록 이름 → 비중. 블록: {', '.join(BLOCKS)}")
    elif any(not isinstance(v, (int, float)) or v < 0 for v in w.values()):
        e.append("w 비중은 0 이상 숫자")
    elif lm in LYRIC_METHODS:
        other = [b for m_, bs in LYRIC_METHODS.items() if m_ != lm for b in bs if w.get(b)]
        if other:
            e.append(f"가사 계산 방식이 {'기존' if lm == 'v1' else '새 방식'}인데 다른 방식 블록에 비중이 있습니다: "
                     f"{', '.join(other)}. 두 방식은 섞지 않으므로 0으로 둡니다.")
    for key in ("pins", "apart"):
        for p in d.get(key, []):
            if not (isinstance(p, list) and len(p) == 2 and all(isinstance(x, int) for x in p) and p[0] != p[1]):
                e.append(f"{key} 는 [곡 id, 곡 id] 짝 목록: {p!r}")
            elif song_ids is not None and not set(p) <= song_ids:
                e.append(f"{key}: 지도에 없는 곡 {sorted(set(p) - song_ids)}")
    return e


def canon(d: dict) -> str:
    """설정 비교용. 비중 0인 블록은 없는 것과 같다(새 블록이 생겨 0으로 채워져도 같은 설정). 가사 방식 v1 은 값이 없는 것과 같다."""
    d = {k: v for k, v in d.items() if k != "view" and not (k == "lyric_method" and v == "v1")}
    if isinstance(d.get("w"), dict):
        d["w"] = {b: v for b, v in d["w"].items() if v}
    return json.dumps(d, sort_keys=True, ensure_ascii=False)


def check_blocks(m, BL: dict, st: dict):
    """비중을 준 블록을 계산할 수 있는지. 새 가사 블록은 지도 곡 모두에 분석이 있어야 한다."""
    lack = [b for b, v in st["w"].items() if v and b not in BL]
    if lack:
        miss = E.v2_missing(m)
        raise ValueError(f"{', '.join(lack)} 블록에 비중을 줬지만 새 가사 분석이 없는 곡이 {len(miss)}곡 있습니다"
                         f" (곡 번호 {', '.join(map(str, miss[:20]))}{' 외' if len(miss) > 20 else ''}). 비중을 0으로 두거나 분석을 올립니다.")


def letter_map(lab, ids, base: dict | None):
    """무리 번호 → 글자. 기준 판과 곡이 가장 많이 겹치게(헝가리안 짝짓기)."""
    K = int(lab.max()) + 1
    if not base:
        return {c: LETTERS[c] for c in range(K)}, {}
    bl = {s["id"]: s["cluster"] for s in base["songs"]}
    olds = sorted({*bl.values()})
    ov = np.zeros((K, len(olds)))
    for i, s in enumerate(ids):
        if s in bl:
            ov[lab[i], olds.index(bl[s])] += 1
    r, c = linear_sum_assignment(-ov)
    out = {int(a): olds[b] for a, b in zip(r, c) if ov[a, b] > 0}
    free = [x for x in LETTERS if x not in out.values() and x not in olds] + [x for x in olds if x not in out.values()]
    for a in range(K):
        if a not in out:
            out[a] = free.pop(0)
    size = np.bincount(lab, minlength=K)
    keep = {out[a]: (int(ov[a, olds.index(out[a])]) if out[a] in olds else 0, int(size[a])) for a in range(K)}
    return out, keep


def layout_input(ids: list[int], F0) -> str:
    """좌표 계산에 들어가는 것(곡 순서 + 섞은 거리)의 지문. 같으면 좌표를 다시 계산할 까닭이 없다."""
    h = hashlib.sha256(json.dumps(list(ids)).encode())
    h.update(np.ascontiguousarray(np.round(np.asarray(F0, dtype=float), 6)).tobytes())
    return h.hexdigest()[:24]


def same_layout_input(c, base: dict | None, ids, st: dict, lin: str, src: str | None) -> tuple[bool, str]:
    """기준 판 좌표를 그대로 써도 되는지(ID-20, ID-23).
    - 기준 판에 지문이 있으면: 지문이 같을 때만(설정 · 곡 · 소리 · 가사 · 세트리스트 · 팬 묶음이 모두 같다는 뜻)
    - 지문이 없는 판(v1 공개본): 설정 · 곡 목록이 같고, 세트리스트가 처음 넣은 출처(엑셀) 그대로일 때만"""
    if not base:
        return False, "기준 판 없음"
    v = base["version"]
    if v.get("layout_input"):
        return (v["layout_input"] == lin), "계산 재료 · 설정이 같음"
    same = ({s["id"] for s in base["songs"]} == set(ids) and canon(v.get("setting") or {}) == canon(st)
            and src == first_setlist_source(c))
    return same, "설정 · 곡 목록 · 세트리스트 출처가 같음"


def build(c, setting: dict, base: dict | None, run_label: str):
    """돌려줌: (시안 공개본 dict, 차이 요약 dict)"""
    st = setting["data"]
    m = load(c)
    ids = m.ids
    errs = check_setting(st, set(ids))
    if errs:
        raise ValueError("설정값이 맞지 않습니다: " + "; ".join(errs))
    BL = E.block_distances(m)
    check_blocks(m, BL, st)
    F0, lab, _ = E.fuse(m, BL, st)

    bmap = {s["id"]: s for s in base["songs"]} if base else {}
    lin = layout_input(ids, F0)
    keep_coords, why = same_layout_input(c, base, ids, st, lin, m.setlist_source)
    if keep_coords:
        P3 = np.array([bmap[s]["p"] for s in ids]); P2 = np.array([bmap[s]["p2"] for s in ids])
        layout_note = f"기준 버전 좌표 그대로 ({why}, ID-20 · ID-23). 기준 버전 좌표: {base['version'].get('layout')}"
    else:
        P3, P2 = E.layout(F0)
        layout_note = "UMAP 3D(n_neighbors 12, min_dist 0.35, seed 42, ±9) → 주성분 2축(±9)"
        if base:
            bid = list(bmap)
            P3 = E.align_to(P3, np.array([bmap[s]["p"] for s in bid]), ids, bid)
            if all(bmap[s].get("p2") for s in bid):
                P2 = E.align_to(P2, np.array([bmap[s]["p2"] for s in bid]), ids, bid)
            layout_note += ", 기준 버전에 맞춰 회전(ID-18)"

    l2, kept = letter_map(lab, ids, base)
    nb = E.neighbors(F0, lab, st["cb"], k=N_NEAR, pct=opt(st, "near_pct"), kmin=int(opt(st, "near_min")))
    edge, _ = E.edge_songs(F0, lab, opt(st, "edge_pct"))
    mw, mr, _ = E.mix_ratios(F0, lab)
    sc = E.show_counts(m)
    en = E.energy_levels(m)
    # 곡 패널 태그: sm.song_tags 긴 버전(가사 계산 방식과 상관없음). 없는 곡은 빈칸(옛 분류표 태그는 쓰지 않음)
    tg = song_tags(c)
    tags = {s: tg.get(s, []) for s in ids}
    descs = song_descs(c)   # 가사 해설: 없는 곡은 칸을 뺌
    shorts = song_tags_short(c)   # 태그 짧은 버전: 판에만 두고 /api/map 에는 안 내보냄(/api/song-tags 용)
    kind = dict(c.execute("SELECT song_id, kind FROM sm.map_songs").fetchall())
    hl = {r[0]: {"type": r[1], "video": r[2], "start": r[3], "end": r[4]}
          for r in c.execute("SELECT song_id, type, video, start_s, end_s FROM sm.highlights")}

    # 곡 정보: 음악 DB(ID-22)를 읽을 수 있으면 거기서, 아니면 기준 판에서 이어 받음
    if simdb.configured():
        with simdb.connect() as sc_:
            meta = simdb.song_meta(sc_, ids)
        meta_src = "음악 DB"
    else:
        meta = {s: bmap[s] for s in ids if s in bmap}
        meta_src = "기준 버전"
    no_meta = [s for s in ids if s not in meta]
    if no_meta:
        raise ValueError(f"곡 정보가 없는 곡 {no_meta} ({meta_src}에서 찾지 못함)")
    songs = []
    for i, s in enumerate(ids):
        b = meta[s]
        songs.append({
            "id": s, "title": b["title"], "album": b["album"], "year": b["year"], "kind": kind[s], "artist": b["artist"],
            "cluster": l2[int(lab[i])],
            "mix": {"with": l2[int(mw[i])], "ratio": round(float(mr[i]), 3)},
            "energy": en[s], "size": E.size_level(sc[s]),
            "p": [round(float(x), 3) for x in P3[i]], "p2": [round(float(x), 3) for x in P2[i]],
            "near": [ids[j] for j in nb[i][:N_NEAR]], "edge": bool(edge[i]),
            "tags": tags[s], "highlight": hl.get(s), "links": b.get("links") or {},
            **({"lyric_desc": descs[s]} if s in descs else {}),
            **({"tags_short": shorts[s]} if s in shorts else {}),
        })
    bcl = {x["id"]: x for x in base["clusters"]} if base else {}
    n = {x: 0 for x in l2.values()}
    for s in songs:
        n[s["cluster"]] += 1
    clusters = []
    for let in sorted(n):
        # 기준 판 무리와 겹치는 곡이 있을 때만 이름 · 색을 이어 받음
        o = bcl.get(let) if kept.get(let, (0,))[0] > 0 else None
        o = o or {"name": "이름 정하기 전", "color_note": "", "color": PALETTE.get(let, "#9a9a9a"), "color_dark": None}
        clusters.append({"id": let, "name": o["name"], "color_note": o.get("color_note", ""), "color": o["color"],
                         "color_dark": o.get("color_dark"), "n": n[let],
                         "n_edge": sum(1 for s in songs if s["cluster"] == let and s["edge"])})
    snap = {"schema": SCHEMA,
            "version": {"label": setting["name"], "created_at": datetime.now(timezone(timedelta(hours=9))).isoformat(timespec="seconds"),
                        "source": f"{run_label} · 설정 {setting['id']}", "setting": {k: v for k, v in st.items() if k != "view"},
                        "layout": layout_note, "layout_input": lin, "near_rule": near_rule(st), "edge_rule": edge_rule(st), "setlist_source": m.setlist_source, "meta": meta_src, "energy_rule": "tertile(mean(z(mood.energetic), z(lufs)))", "tags_source": "sm.song_tags(긴 버전)"},
            "clusters": clusters, "songs": songs}
    errs = check_snapshot(snap)
    if errs:
        raise ValueError("공개본 형식 검사 실패: " + "; ".join(errs[:10]))
    return snap, diff(snap, base, kept, keep_coords)


def diff(new: dict, base: dict | None, kept: dict, keep_coords: bool) -> dict:
    """기준 판과의 차이 요약(관리자 화면 '비교' 에 씀)"""
    out = {"songs": len(new["songs"]), "coords": "kept" if keep_coords else "recomputed",
           "clusters": [{"id": c["id"], "name": c["name"], "n": c["n"], "kept": kept.get(c["id"], (None,))[0]} for c in new["clusters"]]}
    # 이어 받은 곡이 절반이 안 되는 무리: 이름 · 색을 다시 봐야 함
    out["needs_name"] = [c["id"] for c in out["clusters"] if base and (c["kept"] or 0) * 2 < c["n"]]
    if not base:
        return out
    B = {s["id"]: s for s in base["songs"]}
    N = {s["id"]: s for s in new["songs"]}
    common = [s for s in N if s in B]
    out["added"] = [s for s in N if s not in B]
    out["removed"] = [s for s in B if s not in N]
    out["cluster_changed"] = [{"id": s, "title": N[s]["title"], "from": B[s]["cluster"], "to": N[s]["cluster"]}
                              for s in common if B[s]["cluster"] != N[s]["cluster"]]
    ov = {s: len(set(B[s]["near"]) & set(N[s]["near"])) for s in common}
    out["near_same_avg"] = round(float(np.mean(list(ov.values()))), 2) if ov else None
    out["near_mostly_changed"] = [{"id": s, "title": N[s]["title"], "same": ov[s]} for s in common
                                  if ov[s] * 2 < len(N[s]["near"])]
    out["near_len_avg"] = round(float(np.mean([len(N[s]["near"]) for s in N])), 2)
    mv = [float(np.abs(np.array(N[s]["p"]) - np.array(B[s]["p"])).max()) for s in common]
    out["move_mean"] = round(float(np.mean(mv)), 3) if mv else None
    out["move_max"] = round(float(np.max(mv)), 3) if mv else None
    for k in ("energy", "size", "tags", "tags_short", "lyric_desc", "highlight"):
        out[f"{k}_changed"] = [s for s in common if B[s].get(k) != N[s].get(k)]
    out["mix_changed"] = [s for s in common if (B[s]["mix"] or {}).get("with") != (N[s]["mix"] or {}).get("with")
                          or abs((B[s]["mix"] or {}).get("ratio", 0) - (N[s]["mix"] or {}).get("ratio", 0)) > 0.0005]
    return out


# ── 빠른 미리보기 (IQ20: 값을 바꾸면 바로, 좌표 계산 없음) ─────────────
# 재료와 블록 거리는 재료가 바뀌지 않는 한 같으므로 메모리에 둔다.

_cache: dict = {"key": None, "m": None, "BL": None}

MATERIALS_KEY = """SELECT (SELECT count(*) || '/' || coalesce(max(updated_at)::text, '') FROM sm.map_songs),
                          (SELECT count(*) || '/' || coalesce(max(uploaded_at)::text, '') FROM sm.song_sound),
                          (SELECT count(*) || '/' || coalesce(max(uploaded_at)::text, '') FROM sm.song_lyrics),
                          (SELECT count(*) || '/' || coalesce(max(uploaded_at)::text, '') FROM sm.song_lyrics_v2),
                          (SELECT count(*) || '/' || coalesce(max(imported_at)::text, '') FROM sm.setlist_sections),
                          (SELECT count(*) || '/' || coalesce(max(updated_at)::text, '') FROM sm.fan_groups),
                          (SELECT count(*) || '/' || coalesce(max(updated_at)::text, '') FROM sm.app_state)"""


def materials_cached(c):
    from psycopg.rows import tuple_row
    key = c.cursor(row_factory=tuple_row).execute(MATERIALS_KEY).fetchone()
    if _cache["key"] != key:
        m = load(c)
        _cache.update(key=key, m=m, BL=E.block_distances(m))
    return _cache["m"], _cache["BL"]


def preview(c, st: dict, base: dict | None) -> dict:
    """설정값으로 무리 · 비슷한 곡 · 섞는 비율만 계산해 기준 판과 비교. 지도 위치는 기준 판 좌표를 그대로 씀."""
    m, BL = materials_cached(c)
    errs = check_setting(st, set(m.ids))
    if errs:
        raise ValueError("; ".join(errs))
    check_blocks(m, BL, st)
    F0, lab, _ = E.fuse(m, BL, st)
    l2, kept = letter_map(lab, m.ids, base)
    nb = E.neighbors(F0, lab, st["cb"], k=N_NEAR, pct=opt(st, "near_pct"), kmin=int(opt(st, "near_min")))
    edge, why = E.edge_songs(F0, lab, opt(st, "edge_pct"))
    mw, mr, _ = E.mix_ratios(F0, lab)
    B = {s["id"]: s for s in base["songs"]} if base else {}
    bcl = {x["id"]: x for x in base["clusters"]} if base else {}
    songs = [{"id": s, "cluster": l2[int(lab[i])], "mix": {"with": l2[int(mw[i])], "ratio": round(float(mr[i]), 3)},
              "near": [m.ids[j] for j in nb[i]], "edge": bool(edge[i]), "edge_why": why[i]} for i, s in enumerate(m.ids)]
    n = {}
    for s in songs:
        n[s["cluster"]] = n.get(s["cluster"], 0) + 1
    clusters = []
    for let in sorted(n):
        k = kept.get(let, (0,))[0]
        o = bcl.get(let) if k > 0 else None
        clusters.append({"id": let, "n": n[let], "n_edge": sum(1 for s in songs if s["cluster"] == let and s["edge"]),
                         "kept": k if base else None, "name": o["name"] if o else "이름 정하기 전",
                         "color": o["color"] if o else PALETTE.get(let, "#9a9a9a"), "needs_name": bool(base) and k * 2 < n[let]})
    common = [s for s in songs if s["id"] in B]
    ov = [len(set(s["near"]) & set(B[s["id"]]["near"])) for s in common]
    return {"clusters": clusters, "songs": songs,
            "summary": {"songs": len(songs),
                        "cluster_changed": sum(1 for s in common if s["cluster"] != B[s["id"]]["cluster"]),
                        "near_same_avg": round(float(np.mean(ov)), 2) if ov else None,
                        "near_mostly_changed": sum(1 for s, x in zip(common, ov) if x * 2 < len(s["near"])),
                        "near_len_avg": round(float(np.mean([len(s["near"]) for s in songs])), 2),
                        "near_few": sum(1 for s in songs if len(s["near"]) < 5),
                        "edge": sum(1 for s in songs if s["edge"]),
                        "near_rule": near_rule(st), "edge_rule": edge_rule(st),
                        "same_as_base_setting": bool(base) and canon(base["version"].get("setting") or {}) == canon(st),
                        "coords_kept": same_layout_input(c, base, m.ids, st, layout_input(m.ids, F0), m.setlist_source)[0]}}

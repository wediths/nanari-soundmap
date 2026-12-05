"""SOUND MAP 지도 계산 엔진 — 결합 지도 작업판과 같은 식을 서버로 옮긴 것.

원본(맥, 음악 큐레이션 프리뷰/):
  phase2/build_all.py      곡 묶음 안 표준점수 → 블록 거리 11개 (소리 6 · 가사 5)
  step4/setlist_block.py   공연 같은 구역에서 함께 불린 정도
  step4/cluster_setting.py 설정으로 섞은 거리(F0) · 평균 연결 묶음(무리)
  step4/build_wf_data6.py  UMAP 3D → 2D(주성분), 비슷한 곡, 크기 단계
  step4/song_color_mix.py  경계 곡 섞는 비율

곡을 더하거나 빼면 표준점수가 다시 매겨지므로, 거리표가 아니라 곡별 원재료로 매번 계산한다.
입력은 모두 곡 id 기준(위치 순서 아님).
"""
from __future__ import annotations

import collections as C
import itertools
import math
import re
from dataclasses import dataclass

import numpy as np

SOUND_BLOCKS = ["clap", "librosa", "mood", "instrument", "essentia", "effnet"]
LYRIC_DOMS = ["emotion", "value", "imagery", "expression", "perspective"]
DOM_KO = {"emotion": "감정", "value": "가치관", "imagery": "소재", "expression": "표현", "perspective": "화자"}
LETTERS = "ABCDEFGHIJKLMNOP"
# 새 가사 블록 (2026-12-05, 분석가 PoC poc_keyword: embed.py distances 'mean', situation_dist.py sit_blocks, map_trial.py)
V2_KW = {"emotion": "가사 · 새 감정", "value": "가사 · 새 가치관", "expression": "가사 · 새 표현"}
V2_SIT, V2_BRIGHT = "가사 · 상황 흐름", "가사 · 밝기"
V2_BLOCKS = [*V2_KW.values(), V2_SIT, V2_BRIGHT]
V2_VECS = ["kw_emotion", "kw_value", "kw_expression", "situation", "arc_start", "arc_end", "arc_shape"]
ADDRESSEE = ["연인 · 사랑하는 상대", "팬 · 청중", "친구 · 동료", "가족", "자기 자신 (독백)",
             "불특정한 '너' (위로 · 응원 대상)", "의인화된 대상 (밤 · 시간 · 계절 등)", "목록에 없음"]
STAGES = ["시련 · 상처의 한가운데", "버팀 · 희망을 붙듦", "회복 · 해낸 뒤", "되돌아봄 · 회상", "새 출발 · 시작 직전", "해당 없음"]
SIT_W = {"addressee": 1.0, "situation": 1.0, "arc": 1.0, "stage": 0.5}
FILLER = {"oh", "yeah", "ooh", "woo", "wow", "la", "na", "hey", "uh", "ah", "whoa"}


@dataclass
class Materials:
    ids: list[int]                       # 곡 id (발매 순으로 정렬된 상태로 넣음: 작업판과 같은 순서)
    sound: dict[int, dict[str, np.ndarray]]  # id → 블록별 벡터
    lyrics: dict[int, dict]              # id → 가사 채점 결과(parsed)
    lines: dict[int, list[str]]          # id → 가사 줄
    taxonomy: dict                       # 가사 분류 체계 v2 domains
    sections: list[tuple[int, list[int]]]  # (공연 번호, 그 구역에서 함께 불린 곡 id)
    fan_groups: list[list[int]]          # 팬 묶음마다 곡 id
    info: dict[int, dict] | None = None  # id → 소리 정보(lufs 등). 진하기에 씀
    setlist_source: str | None = None    # 세트리스트 출처(sm.setlist_sections.source)
    lyrics_v2: dict[int, dict] | None = None  # id → 새 가사 분석(벡터 · 대상 · 단계 · 밝기). 없는 곡은 빠짐


# ── 1. 블록 거리 ─────────────────────────────────────

def _fold(b):
    if b <= 0:
        return b
    while b < 70:
        b *= 2
    while b >= 160:
        b /= 2
    return b


def _zcols(M):
    sd = M.std(0); sd[sd == 0] = 1
    return (M - M.mean(0)) / sd


def _cosd(M):
    n = np.linalg.norm(M, axis=1, keepdims=True); n[n == 0] = 1
    U = M / n
    return 1 - U @ U.T


def _eng_ratio(ls):
    toks = re.findall(r"[A-Za-z]+|[가-힣]+", " ".join(ls))
    en = [t for t in toks if re.match(r"[A-Za-z]", t) and t.lower() not in FILLER]
    return len(en) / max(1, len(toks))


def lyric_matrix(m: Materials):
    """가사 채점 → 곡 × 특징 표준점수 행렬과 열 정보 (build_all.py 와 같음)"""
    ids, P, N, TAX = m.ids, m.lyrics, len(m.ids), m.taxonomy
    cols, raw = [], C.defaultdict(dict)

    def add(d, key, name, kind, vals):
        cols.append({"dom": d, "key": key, "name": name, "kind": kind})
        for s, v in vals.items():
            raw[s][(d, key)] = v

    for d in LYRIC_DOMS:
        t = TAX[d]
        if d != "imagery":
            for i in t["items"]:
                add(d, i["key"], i["name"], "항목", {s: float(P[s][d]["items"].get(i["key"], 0) or 0) for s in ids})
        for a in t["axes"]:
            add(d, a["key"], a["name"], "축", {s: float(P[s][d]["axes"].get(a["key"], 0) or 0) for s in ids})
        for c in t["categories"]:
            for o in c["options"]:
                vals = {}
                for s in ids:
                    v = P[s][d].get("categories", {}).get(c["key"])
                    vals[s] = 1.0 if (o in v if isinstance(v, list) else v == o) else 0.0
                if sum(vals.values()) > 0:
                    add(d, f"{c['key']}={o}", f"{c['name']}: {o}", "선택", vals)
    cnt = {s: C.defaultdict(float) for s in ids}
    for s in ids:
        for w in P[s]["imagery"].get("words", []):
            cnt[s][w["item"]] += max(1, int(w.get("count") or 1))
    for i in TAX["imagery"]["items"]:
        df = sum(1 for s in ids if cnt[s][i["key"]] > 0)
        idf = math.log((N + 1) / (df + 1)) + 1
        add("imagery", i["key"], i["name"], "낱말 가중치", {s: math.log1p(cnt[s][i["key"]]) * idf for s in ids})
    L = m.lines
    add("expression", "calc_english", "영어 낱말 비율 (계산)", "계산", {s: _eng_ratio(L[s]) for s in ids})
    add("expression", "calc_repeat", "같은 줄 반복 비율 (계산)", "계산", {s: 1 - len(set(L[s])) / len(L[s]) for s in ids})
    add("expression", "calc_linelen", "줄당 평균 글자 수 (계산)", "계산", {s: float(np.mean([len(x) for x in L[s]])) for s in ids})
    X = np.array([[raw[s][(c["dom"], c["key"])] for c in cols] for s in ids])
    keep = X.std(0) > 1e-9
    cols = [c for c, k in zip(cols, keep) if k]
    X = X[:, keep]
    return (X - X.mean(0)) / X.std(0), cols


def sound_arrays(m: Materials):
    """소리 블록 행렬 (빠르기는 essentia 값을 70~160으로 접어 두 블록에 같이 씀)"""
    A = {k: np.stack([np.asarray(m.sound[s][k], dtype=float) for s in m.ids]) for k in SOUND_BLOCKS}
    bpm = []
    for i in range(len(m.ids)):
        fe = _fold(A["essentia"][i, 0])
        A["librosa"][i, -1] = fe; A["essentia"][i, 0] = fe
        bpm.append(float(fe))
    return A, bpm


def block_distances(m: Materials, round_to: int | None = 3):
    """블록 이름 → 곡×곡 거리(표준점수). 작업판 파일처럼 소수 셋째 자리로 반올림."""
    N = len(m.ids); iu = np.triu_indices(N, 1)

    def stdz(D):
        v = D[iu]; Z = (D - v.mean()) / v.std(); np.fill_diagonal(Z, 0)
        return Z

    A, _ = sound_arrays(m)
    Zl, cols = lyric_matrix(m)
    BL = {}
    for k in SOUND_BLOCKS:
        BL["소리 · " + k] = stdz(_cosd(_zcols(A[k])))
    for d in LYRIC_DOMS:
        idx = [j for j, c in enumerate(cols) if c["dom"] == d]
        BL["가사 · " + DOM_KO[d]] = stdz(_cosd(Zl[:, idx]))
    BL.update(v2_blocks(m, stdz))
    if round_to is not None:
        BL = {b: np.round(v, round_to) for b, v in BL.items()}
    return BL


def v2_missing(m: Materials) -> list[int]:
    """새 가사 분석이 없는 지도 곡"""
    v = m.lyrics_v2 or {}
    return [s for s in m.ids if s not in v]


def v2_blocks(m: Materials, stdz) -> dict:
    """새 가사 블록 5개. 지도 곡 모두에 분석이 있을 때만 만든다(하나라도 없으면 빈 dict: 비중을 주면 계산 쪽에서 알림)."""
    if not m.ids or v2_missing(m):
        return {}
    V = [m.lyrics_v2[s] for s in m.ids]
    N = len(V)
    cos = lambda k: 1 - (lambda X: X @ X.T)(np.stack([v["vecs"][k] for v in V]).astype(float))

    def z(D):
        D = D.copy(); np.fill_diagonal(D, 0); return stdz(D)
    out = {name: z(cos("kw_" + d)) for d, name in V2_KW.items()}
    A = np.array([[float(v["addressee"].get(t, 0)) for t in ADDRESSEE] for v in V])
    A = A / np.maximum(np.linalg.norm(A, axis=1, keepdims=True), 1e-9)
    st = [v["stage"] for v in V]
    SG = np.array([[0 if a == b and a != "해당 없음" else 0.5 if a == b else 1 for b in st] for a in st], float)
    sb = {"addressee": z(1 - A @ A.T), "situation": z(cos("situation")),
          "arc": z(sum(cos(k) for k in ("arc_start", "arc_end", "arc_shape")) / 3), "stage": z(SG)}
    out[V2_SIT] = stdz(sum(SIT_W[k] * sb[k] for k in SIT_W) / sum(SIT_W.values()))
    X = np.array([[2 * v["bright"]["overall"], v["bright"]["start"], v["bright"]["end"], v["bright"]["intensity"]] for v in V], float)
    out[V2_BRIGHT] = stdz(np.sqrt(((X[:, None, :] - X[None, :, :]) ** 2).sum(-1)))
    assert all(D.shape == (N, N) for D in out.values())
    return out


# ── 2. 공연 블록 ─────────────────────────────────────

def setlist_block(m: Materials):
    """같은 구역에서 함께 불린 정도 S, 두 곡 다 불린 쌍 표시 M, 곡별 불린 구역 수"""
    I = {s: i for i, s in enumerate(m.ids)}; N = len(m.ids)
    cnt = C.Counter(); ns = C.Counter()
    for _, sec in m.sections:
        sec = sorted(set(s for s in sec if s in I))
        for a in sec:
            ns[a] += 1
        for a, b in itertools.combinations(sec, 2):
            cnt[(a, b)] += 1; cnt[(b, a)] += 1
    S = np.zeros((N, N)); M = np.zeros((N, N))
    for i, a in enumerate(m.ids):
        for j, b in enumerate(m.ids):
            if i != j and ns[a] and ns[b]:
                M[i, j] = 1; S[i, j] = cnt.get((a, b), 0) / np.sqrt(ns[a] * ns[b])
    return S, M, np.array([ns[s] for s in m.ids], float)


# ── 3. 설정으로 섞기 · 무리 ───────────────────────────

def fuse(m: Materials, BL: dict, st: dict):
    """cluster_setting.py 와 같은 식. 돌려줌: F0(섞은 거리), lab(무리 번호, 큰 무리부터 0)"""
    ids = m.ids; N = len(ids); B = list(BL)
    Q = {b: np.clip(np.round(BL[b] * 40), -127, 127) / 40 for b in B}   # 작업판과 같은 양자화
    for b in B:
        np.fill_diagonal(Q[b], 0)
    AB = [b for b in B if b.startswith("소리")]; LB = [b for b in B if not b.startswith("소리")]
    sa = sum(st["w"].get(b, 0) for b in AB); sl = sum(st["w"].get(b, 0) for b in LB)
    w = {b: (st["w"].get(b, 0) / sa * st["mix"] / 100 if sa else 0) for b in AB}
    w.update({b: (st["w"].get(b, 0) / sl * (100 - st["mix"]) / 100 if sl else 0) for b in LB})
    num = np.zeros((N, N)); tot = 0
    for b in B:
        if w[b]:
            num += w[b] * Q[b]; tot += w[b]
    den = np.full((N, N), tot or 1.0)
    iu = np.triu_indices(N, 1)

    S, Mset, ns = setlist_block(m)
    SM = np.round(S * 250) / 250; SP = Mset.sum(1) > 0
    both = np.outer(SP, SP)
    ws = st.get("setw", 0)
    if ws > 0 and both[iu].any():
        acc = (1 - SM)[iu][both[iu]]; mu = acc.mean(); sd = acc.std() or 1
        f = np.minimum(1, ns / st.get("setT", 1)); wsp = ws * np.outer(f, f) * both
        num += wsp * (((1 - SM) - mu) / sd); den += wsp

    I = {s: i for i, s in enumerate(ids)}
    G = [[I[s] for s in g if s in I] for g in m.fan_groups]
    G = [g for g in G if len(g) >= 2]
    FIN = np.zeros(N, bool); SAME = np.zeros((N, N))
    for g in G:
        for a in g:
            FIN[a] = True
            for b2 in g:
                if a != b2:
                    SAME[a, b2] = 1
    wf = st.get("fgw", 0)
    if wf > 0 and G:
        fb = np.outer(FIN, FIN); fa = (1 - SAME)[iu][fb[iu]]; mu = fa.mean(); sd = fa.std() or 1
        num += wf * fb * (((1 - SAME) - mu) / sd); den += wf * fb

    F0 = num / den; np.fill_diagonal(F0, 0)
    for key, sign, wk in (("pins", -1, "pinw"), ("apart", +1, "apw")):
        if st.get(wk, 0) > 0:
            for a, b2 in st.get(key, []):
                if a in I and b2 in I and a != b2:
                    F0[I[a], I[b2]] += sign * st[wk]; F0[I[b2], I[a]] += sign * st[wk]

    # 평균 연결: 가장 가까운 두 묶음을 반복해서 합침 (작업판과 같은 순서)
    cl = [[i] for i in range(N)]; Dm = F0.copy().astype(float); np.fill_diagonal(Dm, np.inf)
    size = [1] * N; alive = list(range(N))
    while len(alive) > st["k"]:
        sub = Dm[np.ix_(alive, alive)]
        flat = np.argmin(np.where(np.triu(np.ones_like(sub, bool), 1), sub, np.inf))
        i, j = divmod(flat, len(alive)); a, b2 = alive[i], alive[j]
        na, nb = size[a], size[b2]
        Dm[a, :] = (Dm[a, :] * na + Dm[b2, :] * nb) / (na + nb); Dm[:, a] = Dm[a, :]; Dm[a, a] = np.inf
        cl[a] += cl[b2]; size[a] = na + nb; alive.remove(b2)
    groups = sorted([cl[a] for a in alive], key=len, reverse=True)
    lab = np.zeros(N, int)
    for ci, c in enumerate(groups):
        lab[c] = ci
    return F0, lab, ns


# ── 4. 좌표 · 비슷한 곡 · 섞는 비율 · 크기 ─────────────────

def layout(F0, seed=42):
    """UMAP 3D(±9) → 주성분 2축(±9). 같은 입력 · 같은 라이브러리 판이면 같은 결과."""
    import umap
    X = F0 - F0.min() + 1e-3; np.fill_diagonal(X, 0)
    Y = umap.UMAP(n_components=3, n_neighbors=12, min_dist=0.35, metric="precomputed", random_state=seed).fit_transform(X)
    Y = Y - Y.mean(0); Y = Y / np.abs(Y).max() * 9
    _, _, vt = np.linalg.svd(Y, full_matrices=False)
    Y2 = Y @ vt[:2].T; Y2 = Y2 / np.abs(Y2).max() * 9
    return Y, Y2


def align_to(Y, prev, ids, prev_ids):
    """이전 공개본 좌표에 맞춰 돌리기 · 뒤집기 · 옮기기 · 크기 맞추기(ID-18). 겹치는 곡으로 Procrustes."""
    pi = {s: i for i, s in enumerate(prev_ids)}
    common = [i for i, s in enumerate(ids) if s in pi]
    if len(common) < 3:
        return Y
    A = Y[common]; Bm = np.array([prev[pi[ids[i]]] for i in common])
    ma, mb = A.mean(0), Bm.mean(0); A0, B0 = A - ma, Bm - mb
    U, sv, Vt = np.linalg.svd(A0.T @ B0)
    R = U @ Vt
    s = sv.sum() / (A0 ** 2).sum()
    return (Y - ma) @ R * s + mb


def pair_cut(F0, pct):
    """전체 곡 쌍 거리(F0)에서 가까운 쪽 pct% 경계값"""
    iu = np.triu_indices(len(F0), 1)
    return float(np.percentile(np.asarray(F0)[iu], pct))


def neighbors(F0, lab, cb, k=15, pct=None, kmin=0):
    """비슷한 곡: 같은 무리 보정(cb)을 뺀 거리로 가까운 순.
    pct 를 주면 실제 거리(F0)가 전체 곡 쌍의 가까운 pct% 안쪽인 곡만 남기되, 가까운 순 kmin 곡은 늘 남긴다.
    pct 가 없으면 예전처럼 k 곡을 모두 채운다(작업판 · check_engine 과 같은 결과)."""
    N = len(lab)
    F = F0 - cb * ((lab[:, None] == lab[None, :]) & ~np.eye(N, dtype=bool))
    cut = pair_cut(F0, pct) if pct is not None else None
    out = []
    for i in range(N):
        order = [int(j) for j in np.argsort(F[i], kind="stable") if j != i][:k]
        if cut is not None:
            order = [j for r, j in enumerate(order) if r < kmin or F0[i, j] <= cut]
        out.append(order)
    return out


def edge_songs(F0, lab, pct):
    """경계 곡: 제 무리 곡들과의 평균 거리가 전체 곡 쌍의 가까운 pct% 기준보다 멀거나(own),
    다른 무리 곡들과의 평균 거리가 제 무리보다 가까운 곡. 혼자인 무리의 곡은 경계 곡으로 보지 않는다.
    돌려줌: (경계 여부 bool 배열, 이유 목록 'far' | 'closer_other' | None)"""
    N = len(lab); K = int(lab.max()) + 1
    cut = pair_cut(F0, pct)
    A = np.full((N, K), np.nan)
    for c in range(K):
        msk0 = lab == c
        for i in range(N):
            msk = msk0.copy(); msk[i] = False
            if msk.any():
                A[i, c] = F0[i, msk].mean()
    own = A[np.arange(N), lab]
    A2 = A.copy(); A2[np.arange(N), lab] = np.inf
    other = np.nanmin(A2, 1)
    why = []
    for i in range(N):
        if np.isnan(own[i]):
            why.append(None)
        elif other[i] < own[i]:
            why.append("closer_other")
        elif own[i] > cut:
            why.append("far")
        else:
            why.append(None)
    return np.array([w is not None for w in why]), why


def mix_ratios(F0, lab, T=0.1):
    """경계 곡 섞는 비율: 제 무리와 가장 가까운 다른 무리 평균 거리 차 → min(0.5, 시그모이드)"""
    N = len(lab); K = lab.max() + 1
    A = np.full((N, K), np.nan)
    for c in range(K):
        for i in range(N):
            msk = lab == c; msk[i] = False
            if msk.any():
                A[i, c] = F0[i, msk].mean()
    own = A[np.arange(N), lab]
    own = np.where(np.isnan(own), 0.0, own)   # 혼자인 무리: 제 무리 거리 0(작업판에는 없던 경우)
    A2 = A.copy(); A2[np.arange(N), lab] = np.inf
    nb = np.nanargmin(A2, 1); gap = A2[np.arange(N), nb] - own
    return nb, np.minimum(0.5, 1 / (1 + np.exp(gap / T))), own


def show_counts(m: Materials):
    """곡별로 불린 공연 수(구역이 아니라 공연 단위)"""
    shows = C.defaultdict(set)
    for show, sec in m.sections:
        for s in sec:
            shows[s].add(show)
    return {s: len(shows[s]) for s in m.ids}


def size_level(n_shows):
    """크기 1~4단계 (BD-20: 단독 콘서트 0 / 1~3 / 4~9 / 10+회). 숫자는 화면에 내보내지 않음."""
    return 1 if n_shows == 0 else 2 if n_shows <= 3 else 3 if n_shows <= 9 else 4


# ── 5. 진하기 (ID-13) ───────────────────────────────

MOOD_ENERGETIC = 18   # mood 블록 56개 중 'energetic' 자리 (audio_features_v1 names_mood)


def energy_levels(m: Materials):
    """진하기 1~3: 소리 힘참 점수(mood energetic)와 음량(LUFS)을 표준화해 평균 → 지도 곡 안에서 3등분.
    결합 지도 설정과 따로 계산하는 표시값(ID-13)."""
    v = np.array([[float(m.sound[s]["mood"][MOOD_ENERGETIC]), float(m.info[s]["lufs"])] for s in m.ids])
    z = (v - v.mean(0)) / v.std(0)
    sc = z.mean(1)
    t1, t2 = np.quantile(sc, [1 / 3, 2 / 3])
    return {s: (1 if x < t1 else 2 if x < t2 else 3) for s, x in zip(m.ids, sc)}


# ── 6. 가사 태그 ────────────────────────────────────

def lyric_tags(m: Materials):
    """곡마다 감정 최대 2 + 소재 1 (build_all.py lyrics_top 과 같은 식: 항목 · 낱말 가중치 중 표준점수 0.8 넘는 상위)"""
    Zl, cols = lyric_matrix(m)
    out = {}
    for i, s in enumerate(m.ids):
        tops = {}
        for d in ("emotion", "imagery"):
            jj = [j for j, c in enumerate(cols) if c["dom"] == d and c["kind"] in ("항목", "낱말 가중치")]
            o = sorted(jj, key=lambda j: -Zl[i, j])[:2]
            tops[d] = [cols[j]["name"] for j in o if Zl[i, j] > 0.8]
        out[s] = tops["emotion"][:2] + tops["imagery"][:1]
    return out

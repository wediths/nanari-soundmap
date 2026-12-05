"""새 가사 분석(분석가 PoC) 결과를 SOUND MAP 서버에 올린다 (2026-12-05)

읽는 곳(읽기만 함): 음악 큐레이션 프리뷰/poc_keyword/
  out/{id}.json            키워드(감정 · 가치관 · 표현만 씀)
  out_situation/{id}.json  말 거는 대상 · 처지 · 흐름(출발 · 도착 · 모양) · 이야기 단계
  out_bright/{id}.json     밝기
  emb/google__gemini-embedding-2.json  글 → 임베딩(새로 임베딩하지 않음. 캐시에 없는 글이 있으면 멈춤)

곡마다 올리는 것: 길이 1로 맞춘 벡터 7개(키워드 평균 3 · 처지 · 출발점 · 도착점 · 변화 모양), 대상 확신도, 단계, 밝기,
뽑은 결과 원본(parsed). 가사 원문은 올리지 않는다.

실행(맥):
  "음악 큐레이션 프리뷰/.venv/bin/python" pipeline/upload_lyrics_v2.py            # 운영 서버, 지도 곡 전부
  ... upload_lyrics_v2.py --server http://127.0.0.1:8791 --token-file 경로         # 로컬 시험 서버
  ... upload_lyrics_v2.py --only 165 167                                            # 몇 곡만
연결 키: 관리자 '곡 목록' 탭의 '맥 연결 키 만들기' → ~/.nanari-soundmap-token (add_song.py 와 같음)
"""
from __future__ import annotations

import argparse
import base64
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from add_song import TOKEN_FILE, Api  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
POC = ROOT.parent / "음악 큐레이션 프리뷰" / "poc_keyword"
EMB_MODEL = "google/gemini-embedding-2"
KW_DOMS = ["emotion", "value", "expression"]


def unit(v):
    v = np.asarray(v, dtype=float); n = np.linalg.norm(v)
    if not n:
        raise ValueError("길이 0 벡터")
    return v / n


def b64(v) -> str:
    return base64.b64encode(np.asarray(v, dtype="<f4").tobytes()).decode()


def song_payload(sid: int, E: dict) -> dict:
    kw = json.loads((POC / "out" / f"{sid}.json").read_text())
    si = json.loads((POC / "out_situation" / f"{sid}.json").read_text())
    br = json.loads((POC / "out_bright" / f"{sid}.json").read_text())
    for name, r in (("키워드", kw), ("상황 · 흐름", si), ("밝기", br)):
        if not r.get("ok"):
            raise ValueError(f"{name} 결과가 ok 가 아님")
    K, S, B = kw["parsed"], si["parsed"], br["parsed"]
    vecs = {}
    for d in KW_DOMS:
        ks = K[d]["keywords"]
        V = np.stack([unit(E[k["text"]]) for k in ks]); W = np.array([max(0.05, float(k["weight"])) for k in ks])
        vecs["kw_" + d] = unit((W[:, None] * V).sum(0))
    vecs["situation"] = unit(E[S["situation"]])
    for k in ("start", "end", "shape"):
        vecs["arc_" + k] = unit(E[S["arc"][k]])
    add = {}
    for a in S["addressees"]:
        add[a["type"]] = max(add.get(a["type"], 0.0), float(a["confidence"]))
    return {"vecs": {k: b64(v) for k, v in vecs.items()}, "addressee": add, "stage": S["story_stage"]["stage"],
            "bright": {k: float(B[k]) for k in ("overall", "start", "end", "intensity")},
            "parsed": {"keywords": K, "situation": S, "bright": B},
            "model": kw.get("model_used") or "", "embed_model": EMB_MODEL}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--server", default="https://soundmap-api.nanari.today")
    ap.add_argument("--token-file", default=str(TOKEN_FILE))
    ap.add_argument("--only", type=int, nargs="*")
    a = ap.parse_args()
    tf = Path(a.token_file)
    if not tf.exists():
        sys.exit(f"연결 키가 없습니다. 관리자 '곡 목록' 탭의 '맥 연결 키 만들기'로 받아 {tf} 에 저장합니다.")
    api = Api(a.server, tf.read_text().strip())
    st = api("GET", "/api/admin/lyrics-v2/status")
    # 기본: 지도 곡 전부(이미 있는 곡도 다시 올려 최신으로 맞춤)
    ids = a.only or st["ids"]
    no_file = [s for s in ids if not (POC / "out" / f"{s}.json").exists()]
    if no_file:
        print(f"분석 파일이 없어 건너뛰는 곡 {len(no_file)}개: {no_file}")
        ids = [s for s in ids if s not in no_file]
    print(f"서버 {a.server}: 지도 곡 {st['songs']}곡 중 새 분석 있는 곡 {st['ready']}곡. 올릴 곡 {len(ids)}곡")
    print("임베딩 캐시 읽는 중(약 230MB)...", flush=True)
    E = json.loads((POC / "emb" / (EMB_MODEL.replace("/", "__") + ".json")).read_text())
    ok = 0
    for i, s in enumerate(ids, 1):
        try:
            body = song_payload(s, E)
        except (KeyError, ValueError) as e:
            print(f"  {s}: 건너뜀 ({type(e).__name__}: {str(e)[:80]})"); continue
        api("POST", f"/api/admin/songs/{s}/lyrics-v2", body); ok += 1
        if i % 20 == 0 or i == len(ids):
            print(f"  {i}/{len(ids)}", flush=True)
    st = api("GET", "/api/admin/lyrics-v2/status")
    print(f"올렸습니다 {ok}곡. 지도 곡 {st['songs']}곡 중 새 분석 있는 곡 {st['ready']}곡"
          + (f", 없는 곡 {st['missing']}" if st["missing"] else " (모두 있음)"))


if __name__ == "__main__":
    main()

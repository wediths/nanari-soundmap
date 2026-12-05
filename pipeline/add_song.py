"""새 곡 하나의 지도 재료(소리 벡터 · 가사 채점)를 맥에서 만들어 SOUND MAP 서버에 올린다 (2026-12-04).

  cd nanari-soundmap
  ../음악\\ 큐레이션\\ 프리뷰/.venv/bin/python pipeline/add_song.py 곡번호
  ../음악\\ 큐레이션\\ 프리뷰/.venv/bin/python pipeline/add_song.py 곡번호 --file "/경로/곡.mp3"   # 음원을 못 찾을 때

준비
  - 관리자 "곡 목록" 탭의 "맥 연결 키 만들기"로 키를 받아 ~/.nanari-soundmap-token 에 저장(7일 동안 유효)
  - 가사 채점 키: 환경 변수 OPENROUTER_API_KEY (기존 260곡 채점과 같은 키 · 같은 모델 · 같은 지시문)
  - 음원: 맥 음악 보관함(Music 앱)에 넣어 둔다. 제목으로 찾는다.

하는 일
  1. 서버에서 이 곡이 추가 후보인지, 무엇이 이미 올라가 있는지 확인
  2. 음악 보관함에서 음원을 찾아 보여 주고 확인을 받음
  3. 소리 분석(CLAP · librosa · Essentia · EffNet, 기존 poc/analyze.py 와 같은 방법). 음원은 읽기만 하고 밖으로 보내지 않음
  4. 가사 채점(비용이 들므로 실행 전에 확인). 가사는 서버(음악 DB)에서 받아 채점 모델에 보냄
  5. 태그(긴 · 짧은 버전)와 가사 해설 만들기(비용 확인). 분석가 PoC 의 poc_keyword/display_new.py 를 그대로 부름
     (186곡과 같은 모델 · 지시문). 실패해도 소리 벡터 · 가사 채점은 그대로 두고, 다시 실행하면 실패한 단계부터 이어짐
  6. 결과만 서버에 올림. 하이라이트 입력과 "지도에 넣기"는 관리자 화면에서
옵션
  --server URL   기본 https://soundmap-api.nanari.today (맥 로컬 시험: http://127.0.0.1:8791)
  --yes          확인 질문을 모두 "예"로(가사 채점 · 태그 · 해설 비용 확인 포함)
  --redo         이미 올라간 재료도 다시 만들어 올림(태그 · 해설은 맥의 결과 파일도 지우고 새로 만듦)
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import unicodedata
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent                      # nanari-soundmap
CUR = ROOT.parent / "음악 큐레이션 프리뷰"                             # 분석 도구 · 모델 · 가사 채점 코드
MUSIC = Path.home() / "Music/Music/Media.localized/Music"             # 음악 보관함
TOKEN_FILE = Path.home() / ".nanari-soundmap-token"
AUDIO_EXT = {".mp3", ".m4a", ".flac", ".wav", ".aiff", ".aif"}
LYRICS_CAP = 3.0       # 이 명령으로 쓰는 가사 채점 비용 한도(누적, 장부 phase2/ledger_add.json)
EST_COST = 0.07        # 곡 하나 채점 예상 비용(기존 솔로곡 74곡 평균 약 $0.066)


# ── 서버 ─────────────────────────────────────────────

class Api:
    def __init__(self, base: str, token: str):
        self.base, self.token = base.rstrip("/"), token

    def __call__(self, method: str, path: str, body=None):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.base + path, data=data, method=method,
                                     headers={"Authorization": "Bearer " + self.token, "content-type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            try:
                msg = json.loads(e.read()).get("detail")
            except Exception:  # noqa: BLE001
                msg = e.reason
            if e.code == 401:
                msg = "연결 키가 없거나 만료됐습니다. 관리자 '곡' 탭에서 맥 연결 키를 새로 만들어 저장합니다."
            sys.exit(f"서버 오류 ({e.code}): {msg}")
        except urllib.error.URLError as e:
            sys.exit(f"서버에 연결하지 못했습니다: {e.reason}")


def read_token() -> str:
    t = os.environ.get("SOUNDMAP_TOKEN") or (TOKEN_FILE.read_text().strip() if TOKEN_FILE.exists() else "")
    if not t:
        sys.exit(f"연결 키가 없습니다. 관리자 '곡' 탭의 '맥 연결 키 만들기'로 받아 {TOKEN_FILE} 에 저장합니다.")
    return t


def ask(q: str, auto: bool) -> bool:
    if auto:
        print(q + " → 예(--yes)")
        return True
    return input(q + " [y/N] ").strip().lower() in ("y", "yes", "예", "ㅛ")


# ── 음원 찾기 ────────────────────────────────────────

def norm(s: str) -> str:
    s = unicodedata.normalize("NFC", s).lower()
    s = re.sub(r"\(.*?\)|\[.*?\]", " ", s)            # (feat. ..) (Inst.) 같은 괄호 빼고
    return re.sub(r"[^0-9a-z가-힣ぁ-ゟ゠-ヿ一-鿿]+", "", s)


def find_audio(title: str, album: str) -> list[Path]:
    want, alb = norm(title), norm(album)
    hits = []
    for p in MUSIC.rglob("*"):
        if p.suffix.lower() not in AUDIO_EXT or not p.is_file():
            continue
        name = norm(re.sub(r"^\d+-\d+\s+|^\d+\s+", "", p.stem))       # 앞의 트랙 번호(1-01 등) 빼고
        if not want or not name:
            continue
        if re.search(r"\((inst|instrumental|mr)\b", p.stem, re.I) and not re.search(r"inst|mr", title, re.I):
            continue                                                  # 반주 버전은 빼고
        if name == want or (len(want) >= 4 and want in name):
            score = (name == want) * 2 + (alb and alb in norm(p.parent.name)) * 1
            hits.append((score, p))
    return [p for _, p in sorted(hits, key=lambda x: (-x[0], str(x[1])))]


def pick_audio(c: dict, file: str | None, auto: bool) -> Path:
    if file:
        p = Path(file).expanduser()
        if not p.is_file():
            sys.exit(f"파일이 없습니다: {p}")
        return p
    hits = find_audio(c["title"], c["album"])
    if not hits:
        sys.exit(f"음악 보관함에서 '{c['title']}' 음원을 찾지 못했습니다. 보관함에 넣었는지 확인하거나 --file 로 경로를 줍니다.")
    if len(hits) == 1 or auto:
        p = hits[0]
        print(f"음원: {p.relative_to(MUSIC) if MUSIC in p.parents else p}")
        if not ask("이 음원으로 분석합니까?", auto):
            sys.exit("멈췄습니다. --file 로 경로를 줄 수 있습니다.")
        return p
    print("음원 후보가 여러 개입니다:")
    for i, p in enumerate(hits[:10], 1):
        print(f"  {i}. {p.relative_to(MUSIC)}")
    n = input("번호를 고릅니다(그만두려면 엔터): ").strip()
    if not n.isdigit() or not 1 <= int(n) <= min(10, len(hits)):
        sys.exit("멈췄습니다.")
    return hits[int(n) - 1]


# ── 소리 분석 (poc/analyze.py 와 같은 방법 · 같은 모델) ────────────

def analyze(sid: int, path: Path, title: str, redo: bool) -> tuple[dict, dict]:
    import numpy as np
    cache = CUR / "poc/out/cache" / f"{sid}.npz"
    keys = ["librosa", "essentia", "effnet", "mood", "instrument", "genre", "clap"]
    if cache.exists() and not redo:
        print("소리 분석: 맥에 저장해 둔 결과를 씁니다(poc/out/cache).")
        c = np.load(cache, allow_pickle=True)
        return {k: c[k] for k in keys}, json.loads(str(c["info"]))
    print("소리 분석 중(곡 하나에 1~3분)...", flush=True)
    import warnings
    warnings.filterwarnings("ignore")
    import librosa
    import torch
    import essentia
    essentia.log.warningActive = False
    essentia.log.infoActive = False
    import essentia.standard as es
    import laion_clap
    M = str(CUR / "models/essentia")
    effnet = es.TensorflowPredictEffnetDiscogs(graphFilename=f"{M}/discogs-effnet-bs64-1.pb", output="PartitionedCall:1")
    mood = es.TensorflowPredict2D(graphFilename=f"{M}/mtg_jamendo_moodtheme-discogs-effnet-1.pb", output="model/Sigmoid")
    inst = es.TensorflowPredict2D(graphFilename=f"{M}/mtg_jamendo_instrument-discogs-effnet-1.pb", output="model/Sigmoid")
    genre = es.TensorflowPredict2D(graphFilename=f"{M}/genre_discogs400-discogs-effnet-1.pb",
                                   input="serving_default_model_Placeholder", output="PartitionedCall:0")
    clap = laion_clap.CLAP_Module(enable_fusion=False, amodel="HTSAT-base", device="cpu")
    clap.load_ckpt(str(CUR / "models/clap/music_audioset_epoch_15_esc_90.14.pt"), verbose=False)
    clap.eval()
    KEYS = ["C", "C#", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B"]
    p = str(path)
    out = {}
    y, sr = librosa.load(p, sr=22050, mono=True)
    mf = librosa.feature.mfcc(y=y, sr=sr, n_mfcc=20)
    ch = librosa.feature.chroma_cqt(y=y, sr=sr)
    con = librosa.feature.spectral_contrast(y=y, sr=sr)
    sc = [f(y=y, sr=sr).mean() for f in (librosa.feature.spectral_centroid, librosa.feature.spectral_bandwidth, librosa.feature.spectral_rolloff)]
    tempo = float(np.atleast_1d(librosa.beat.beat_track(y=y, sr=sr)[0])[0])
    out["librosa"] = np.concatenate([mf.mean(1), mf.std(1), ch.mean(1), con.mean(1), sc,
                                     [librosa.feature.rms(y=y).mean(), librosa.feature.zero_crossing_rate(y).mean(), tempo]])
    a44 = es.MonoLoader(filename=p, sampleRate=44100)()
    bpm = es.RhythmExtractor2013()(a44)[0]
    key, scale, _ = es.KeyExtractor()(a44)
    dance = es.Danceability()(a44)[0]
    loud = es.LoudnessEBUR128()(es.StereoMuxer()(a44, a44))[2]
    dyn = es.DynamicComplexity()(a44)[0]
    k = KEYS.index(key) if key in KEYS else 0
    ang = 2 * np.pi * ((k * 7) % 12) / 12
    out["essentia"] = np.array([bpm, dance, loud, dyn, np.cos(ang), np.sin(ang), 1.0 if scale == "major" else 0.0])
    a16 = es.MonoLoader(filename=p, sampleRate=16000, resampleQuality=4)()
    emb = effnet(a16)
    out["effnet"], out["mood"], out["instrument"], out["genre"] = emb.mean(0), mood(emb).mean(0), inst(emb).mean(0), genre(emb).mean(0)
    y48, _ = librosa.load(p, sr=48000, mono=True)
    seg = 480000
    ch_ = np.stack([y48[i:i + seg] for i in range(0, len(y48) - seg, seg)]).astype("float32")
    with torch.no_grad():
        ce = clap.get_audio_embedding_from_data(x=ch_, use_tensor=False).mean(0)
    out["clap"] = ce / np.linalg.norm(ce)
    info = dict(song_id=sid, title=title, bpm_librosa=round(tempo, 1), bpm_essentia=round(float(bpm), 1),
                key=f"{key} {scale}", dance=round(float(dance), 2), lufs=round(float(loud), 1))
    cache.parent.mkdir(parents=True, exist_ok=True)
    np.savez(cache, info=json.dumps(info, ensure_ascii=False), **out)
    return out, info


# ── 가사 채점 (stage5_score120 과 같은 모델 · 지시문) ───────────────

def score_lyrics(sid: int, song: dict, redo: bool, auto: bool) -> dict:
    sys.path.insert(0, str(CUR / "lyrics"))
    sys.path.insert(0, str(CUR / "lyrics/taxonomy"))
    import lyr_api as L
    import stage5_score120 as S5
    out = CUR / "phase2/score_add" / f"{sid}.json"
    if out.exists() and not redo:
        print("가사 채점: 맥에 저장해 둔 결과를 씁니다(phase2/score_add).")
        r = json.loads(out.read_text())
    else:
        if out.exists():
            out.unlink()
        if not os.environ.get("OPENROUTER_API_KEY"):
            sys.exit("가사 채점 키(OPENROUTER_API_KEY)가 환경 변수에 없습니다.")
        budget = L.Budget(CUR / "phase2/ledger_add.json", LYRICS_CAP)
        if not budget.ok():
            sys.exit(f"이 명령의 가사 채점 비용 한도(${LYRICS_CAP})에 닿았습니다. 지금까지 ${budget.spent:.2f}.")
        if not ask(f"가사 채점에 약 ${EST_COST:.2f} 듭니다({S5.MODEL}, 지금까지 이 명령으로 ${budget.spent:.2f} 사용). 진행합니까?", auto):
            sys.exit("멈췄습니다.")
        print("가사 채점 중(1~2분)...", flush=True)
        r = L.call(S5.MODEL, "lyrics_features_v2", S5.SCHEMA, S5.SYSTEM, S5.prompt(song), out, budget, "medium", 32000)
        print(f"  비용 ${r.get('cost', 0):.3f}")
    if not r.get("ok"):
        sys.exit("가사 채점에 실패했습니다. 다시 실행하면 한 번 더 시도합니다.")
    return {"parsed": r["parsed"], "lines": song["lines"], "taxonomy": "v2", "model": r.get("model_used") or ""}


# ── 태그 · 가사 해설 (분석가 PoC display_new.py: 186곡과 같은 모델 · 지시문) ──

def make_display(sid: int, song: dict, need: dict, redo: bool, auto: bool, api) -> list[str]:
    """만들어 올리고, 못 한 것의 이름을 돌려준다(빈 목록이면 다 됨). 소리 · 가사 채점과 따로 움직임"""
    sys.path.insert(0, str(CUR / "poc_keyword"))
    import display_new as D
    from upload_tags import read, read_desc
    names = {"tags": "태그", "desc": "가사 해설"}
    ready = all(D._paths(sid)[k].exists() for k in D._paths(sid)) and not redo
    if ready:
        print("태그 · 해설: 맥에 저장해 둔 결과를 씁니다(poc_keyword).")
    else:
        if not os.environ.get("OPENROUTER_API_KEY"):
            print("태그 · 해설: 키(OPENROUTER_API_KEY)가 환경 변수에 없어 건너뜁니다.")
            return [names[k] for k in need if need[k]]
        if not D.BUDGET.ok():
            print(f"태그 · 해설: 비용 한도(${D.BUDGET.cap})에 닿아 건너뜁니다. 지금까지 ${D.BUDGET.spent:.2f}.")
            return [names[k] for k in need if need[k]]
        if not ask(f"태그(긴 · 짧은 버전)와 가사 해설 만들기에 약 ${D.EST_COST:.2f} 듭니다({D.MODEL}, 지금까지 ${D.BUDGET.spent:.2f} 사용). 진행합니까?", auto):
            print("태그 · 해설은 건너뜁니다(소리 벡터 · 가사 채점은 그대로).")
            return [names[k] for k in need if need[k]]
        print("태그 · 해설 만드는 중(키워드 → 상황 → 태그 긴 · 짧은 → 해설, 2~4분)...", flush=True)
        r = D.run(sid, {"title": song["title"], "album": song["album"], "year": song["year"], "lines": song["lines"]},
                  redo=redo, log=print)
        print(f"  비용 ${r['cost']:.3f}")
        if r["failed"]:
            print("  실패한 단계: " + ", ".join(r["failed"]) + ". 다시 실행하면 그 단계부터 이어집니다.")
    left = []
    for k in ("tags", "desc"):
        if not need[k]:
            continue
        try:
            if k == "tags":
                full, model = read("full", sid)
                short, _ = read("short", sid)
                body, path = {"full": full, "short": short, "model": model}, "tags"
            else:
                body, path = read_desc(sid), "lyric-desc"
        except (OSError, KeyError, ValueError):
            left.append(names[k]); continue
        api("POST", f"/api/admin/songs/{sid}/{path}", body)
        print("가사 해설을 올렸습니다." if k == "desc" else "태그를 올렸습니다.")
    return left


# ── 실행 ─────────────────────────────────────────────

def main():
    ap = argparse.ArgumentParser(description="새 곡의 소리 벡터 · 가사 채점을 만들어 SOUND MAP 서버에 올립니다.")
    ap.add_argument("song_id", type=int)
    ap.add_argument("--file")
    ap.add_argument("--server", default=os.environ.get("SOUNDMAP_SERVER", "https://soundmap-api.nanari.today"))
    ap.add_argument("--yes", action="store_true")
    ap.add_argument("--redo", action="store_true")
    a = ap.parse_args()
    api = Api(a.server, read_token())

    cands = {c["song_id"]: c for c in api("GET", "/api/admin/candidates")["candidates"]}
    c = cands.get(a.song_id)
    if not c:
        sys.exit(f"{a.song_id}번은 추가 후보가 아닙니다(이미 지도에 있거나, 다른 판 · 반주 · 뺀 곡). 관리자 '곡' 탭에서 번호를 확인합니다.")
    print(f"{a.song_id}번  {c['title']}  ({c['album']}, {c['release_date']}, {'그룹' if c['kind'] == 'group' else '솔로'})")
    need_sound, need_lyr = a.redo or not c["sound"], a.redo or not c["lyrics"]
    # 예전 서버(태그 · 해설 유무를 안 주는)면 c.get 이 None → 만들어 올림
    need_disp = {"tags": a.redo or not c.get("tags"), "desc": a.redo or not c.get("desc")}
    if not need_sound and not need_lyr and not any(need_disp.values()):
        print("소리 벡터 · 가사 채점 · 태그 · 해설이 모두 올라가 있습니다. 관리자 화면에서 하이라이트를 넣고 '지도에 넣기'를 누릅니다(다시 만들려면 --redo).")
        return

    lyr = None
    if need_lyr or any(need_disp.values()):
        t = api("GET", f"/api/admin/songs/{a.song_id}/lyrics-text")
        if len(t["lines"]) < 3:
            sys.exit("가사가 3줄보다 짧아 채점하지 않습니다(연주곡이면 지도에 넣지 않는 쪽을 권합니다).")
        if sum(bool(re.search(r"[ぁ-ゟ゠-ヿ]", x)) for x in t["lines"]) > len(t["lines"]) / 3:
            sys.exit("일본어 가사입니다. 기존 일본어 곡은 번역한 뒤 채점했으므로(stage6_translate21) 이 명령으로는 채점 · 태그 · 해설을 만들지 않습니다.")
        lyr = {"song_id": a.song_id, "title": t["title"], "album": t["album"], "year": t["year"], "lines": t["lines"]}

    if need_sound:
        path = pick_audio(c, a.file, a.yes)
        blocks, info = analyze(a.song_id, path, c["title"], a.redo)
        body = {"blocks": {k: [float(x) for x in blocks[k]] for k in ("clap", "librosa", "mood", "instrument", "essentia", "effnet")},
                "info": {k: info[k] for k in ("lufs", "bpm_librosa", "bpm_essentia", "key", "dance") if k in info},
                "analyzer": "poc-cache (CLAP · librosa · essentia · EffNet)"}
        api("POST", f"/api/admin/songs/{a.song_id}/sound", body)
        print("소리 벡터를 올렸습니다.")

    if need_lyr:
        body = score_lyrics(a.song_id, lyr, a.redo, a.yes)
        api("POST", f"/api/admin/songs/{a.song_id}/lyrics", body)
        print("가사 채점을 올렸습니다.")

    disp_left = make_display(a.song_id, lyr, need_disp, a.redo, a.yes, api) if any(need_disp.values()) else []

    c = {x["song_id"]: x for x in api("GET", "/api/admin/candidates")["candidates"]}[a.song_id]
    left = [n for k, n in (("sound", "소리 벡터"), ("lyrics", "가사 채점"), ("highlight", "하이라이트")) if not c[k]]
    print("남은 것: " + (", ".join(left) + " → 관리자 '곡' 탭에서 입력" if left else "없음 → 관리자 '곡' 탭에서 '지도에 넣기'"))
    if disp_left:
        print(f"태그 · 해설 중 못 올린 것: {', '.join(disp_left)} → 같은 명령을 다시 실행하면 실패한 단계부터 이어집니다"
              "(지도에 넣는 데는 필요 없음. 없으면 곡 정보에 태그 · 해설이 비어 보임).")
    print("태그 · 해설은 '지도에 넣기' 뒤 지도 탭에서 계산하고 공개 탭에서 공개할 때 사이트에 같이 나갑니다."
          " 이미 공개된 곡의 태그 · 해설만 바꾼 경우에는 '공개' 탭의 '사이트 반영 대기'에서 '사이트에 반영'을 누릅니다.")


if __name__ == "__main__":
    main()

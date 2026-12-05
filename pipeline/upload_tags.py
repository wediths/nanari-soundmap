"""곡 패널 태그(분석가 PoC)를 SOUND MAP 서버에 올린다 (2026-12-05)

읽는 곳(읽기만 함): 음악 큐레이션 프리뷰/poc_keyword/
  out_tags_full/{id}.json   긴 버전(화면용)    parsed = {tags: [2~3개], reason}
  out_tags_short/{id}.json  짧은 버전(저장만)
  (out_tags/ · out_tags_v1/ 은 12곡 시험분이라 쓰지 않음)

올린 뒤 사이트에 보이게 하려면: 관리자 '하이라이트 · 태그' 탭의 '태그를 사이트에 반영'(지도 계산 없이 태그만 바꿈)
또는 다음 지도 계산 때 같이 들어간다.

실행(맥, 표준 라이브러리만 씀):
  python3 pipeline/upload_tags.py                                                  # 운영 서버, 지도 곡 전부
  python3 pipeline/upload_tags.py --server http://127.0.0.1:8791 --token-file 경로  # 로컬 시험 서버
  python3 pipeline/upload_tags.py --only 165 167                                    # 몇 곡만
연결 키: 관리자 '곡 목록' 탭의 '맥 연결 키 만들기' → ~/.nanari-soundmap-token (add_song.py 와 같음)
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from add_song import TOKEN_FILE, Api  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
POC = ROOT.parent / "음악 큐레이션 프리뷰" / "poc_keyword"


def read(kind: str, sid: int) -> dict:
    r = json.loads((POC / f"out_tags_{kind}" / f"{sid}.json").read_text())
    if not r.get("ok"):
        raise ValueError(f"{kind}: ok 가 아님")
    p = r["parsed"]
    return {"tags": p["tags"], "reason": p.get("reason") or ""}, r.get("model_used") or ""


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
    st = api("GET", "/api/admin/tags")
    ids = a.only or st["ids"]
    print(f"서버 {a.server}: 지도 곡 {st['songs']}곡 중 태그 있는 곡 {st['ready']}곡. 올릴 곡 {len(ids)}곡")
    ok, skip = 0, []
    for i, s in enumerate(ids, 1):
        try:
            full, model = read("full", s)
            short, _ = read("short", s)
        except (OSError, KeyError, ValueError) as e:
            skip.append(s); print(f"  {s}: 건너뜀 ({type(e).__name__}: {str(e)[:80]})"); continue
        api("POST", f"/api/admin/songs/{s}/tags", {"full": full, "short": short, "model": model}); ok += 1
        if i % 40 == 0 or i == len(ids):
            print(f"  {i}/{len(ids)}", flush=True)
    st = api("GET", "/api/admin/tags")
    print(f"올렸습니다 {ok}곡{f', 건너뛴 곡 {skip}' if skip else ''}. 지도 곡 {st['songs']}곡 중 태그 있는 곡 {st['ready']}곡"
          + (f", 없는 곡 {st['missing']}" if st["missing"] else " (모두 있음)"))
    print("사이트에 보이게 하려면 관리자 '하이라이트 · 태그' 탭에서 '태그를 사이트에 반영'을 누릅니다.")


if __name__ == "__main__":
    main()

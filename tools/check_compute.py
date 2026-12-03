"""DB 재료만으로 지도를 다시 계산해 공개본(판)과 같은지 본다. 서버 컨테이너 안에서 실행.

  docker compose exec soundmap-api python tools/check_compute.py            # 지금 공개 중인 판, 첫 설정
  docker compose exec soundmap-api python tools/check_compute.py --snapshot 3 --setting 1

좌표 밖의 값(무리 · 비슷한 곡 · 섞는 비율 · 크기 · 진하기)은 같아야 한다. 좌표는 참고로만 보여 준다.
무리 글자는 판마다 붙이는 이름이라, 곡을 나눈 모양이 같은지(무리 번호 ↔ 글자가 하나씩 맞는지)로 본다.
"""
import argparse
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from server import engine as E  # noqa: E402
from server.materials import connect, load, status  # noqa: E402


def knn_overlap(a, b, k=10):
    def knn(Z):
        D = ((Z[:, None] - Z[None]) ** 2).sum(-1); np.fill_diagonal(D, np.inf)
        return np.argsort(D, 1)[:, :k]
    return float(np.mean([len(set(x) & set(y)) / k for x, y in zip(knn(a), knn(b))]))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--snapshot", type=int)
    ap.add_argument("--setting", type=int)
    a = ap.parse_args()
    with connect() as c:
        st = status(c)
        print(f"재료: 지도 곡 {st['songs']}, 계산 가능 {st['ready']}" + (f", 빠진 것 {st['missing']}" if st["missing"] else ""))
        sid = a.snapshot or (c.execute("SELECT snapshot_id FROM sm.publish_log ORDER BY id DESC LIMIT 1").fetchone() or [None])[0]
        if not sid:
            sys.exit("비교할 판이 없습니다(--snapshot).")
        snap = c.execute("SELECT data FROM sm.snapshots WHERE id = %s", (sid,)).fetchone()[0]
        row = c.execute("SELECT id, name, data FROM sm.settings WHERE (%s::int IS NULL OR id = %s) ORDER BY id LIMIT 1",
                        (a.setting, a.setting)).fetchone()
        m = load(c)
    print(f"비교: 판 {sid} ({snap['version']['label']}) ← 설정 {row[0]} ({row[1]}), 곡 {len(m.ids)}")
    stg = row[2]
    t0 = time.time()
    BL = E.block_distances(m)
    F0, lab, _ = E.fuse(m, BL, stg)
    Y, Y2 = E.layout(F0)
    nb = E.neighbors(F0, lab, stg["cb"])
    mw, mr, _ = E.mix_ratios(F0, lab)
    sc = E.show_counts(m)
    en = E.energy_levels(m)
    print(f"계산 {time.time() - t0:.1f}초")

    S = {s["id"]: s for s in snap["songs"]}
    ok = True

    def report(name, good, detail):
        nonlocal ok
        ok &= bool(good)
        print(f"{'같음' if good else '다름'}  {name}: {detail}")

    report("곡 목록", set(m.ids) == set(S), f"계산 {len(m.ids)} / 판 {len(S)}")
    ids = [s for s in m.ids if s in S]
    I = {s: i for i, s in enumerate(m.ids)}
    pairs = {(int(lab[I[s]]), S[s]["cluster"]) for s in ids}
    n2l = dict(pairs)
    report("무리 나눔", len(pairs) == len(set(lab)) == len(set(n2l.values())), f"무리 {len(set(lab))}개, 번호-글자 짝 {len(pairs)}개")
    # 좌표(UMAP)는 컴퓨터 · 수치 라이브러리마다 소수 끝자리가 달라 같은 값이 나오지 않는다.
    # 같은지 대신, 공개본에 맞춰 돌린 뒤 얼마나 가까운지와 가까운 곡 10개가 얼마나 겹치는지를 알려 준다(판정에 넣지 않음).
    P = np.array([S[s]["p"] for s in ids]); Yc = Y[[I[s] for s in ids]]
    A = E.align_to(Yc, P, ids, ids)
    print(f"참고  3D 좌표: 그대로 최대 차이 {np.abs(Yc - P).max():.3f}, 맞춰 돌린 뒤 평균 {np.abs(A - P).mean():.3f} · 최대 {np.abs(A - P).max():.3f}"
          f" (범위 ±9), 가까운 곡 10개 겹침 {knn_overlap(A, P):.0%}")
    k = len(S[ids[0]]["near"])
    same = sum([m.ids[j] for j in nb[I[s]][:k]] == S[s]["near"] for s in ids)
    report(f"비슷한 곡 {k}개(순서까지)", same == len(ids), f"{same}/{len(ids)}곡 같음")
    bad = [s for s in ids if S[s]["mix"] and (n2l.get(int(mw[I[s]])) != S[s]["mix"]["with"]
                                             or abs(round(float(mr[I[s]]), 3) - S[s]["mix"]["ratio"]) > 1e-9)]
    nomix = [round(float(mr[I[s]]), 3) for s in ids if not S[s]["mix"]]
    report("섞는 무리 · 비율", not bad, f"다른 곡 {bad[:10]}" + (f" (판에 섞기 없는 곡 {len(nomix)}개, 계산 비율 최대 {max(nomix)})" if nomix else ""))
    same = sum(E.size_level(sc[s]) == S[s]["size"] for s in ids)
    report("크기 단계", same == len(ids), f"{same}/{len(ids)}곡 같음")
    same = sum(en[s] == S[s]["energy"] for s in ids)
    report("진하기", same == len(ids), f"{same}/{len(ids)}곡 같음")
    print("\n결과:", "모두 같음" if ok else "다른 항목 있음")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())

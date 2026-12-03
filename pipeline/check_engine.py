"""서버 계산 엔진(server/engine.py) 일치 검사: 맥의 원재료로 다시 계산해 6차 설정 결과와 비교한다.

  ../음악\ 큐레이션\ 프리뷰/.venv/bin/python pipeline/check_engine.py

비교: 블록 거리 11개 · 섞은 거리(F0) · 무리 · 3D/2D 좌표 · 비슷한 곡 15 · 섞는 비율 · 크기 단계
"""
import json, sys
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from server import engine as E  # noqa: E402

CUR = ROOT.parent / '음악 큐레이션 프리뷰'
S4 = CUR / 'step4' / 'out'
LT = CUR / 'lyrics' / 'taxonomy'


def load_materials():
    fd = json.load(open(S4 / 'fusion_data_all.json', encoding='utf-8'))
    ids = [s['id'] for s in fd['songs']]
    sound = {}
    for s in ids:
        c = np.load(CUR / 'poc' / 'out' / 'cache' / f'{s}.npz', allow_pickle=True)
        sound[s] = {k: np.asarray(c[k], dtype=float) for k in E.SOUND_BLOCKS}
    P, lines = {}, {}
    for d, sj in [(LT / 'out/score120', LT / 'out/songs120.json'), (LT / 'out/score21', LT / 'out/songs21.json'),
                  (CUR / 'phase2/score_solo', CUR / 'phase2/songs_solo74.json')]:
        for k, v in json.loads(sj.read_text()).items():
            lines[int(k)] = v['lines']
        for f in d.glob('*.json'):
            r = json.loads(f.read_text())
            if r.get('ok'):
                P[int(f.stem)] = r['parsed']
    tax = json.loads((LT / 'taxonomy_v2.json').read_text())['domains']
    title2id = {s['title']: s['id'] for s in fd['songs']}
    secs = [(sec['공연'], [title2id[t] for t in sec['곡']]) for sec in json.load(open(S4 / 'setlist_sections_all.json'))['sections']]
    fg = [[ids[i] for i in g['idx']] for g in json.load(open(S4 / 'fan_groups_all.json'))['groups']]
    return fd, E.Materials(ids=ids, sound=sound, lyrics={s: P[s] for s in ids}, lines={s: lines[s] for s in ids},
                           taxonomy=tax, sections=secs, fan_groups=fg)


def main():
    fd, m = load_materials()
    st = json.load(open(S4 / 'setting6.json'))
    ok = True

    def report(name, good, detail):
        nonlocal ok
        ok &= bool(good)
        print(f"{'같음' if good else '다름'}  {name}: {detail}")

    BL = E.block_distances(m)
    worst = max(float(np.abs(BL[b] - np.array(fd['D'][b])).max()) for b in BL)
    report('블록 거리 11개', worst < 1.5e-3, f'최대 차이 {worst:.4f}')

    F0, lab, _ = E.fuse(m, BL, st)
    F0r = np.load(S4 / 'F0_setting6.npy'); labr = np.load(S4 / 'lab_setting6.npy')
    report('섞은 거리 F0', np.abs(F0 - F0r).max() < 1e-9, f'최대 차이 {np.abs(F0 - F0r).max():.2e}')
    report('무리 186곡', (lab == labr).all(), f'다른 곡 {(lab != labr).sum()}')

    Y, Y2 = E.layout(F0)
    co = {s['id']: s['p'] for s in json.load(open(S4 / 'coords_setting6_3d.json'))['songs']}
    P3 = np.array([co[s] for s in m.ids])
    d3 = np.abs(Y - P3).max()
    report('3D 좌표', d3 < 2e-3, f'최대 차이 {d3:.4f} (파일은 소수 셋째 자리)')
    wf = json.load(open(S4 / 'wf_data_setting6.json'))
    P2 = np.array([[r[4], r[5]] for r in wf])
    d2 = np.abs(Y2 - P2).max()
    report('2D 좌표', d2 < 2e-3, f'최대 차이 {d2:.4f}')
    Ya = E.align_to(Y + 0.0, P3 @ np.array([[0, -1, 0], [1, 0, 0], [0, 0, 1]]), m.ids, m.ids)  # 90도 돌린 지도에 맞추기 시험
    report('이전 지도에 맞춰 돌리기', np.abs(Ya - P3 @ np.array([[0, -1, 0], [1, 0, 0], [0, 0, 1]])).max() < 5e-3, '90도 돌린 좌표에 다시 맞춤')

    nb = E.neighbors(F0, lab, st['cb'])
    same = sum(nb[i] == wf[i][7] for i in range(len(nb)))
    report('비슷한 곡 15개(순서까지)', same == len(nb), f'{same}/{len(nb)}곡 같음')

    mw, mr, _ = E.mix_ratios(F0, lab)
    cm = {r['song_id']: r for r in json.load(open(S4 / 'song_colors_setting6.json'))['songs']}
    dm = max(abs(round(float(mr[i]), 3) - cm[s]['mix']) for i, s in enumerate(m.ids))
    wm = sum(E.LETTERS[mw[i]] != cm[s]['mix_with'] for i, s in enumerate(m.ids))
    report('섞는 비율 · 섞을 무리', dm < 1e-9 and wm == 0, f'비율 최대 차이 {dm}, 섞을 무리 다른 곡 {wm}')

    sc = E.show_counts(m)
    sz = [E.size_level(sc[s]) for s in m.ids]
    same = sum(sz[i] - 1 == wf[i][9] for i in range(len(sz)))
    report('크기 단계', same == len(sz), f'{same}/{len(sz)}곡 같음')

    print('\n결과:', '모두 같음' if ok else '다른 항목 있음')
    return 0 if ok else 1


if __name__ == '__main__':
    raise SystemExit(main())

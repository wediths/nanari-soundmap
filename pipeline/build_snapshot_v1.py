"""SOUND MAP 공개본(snapshot) v1 만들기 — 6차 설정(그룹 + 솔로, 186곡) 기준.

읽는 것 (모두 읽기 전용):
  - 큐레이션 작업 결과: step4/out/coords_setting6_3d.json, clusters_setting6.json, F0_setting6.npy, fusion_data_all.json
  - 디자이너 전달 CSV: 무리 · 섞을 무리 · 섞는 비율 · 동그라미 크기 단계
  - 소리 특징: poc/out/features141.npz + features_solo74.npz (mood energetic), info141/info_solo74 (lufs)
  - 하이라이트: pipeline/data/highlights_import_2026-12-03.txt (고르기 페이지 1회 이전본)
  - 스트리밍 링크: 음악 DB(nanari-music-postgres) song.links — select만 함

쓰는 것: pipeline/out/snapshot_v1.json (형식은 docs/공개본_형식_v1.md)

사용: .venv/bin/python pipeline/build_snapshot_v1.py [--no-db]
"""
import csv, json, subprocess, sys, datetime as dt
from pathlib import Path
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from server.snapshot import check as check_snapshot  # 서버가 받을 때와 같은 검사

HERE = Path(__file__).resolve().parent
CUR = HERE.parent.parent / '음악 큐레이션 프리뷰'
S4 = CUR / 'step4' / 'out'
POC = CUR / 'poc' / 'out'
CSV02 = CUR / 'brand' / '디자이너_전달_2026-12-03' / '02_곡별_무리_색_데이터.csv'
HL = HERE / 'data' / 'highlights_import_2026-12-03.txt'
OUT = HERE / 'out' / 'snapshot_v1.json'

SITE = {'melon': 'melon', 'genie music': 'genie', 'genie': 'genie', 'bugs': 'bugs', 'flo': 'flo',
        'youtube music': 'ytmusic', 'spotify': 'spotify', 'apple music': 'apple'}
N_NEAR = 10


def load():
    fd = json.load(open(S4 / 'fusion_data_all.json', encoding='utf-8'))
    co = json.load(open(S4 / 'coords_setting6_3d.json', encoding='utf-8'))
    cl = json.load(open(S4 / 'clusters_setting6.json', encoding='utf-8'))
    F0 = np.load(S4 / 'F0_setting6.npy')
    lab = np.load(S4 / 'lab_setting6.npy')
    rows = {int(r['곡 번호']): r for r in csv.DictReader(open(CSV02, encoding='utf-8-sig'))}
    return fd, co, cl, F0, lab, rows


def energy_levels(ids):
    """임시 진하기(3단계): mood energetic 점수와 음량(LUFS)을 표준화해 평균 → 3분위. 기준은 사용자 확인 전."""
    a = np.load(CUR / 'audio' / 'export' / 'audio_features_v1.npz', allow_pickle=True)
    ie = list(a['names_mood']).index('energetic')
    val = {}
    for feat, info in (('features141.npz', 'info141.json'), ('features_solo74.npz', 'info_solo74.json')):
        f = np.load(POC / feat, allow_pickle=True)
        inf = json.load(open(POC / info, encoding='utf-8'))
        for k, r in enumerate(inf):
            val[r['song_id']] = (float(f['mood'][k, ie]), float(r['lufs']))
    m = np.array([val[i] for i in ids])
    z = (m - m.mean(0)) / m.std(0)
    s = z.mean(1)
    t1, t2 = np.quantile(s, [1 / 3, 2 / 3])
    return {i: (1 if v < t1 else 2 if v < t2 else 3) for i, v in zip(ids, s)}


def highlights():
    out = {}
    for ln in open(HL, encoding='utf-8'):
        if not ln.strip() or ln.startswith('#'):
            continue
        sid, kind, vid, st, en = ln.split()
        out[int(sid)] = {'type': kind, 'video': vid, 'start': int(st), 'end': None if en == '-' else int(en)}
    return out


def links(ids):
    q = ("copy (select s.song_id, e->>'site_en', e->>'url' from song s, jsonb_array_elements(s.links::jsonb) e "
         f"where s.song_id in ({','.join(map(str, ids))})) to stdout with csv")
    r = subprocess.run(['docker', 'exec', '-i', 'nanari-music-postgres', 'psql', '-U', 'music_admin', '-d', 'nanari_music',
                        '-q', '-v', 'ON_ERROR_STOP=1', '-c', 'set default_transaction_read_only = on', '-c', q],
                       capture_output=True, text=True)
    if r.returncode:
        raise SystemExit('음악 DB 읽기 실패: ' + r.stderr[:300])
    out = {}
    for sid, site, url in csv.reader(r.stdout.splitlines()):
        k = SITE.get((site or '').strip().lower())
        if k and url:
            out.setdefault(int(sid), {}).setdefault(k, url)
    return out


def main():
    use_db = '--no-db' not in sys.argv
    fd, co, cl, F0, lab, rows = load()
    S = fd['songs']; N = len(S); ids = [s['id'] for s in S]
    pos = {s['id']: s for s in co['songs']}
    assert len(pos) == N == len(rows), (len(pos), N, len(rows))

    # 무리: 번호(작업판 0~9) → 글자(A~J). CSV와 좌표 파일의 글자가 같은지 확인
    num2let = {}
    for i, s in enumerate(S):
        let = rows[s['id']]['무리']
        assert let == pos[s['id']]['cluster'], ('무리 불일치', s['id'])
        num2let.setdefault(int(lab[i]), let)
        assert num2let[int(lab[i])] == let
    clusters = {}
    for r in rows.values():
        c = clusters.setdefault(r['무리'], {'id': r['무리'], 'name': r['무리 느낌'], 'color_note': r['색 방향'],
                                           'color': r['와이어프레임 예시 색'], 'color_dark': None, 'n': 0})
        c['n'] += 1

    # 비슷한 곡: 최종 거리에서 같은 무리 보정(cb)까지 뺀 값으로 가까운 순 (샘플 앱과 같은 식)
    cb = cl['setting'].get('cb', 0)
    F = F0 - cb * ((lab[:, None] == lab[None, :]) & ~np.eye(N, dtype=bool))
    np.fill_diagonal(F, np.inf)

    en = energy_levels(ids)
    hl = highlights()
    lk = links(ids) if use_db else {}

    songs = []
    for i, s in enumerate(S):
        r = rows[s['id']]; ly = fd['lyrics_top'][i]
        tags = (ly.get('감정') or [])[:2] + (ly.get('소재') or [])[:1]
        songs.append({
            'id': s['id'], 'title': s['title'], 'album': s['album'], 'year': s['year'],
            'kind': 'solo' if s['solo'] else 'group', 'artist': s['group'],
            'cluster': r['무리'],
            'mix': {'with': r['섞을 무리'], 'ratio': round(float(r['섞는 비율(0~0.5)']), 3)} if r['섞을 무리'] else None,
            'energy': en[s['id']],
            'size': int(r['동그라미 크기 단계'].split()[0]),
            'p': pos[s['id']]['p'],
            'p2': [round(float(r['지도 x']), 3), round(float(r['지도 y']), 3)],
            'near': [ids[j] for j in np.argsort(F[i])[:N_NEAR]],
            'tags': tags,
            'highlight': hl.get(s['id']),
            'links': lk.get(s['id'], {}),
        })

    now = dt.datetime.now(dt.timezone(dt.timedelta(hours=9))).isoformat(timespec='seconds')
    snap = {
        'schema': 'soundmap.snapshot/1',
        'version': {'label': co['setting'], 'created_at': now, 'source': 'step4 6차 설정 + 디자이너 전달 CSV 2026-12-03',
                    'setting': cl['setting'], 'layout': co.get('note'), 'energy_rule': 'provisional-tertile(mood.energetic, lufs)'},
        'clusters': [clusters[k] for k in sorted(clusters)],
        'songs': songs,
    }
    errs = check_snapshot(snap)
    if errs:
        raise SystemExit('형식 검사 실패:\n' + '\n'.join(errs))
    OUT.parent.mkdir(exist_ok=True)
    json.dump(snap, open(OUT, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    miss_hl = [s['id'] for s in songs if not s['highlight']]
    miss_lk = [s['id'] for s in songs if not s['links']]
    print(f"songs {len(songs)}  clusters {len(clusters)}  size {OUT.stat().st_size // 1024}KB")
    print('energy', {k: sum(1 for s in songs if s['energy'] == k) for k in (1, 2, 3)},
          'size', {k: sum(1 for s in songs if s['size'] == k) for k in (1, 2, 3, 4)})
    print('highlight 없음', miss_hl, ' end 없음', [s['id'] for s in songs if s['highlight'] and s['highlight']['end'] is None])
    print('링크 없음', miss_lk)


if __name__ == '__main__':
    main()

"""지도 계산 재료를 묶음 파일 하나로 만든다(맥). 서버 DB에 한 번 옮길 때 쓴다.

  ../음악\ 큐레이션\ 프리뷰/.venv/bin/python pipeline/export_materials.py
  → pipeline/out/materials_v1.json.gz

담는 것: 지도 곡 목록(계산 순서 · 뺀 곡) · 소리 벡터(숫자만, 음원 없음) · 가사 채점과 가사 줄 · 가사 분류 체계 v2
        · 공연 구역 · 팬 묶음 · 하이라이트 확정본 · 6차 설정
서버에서 넣기:
  docker compose exec -T soundmap-api python tools/import_materials.py < materials_v1.json.gz
"""
import gzip, json, sys
from datetime import datetime, timezone, timedelta
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from server import engine as E  # noqa: E402

CUR = ROOT.parent / '음악 큐레이션 프리뷰'
S4 = CUR / 'step4' / 'out'
LT = CUR / 'lyrics' / 'taxonomy'
HL = CUR / 'brand' / 'clip_picker' / 'highlights_2026-12-03.json'
OUT = ROOT / 'pipeline' / 'out' / 'materials_v1.json.gz'

# phase2/build_all.py 에서 뺀 솔로곡 (OST 8 + 방송 1, 사용자 지정 4)
SOLO_EXCL = {173: 'OST', 189: 'OST', 215: 'OST', 237: 'OST', 239: 'OST', 257: 'OST', 284: 'OST', 311: 'OST', 218: '방송',
             224: '사용자 지정 제외', 222: '사용자 지정 제외', 241: '사용자 지정 제외', 301: '사용자 지정 제외'}
HL_TYPE = {'day6_live_clip': 'mv', 'day6_live_clip_custom': 'mv', 'youtube_topic_audio': 'audio', 'day6_official_audio': 'audio'}


def main():
    fd = json.load(open(S4 / 'fusion_data_all.json', encoding='utf-8'))
    ids = [s['id'] for s in fd['songs']]
    kind = {s['id']: ('solo' if s['solo'] else 'group') for s in fd['songs']}
    songs = [{'song_id': s, 'kind': kind[s], 'seq': i + 1, 'included': True, 'note': ''} for i, s in enumerate(ids)]
    songs += [{'song_id': s, 'kind': 'solo', 'seq': 1000 + k, 'included': False, 'note': why}
              for k, (s, why) in enumerate(sorted(SOLO_EXCL.items()))]

    sound = []
    for s in ids:
        c = np.load(CUR / 'poc' / 'out' / 'cache' / f'{s}.npz', allow_pickle=True)
        info = json.loads(str(c['info']))
        sound.append({'song_id': s, 'blocks': {k: [float(x) for x in c[k]] for k in E.SOUND_BLOCKS},
                      'info': {k: info[k] for k in ('lufs', 'bpm_librosa', 'bpm_essentia', 'key', 'dance') if k in info},
                      'analyzer': 'poc-cache (CLAP · librosa · essentia · EffNet)'})

    P, lines, model = {}, {}, {}
    for d, sj in [(LT / 'out/score120', LT / 'out/songs120.json'), (LT / 'out/score21', LT / 'out/songs21.json'),
                  (CUR / 'phase2/score_solo', CUR / 'phase2/songs_solo74.json')]:
        for k, v in json.loads(sj.read_text()).items():
            lines[int(k)] = v['lines']
        for f in d.glob('*.json'):
            r = json.loads(f.read_text())
            if r.get('ok'):
                P[int(f.stem)] = r['parsed']; model[int(f.stem)] = r.get('model_used') or ''
    lyrics = [{'song_id': s, 'parsed': P[s], 'lines': lines[s], 'taxonomy': 'v2', 'model': model[s]} for s in ids]
    tax = json.loads((LT / 'taxonomy_v2.json').read_text())['domains']

    title2id = {s['title']: s['id'] for s in fd['songs']}
    secs, per_show = [], {}
    for sec in json.load(open(S4 / 'setlist_sections_all.json', encoding='utf-8'))['sections']:
        per_show[sec['공연']] = per_show.get(sec['공연'], 0) + 1
        secs.append({'show_no': sec['공연'], 'section_no': per_show[sec['공연']], 'song_ids': [title2id[t] for t in sec['곡']]})
    fg = [{'name': g['name'], 'song_ids': [ids[i] for i in g['idx']]}
          for g in json.load(open(S4 / 'fan_groups_all.json', encoding='utf-8'))['groups']]

    hl = []
    for h in json.load(open(HL, encoding='utf-8'))['songs']:
        hl.append({'song_id': h['song_id'], 'type': HL_TYPE[h['source']], 'source': h['source'], 'video': h['video_id'],
                   'start_s': int(h['start']), 'end_s': None if h['end'] is None else int(h['end'])})

    st = json.load(open(S4 / 'setting6.json', encoding='utf-8'))
    st = {k: v for k, v in st.items() if k != 'view'}

    # 넣기 전에 묶음끼리 맞는지 확인
    inc = set(ids)
    assert len(sound) == len(lyrics) == len(inc) == 186
    assert {h['song_id'] for h in hl} == inc, '하이라이트 곡이 지도 곡과 다릅니다'
    assert all(s in inc for x in secs for s in x['song_ids'])

    bundle = {'schema': 'soundmap.materials/1',
              'created_at': datetime.now(timezone(timedelta(hours=9))).isoformat(timespec='seconds'),
              'source': {'sections': 'data/단독콘서트_세트리스트_2018-2026.xlsx → step4/out/setlist_sections_all.json',
                         'highlights': 'brand/clip_picker/highlights_2026-12-03.json'},
              'map_songs': songs, 'sound': sound, 'lyrics': lyrics, 'taxonomy': {'version': 'v2', 'domains': tax},
              'sections': secs, 'sections_source': 'excel-2026-12-03', 'fan_groups': fg, 'highlights': hl,
              'settings': [{'name': '6차 설정 (그룹 + 솔로)', 'data': st, 'note': '결합 지도 작업판 6차. 첫 공개본(v1)의 설정'}]}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(OUT, 'wt', encoding='utf-8') as f:
        json.dump(bundle, f, ensure_ascii=False)
    print(f'{OUT.name}: 곡 {len(songs)}(지도 {len(ids)}, 뺀 곡 {len(SOLO_EXCL)}) · 소리 {len(sound)} · 가사 {len(lyrics)} · '
          f'구역 {len(secs)} · 팬 묶음 {len(fg)} · 하이라이트 {len(hl)} · {OUT.stat().st_size // 1024}KB')


if __name__ == '__main__':
    main()

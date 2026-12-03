"""재료 묶음(soundmap.materials/1, pipeline/export_materials.py 로 만듦)을 SOUND MAP DB에 넣는다.

  docker compose exec -T soundmap-api python tools/import_materials.py < materials_v1.json.gz
  docker compose exec -T soundmap-api python tools/import_materials.py --dry-run < materials_v1.json.gz

이미 있는 값은 건드리지 않는다(처음 한 번 옮기는 용도). 공연 구역은 같은 출처(source) 값이 있으면 건너뛴다.
설정은 같은 이름이 있으면 건너뛴다. 넣은 줄 수와 건너뛴 줄 수를 알려 준다.
"""
import gzip
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from psycopg.types.json import Jsonb  # noqa: E402

from server.materials import connect  # noqa: E402

BY = "import:materials_v1"


def read_bundle():
    raw = sys.stdin.buffer.read()
    if raw[:2] == b"\x1f\x8b":
        raw = gzip.decompress(raw)
    b = json.loads(raw)
    if b.get("schema") != "soundmap.materials/1":
        sys.exit("재료 묶음 형식이 아닙니다(soundmap.materials/1).")
    return b


def main():
    dry = "--dry-run" in sys.argv
    b = read_bundle()
    n = {}
    with connect() as c:
        def ins(name, sql, params):
            r = c.execute(sql, params).rowcount
            n.setdefault(name, [0, 0])[0 if r else 1] += 1

        for s in b["map_songs"]:
            ins("지도 곡", """INSERT INTO sm.map_songs (song_id, kind, seq, included, note, updated_by)
                VALUES (%s, %s, %s, %s, %s, %s) ON CONFLICT DO NOTHING""",
                (s["song_id"], s["kind"], s["seq"], s["included"], s["note"], BY))
        for s in b["sound"]:
            ins("소리 벡터", """INSERT INTO sm.song_sound (song_id, blocks, info, analyzer, uploaded_by)
                VALUES (%s, %s, %s, %s, %s) ON CONFLICT DO NOTHING""",
                (s["song_id"], Jsonb(s["blocks"]), Jsonb(s["info"]), s["analyzer"], BY))
        t = b["taxonomy"]
        ins("가사 분류 체계", "INSERT INTO sm.taxonomies (version, domains) VALUES (%s, %s) ON CONFLICT DO NOTHING",
            (t["version"], Jsonb(t["domains"])))
        for s in b["lyrics"]:
            ins("가사 채점", """INSERT INTO sm.song_lyrics (song_id, parsed, lines, taxonomy, model, uploaded_by)
                VALUES (%s, %s, %s, %s, %s, %s) ON CONFLICT DO NOTHING""",
                (s["song_id"], Jsonb(s["parsed"]), Jsonb(s["lines"]), s["taxonomy"], s["model"], BY))
        src = b["sections_source"]
        for s in b["sections"]:
            ins("공연 구역", """INSERT INTO sm.setlist_sections (show_no, section_no, song_ids, source)
                VALUES (%s, %s, %s, %s) ON CONFLICT DO NOTHING""", (s["show_no"], s["section_no"], s["song_ids"], src))
        for g in b["fan_groups"]:
            ins("팬 묶음", """INSERT INTO sm.fan_groups (name, song_ids, updated_by)
                SELECT %s, %s, %s WHERE NOT EXISTS (SELECT 1 FROM sm.fan_groups WHERE name = %s)""",
                (g["name"], g["song_ids"], BY, g["name"]))
        for h in b["highlights"]:
            ins("하이라이트", """INSERT INTO sm.highlights (song_id, type, source, video, start_s, end_s, updated_by)
                VALUES (%s, %s, %s, %s, %s, %s, %s) ON CONFLICT DO NOTHING""",
                (h["song_id"], h["type"], h["source"], h["video"], h["start_s"], h["end_s"], BY))
        for s in b["settings"]:
            ins("설정", """INSERT INTO sm.settings (name, data, note, created_by)
                SELECT %s, %s, %s, %s WHERE NOT EXISTS (SELECT 1 FROM sm.settings WHERE name = %s)""",
                (s["name"], Jsonb(s["data"]), s["note"], BY, s["name"]))
        if dry:
            c.rollback()
    for k, (a, skip) in n.items():
        print(f"{k}: 넣음 {a}" + (f", 이미 있어 건너뜀 {skip}" if skip else ""))
    print("시험 실행이라 DB에 남기지 않았습니다." if dry else "DB에 넣었습니다.")


if __name__ == "__main__":
    main()

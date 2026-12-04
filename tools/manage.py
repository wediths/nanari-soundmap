"""SOUND MAP 관리 명령. 서버에서 컨테이너 안으로 실행한다.

  docker compose exec soundmap-api python tools/manage.py adduser <아이디>   # 관리자 계정 만들기 (비밀번호는 직접 입력)
  docker compose exec soundmap-api python tools/manage.py passwd <아이디>    # 비밀번호 바꾸기
  docker compose exec soundmap-api python tools/manage.py stats               # 판 수 · 공개 중인 판
  docker compose exec soundmap-api python tools/manage.py migrate             # db/schema.sql 다시 적용(새 표만 더함)
  docker compose exec soundmap-api python tools/manage.py seed-shows          # 처음 셀 공연 목록(엑셀 24개) 넣기. 이미 있으면 그대로
  docker compose exec -T soundmap-api python tools/manage.py add-snapshot [--colors tools/design_colors.json] [메모] < 판.json
                                                                              # 판 하나 넣기(공개는 관리자 화면에서). --colors: 무리 색을 그 값으로
"""
import base64
import getpass
import hashlib
import os
import secrets
import sys

import psycopg


def conn():
    return psycopg.connect(host=os.environ.get("POSTGRES_HOST", "soundmap-db"), port=os.environ.get("POSTGRES_PORT", "5432"),
                           dbname=os.environ.get("POSTGRES_DB", "soundmap"), user=os.environ.get("POSTGRES_USER", "soundmap"),
                           password=os.environ["POSTGRES_PASSWORD"], connect_timeout=5)


def hash_pw(pw):
    salt = secrets.token_bytes(16)
    h = hashlib.scrypt(pw.encode(), salt=salt, n=2**14, r=8, p=1, dklen=32)
    return "scrypt$" + base64.b64encode(salt).decode() + "$" + base64.b64encode(h).decode()


def ask_pw():
    p1 = getpass.getpass("비밀번호: ")
    p2 = getpass.getpass("한 번 더: ")
    if p1 != p2:
        sys.exit("두 번 넣은 비밀번호가 다릅니다.")
    if len(p1) < 10:
        sys.exit("비밀번호는 10자 이상으로 해 주세요.")
    return p1


def adduser(name):
    pw = ask_pw()
    with conn() as c:
        c.execute("INSERT INTO sm.users (username, pw_hash) VALUES (%s, %s)", (name, hash_pw(pw)))
    print(f"계정을 만들었습니다: {name}")


def passwd(name):
    pw = ask_pw()
    with conn() as c:
        n = c.execute("UPDATE sm.users SET pw_hash = %s WHERE username = %s", (hash_pw(pw), name)).rowcount
        c.execute("DELETE FROM sm.sessions WHERE user_id = (SELECT id FROM sm.users WHERE username = %s)", (name,))
    print("바꿨습니다. 로그인돼 있던 브라우저는 다시 로그인해야 합니다." if n else f"없는 계정: {name}")


def stats():
    with conn() as c:
        n = c.execute("SELECT count(*) FROM sm.snapshots").fetchone()[0]
        live = c.execute("SELECT snapshot_id, action, at FROM sm.publish_log ORDER BY id DESC LIMIT 1").fetchone()
    print(f"버전 {n}개, 공개 중: {live[0] if live else '없음'}" + (f" ({live[1]}, {live[2]:%Y-%m-%d %H:%M})" if live else ""))


def migrate():
    sql = (os.path.dirname(os.path.abspath(__file__)) + "/../db/schema.sql")
    with conn() as c:
        c.execute(open(sql, encoding="utf-8").read())
        names = [r[0] for r in c.execute("SELECT table_name FROM information_schema.tables WHERE table_schema = 'sm' ORDER BY 1")]
    print("적용했습니다. sm 표:", ", ".join(names))


def seed_shows():
    import json
    d = json.load(open(os.path.dirname(os.path.abspath(__file__)) + "/../db/map_shows_initial.json", encoding="utf-8"))
    with conn() as c:
        n = 0
        for x in d["shows"]:
            n += c.execute("""INSERT INTO sm.map_shows (schedule_id, note, added_by) VALUES (%s, %s, 'seed')
                              ON CONFLICT DO NOTHING""", (x["schedule_id"], f"엑셀 공연 {x['excel_show_no']}")).rowcount
    print(f"반영 공연 {n}개를 넣었습니다(전체 {len(d['shows'])}개 중 새로 넣은 수).")


def add_snapshot(args):
    import json
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)) + "/..")
    from psycopg.types.json import Jsonb
    from server.snapshot import check
    colors = None
    if args and args[0] == "--colors":
        colors = json.load(open(args[1], encoding="utf-8")); args = args[2:]
    note = " ".join(args) or "manage.py add-snapshot"
    d = json.loads(sys.stdin.buffer.read())
    if colors:
        for c in d["clusters"]:
            c["color"] = colors["color"][c["id"]]
            c["color_dark"] = colors["color_dark"][c["id"]]
        d["version"]["source"] = d["version"].get("source", "") + " · 무드 색: 디자인 최종(ID-24)"
        note += " · 디자인 무드 색"
    errs = check(d)
    if errs:
        sys.exit("공개본 형식이 맞지 않습니다: " + "; ".join(errs[:10]))
    canon = json.dumps(d, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    with conn() as c:
        sid = c.execute("""INSERT INTO sm.snapshots (label, note, schema, data, sha256, song_count, created_by)
                           VALUES (%s, %s, %s, %s, %s, %s, 'manage.py') RETURNING id""",
                        (d["version"]["label"], note[:500], d["schema"], Jsonb(d), hashlib.sha256(canon.encode()).hexdigest(),
                         len(d["songs"]))).fetchone()[0]
    print(f"버전 {sid}을 넣었습니다({len(d['songs'])}곡). 공개는 관리자 화면 '버전 · 공개'에서 합니다.")


if __name__ == "__main__":
    cmd, *args = sys.argv[1:] or ["help"]
    {"adduser": lambda: adduser(args[0]), "passwd": lambda: passwd(args[0]), "stats": stats, "migrate": migrate,
     "seed-shows": seed_shows,
     "add-snapshot": lambda: add_snapshot(args)}.get(cmd, lambda: print(__doc__))()

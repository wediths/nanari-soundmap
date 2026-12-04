"""나날이 음악 · 공연 DB(Lightsail 의 nanari-sim-db, public 스키마) 읽기 전용 연결 (ID-09, ID-22).

SOUND MAP 은 이 DB에 쓰지 않는다. 연결은 읽기 전용 계정으로 하고, 세션도 읽기 전용으로 연다.
환경 변수: SIM_POSTGRES_HOST / SIM_POSTGRES_PORT / SIM_POSTGRES_DB / SIM_POSTGRES_USER / SIM_POSTGRES_PASSWORD
(서버에서는 soundmap-api 를 sim 쪽 Docker 네트워크에 붙여 nanari-sim-db:5432 로 접속)

읽는 것
- 곡 정보: 제목 · 앨범 · 연도 · 발매일 · 부른 이름(앨범 주인) · 스트리밍 링크
- 원곡 연결: 다른 판(Rebooted ver. · Final ver. 등)을 원곡 번호로 모음(original_song_id 를 끝까지)
- 세트리스트: 고른 회차의 구역별 곡. 메들리 · 매쉬업은 뺌(곡 일부만 부름). 스포일러 금지 중인 회차는 뺌.
"""
from __future__ import annotations

import os

import psycopg
from psycopg.rows import dict_row

SITE = {"melon": "melon", "genie music": "genie", "genie": "genie", "bugs": "bugs", "flo": "flo",
        "youtube music": "ytmusic", "spotify": "spotify", "apple music": "apple"}
SKIP_PERFORMANCE = ("메들리", "매쉬업")


def configured() -> bool:
    return bool(os.environ.get("SIM_POSTGRES_HOST") and os.environ.get("SIM_POSTGRES_PASSWORD"))


def connect():
    c = psycopg.connect(host=os.environ["SIM_POSTGRES_HOST"], port=os.environ.get("SIM_POSTGRES_PORT", "5432"),
                        dbname=os.environ.get("SIM_POSTGRES_DB", "nanari_music"), user=os.environ.get("SIM_POSTGRES_USER", "soundmap_reader"),
                        password=os.environ["SIM_POSTGRES_PASSWORD"], connect_timeout=5, row_factory=dict_row,
                        options="-c default_transaction_read_only=on -c statement_timeout=20000")
    return c


def root_map(c) -> dict[int, int]:
    """곡 번호 → 원곡 번호(original_song_id 를 끝까지 따라감)"""
    orig = {r["song_id"]: r["original_song_id"] for r in c.execute("SELECT song_id, original_song_id FROM song")}
    out = {}
    for s in orig:
        x, n = s, 0
        while orig.get(x) and n < 20:
            x, n = orig[x], n + 1
        out[s] = x
    return out


def song_meta(c, ids: list[int]) -> dict[int, dict]:
    """공개본 v1 과 같은 표기:
    - 앨범: 같은 녹음이 나중에 정규 · 미니 · EP 앨범에 다시 실렸으면 그중 가장 이른 앨범(Every DAY6 월간 싱글 → SUNRISE 등). 없으면 처음 앨범
    - 부른 이름: 그룹 앨범은 그룹 영문 이름(DAY6 · DAY6 (Even of Day)), 멤버 앨범은 표준 크레딧 이름 + ' 솔로'(Young K 솔로 · 원필 솔로)
    """
    root = root_map(c)
    fam: dict[int, list[int]] = {}
    for s, r in root.items():
        if r in ids:
            fam.setdefault(r, []).append(s)
    allids = sorted({x for v in fam.values() for x in v} | set(ids))
    rows = {r["song_id"]: r for r in c.execute("""
        SELECT s.song_id, s.title, s.links, a.title AS album, a.album_type, a.release_date,
               (SELECT array_agg(coalesce(g.name_en, g.name) ORDER BY g.group_id) FROM album_owner o JOIN artist_group g ON g.group_id = o.group_id
                 WHERE o.album_id = a.album_id) AS groups,
               (SELECT array_agg(o.artist_id ORDER BY o.artist_id) FROM album_owner o WHERE o.album_id = a.album_id AND o.artist_id IS NOT NULL) AS artist_ids
        FROM song s JOIN album a USING (album_id) WHERE s.song_id = ANY(%s)""", (allids,))}
    credited = {}
    for r in c.execute("""SELECT song_id, artist_id, credited_name FROM credit WHERE role = 'vocal' AND song_id = ANY(%s)
                          ORDER BY credit_id""", (ids,)):
        credited.setdefault((r["song_id"], r["artist_id"]), r["credited_name"])
    names = {r["artist_id"]: r["name"] for r in c.execute("SELECT artist_id, name FROM artist")}
    out = {}
    for sid in ids:
        r = rows.get(sid)
        if not r:
            continue
        links = {}
        for e in r["links"] or []:
            k = SITE.get(str(e.get("site_en") or "").strip().lower())
            if k and e.get("url"):
                links.setdefault(k, e["url"])
        shown = r
        if r["album_type"] not in ("정규", "미니", "EP"):
            later = sorted((rows[x] for x in fam.get(sid, []) if x in rows and rows[x]["album_type"] in ("정규", "미니", "EP")),
                           key=lambda x: (x["release_date"], x["song_id"]))
            if later:
                shown = later[0]
        if r["groups"]:
            artist = " · ".join(r["groups"])
        else:
            artist = " · ".join((credited.get((sid, a)) or names.get(a, "")).split(" (")[0] + " 솔로" for a in r["artist_ids"] or [])
        out[sid] = {"title": r["title"], "album": shown["album"], "year": r["release_date"].year,
                    "release_date": r["release_date"].isoformat(), "artist": artist, "links": links}
    return out


def schedules(c) -> list[dict]:
    """관리자 화면의 공연 고르기용: 회차 목록과 세트리스트 곡 수"""
    return c.execute("""
        SELECT sc.schedule_id, sc.show_date, sc.show_label, sc.status, ss.title AS series_title, ss.kind, ss.scope,
               coalesce(ss.group_id::text, 'a' || ss.artist_id) AS owner, public.schedule_spoiler_active(sc) AS spoiler,
               (SELECT count(*) FROM setlist_section x JOIN setlist_entry e USING (section_id)
                 WHERE x.schedule_id = sc.schedule_id AND e.item_type = '곡') AS songs
        FROM schedule sc JOIN schedule_series ss USING (series_id)
        ORDER BY sc.show_date, sc.schedule_id""").fetchall()


def setlist_sections(c, schedule_ids: list[int], map_ids: list[int] | None = None,
                     skip_entries: list[int] | None = None) -> tuple[list[dict], list[int]]:
    """고른 회차의 구역별 곡. 같은 원곡을 가진 곡은 지도에 있는 곡 번호로 모은다(예: Finale 싱글 138 → 지도의 THE BEST DAY2 139).
    돌려줌: (구역 목록, 스포일러 금지라 뺀 회차)"""
    spoiler = [r["schedule_id"] for r in c.execute(
        "SELECT schedule_id FROM schedule sc WHERE schedule_id = ANY(%s) AND public.schedule_spoiler_active(sc)", (schedule_ids,))]
    root = root_map(c)
    to_map = {root.get(m, m): m for m in map_ids or []}
    rows = c.execute("""
        SELECT x.schedule_id, x.section_no, e.song_id FROM setlist_section x JOIN setlist_entry e USING (section_id)
        WHERE x.schedule_id = ANY(%s) AND NOT (x.schedule_id = ANY(%s)) AND e.item_type = '곡' AND e.song_id IS NOT NULL
          AND e.performance <> ALL(%s) AND e.entry_id <> ALL(%s)
        ORDER BY x.schedule_id, x.section_no, e.order_no""",
        (schedule_ids, spoiler, list(SKIP_PERFORMANCE), list(skip_entries or []))).fetchall()
    secs: dict[tuple, list] = {}
    for r in rows:
        ids = secs.setdefault((r["schedule_id"], r["section_no"]), [])
        s = root.get(r["song_id"], r["song_id"])
        s = to_map.get(s, s)
        if s not in ids:
            ids.append(s)
    return [{"schedule_id": k[0], "section_no": k[1], "song_ids": v} for k, v in secs.items()], spoiler


def show_setlist(c, schedule_id: int, map_ids: list[int]) -> list[dict]:
    """한 회차의 세트리스트 전체(관리자 화면에서 곡을 고르는 용도). 지도 곡 번호로 맞춘 map_song_id 와 자동으로 빠지는 이유를 함께 준다."""
    root = root_map(c)
    to_map = {root.get(m, m): m for m in map_ids}
    rows = c.execute("""
        SELECT e.entry_id, x.section_no, x.name AS section_name, e.order_no, e.item_type, e.song_id,
               coalesce(s.title, e.title_text, CASE WHEN e.cover_song_id IS NOT NULL THEN '커버곡' END, e.item_type) AS title,
               e.performance, e.is_encore
        FROM setlist_section x JOIN setlist_entry e USING (section_id) LEFT JOIN song s ON s.song_id = e.song_id
        WHERE x.schedule_id = %s ORDER BY x.section_no, e.order_no""", (schedule_id,)).fetchall()
    out = []
    for r in rows:
        m = None
        if r["song_id"] is not None:
            m = to_map.get(root.get(r["song_id"], r["song_id"]))
        auto = None
        if r["item_type"] != "곡":
            auto = "곡 아님"
        elif r["performance"] in SKIP_PERFORMANCE:
            auto = r["performance"]
        elif m is None:
            auto = "지도에 없는 곡"
        out.append({**r, "map_song_id": m, "auto_skip": auto})
    return out

"""ビューワ（viewer/）のためのデータを作り、手元で開くか、ファイルに書き出す。

データベースは読むだけ。ここで作るもの（つながりの束、記録に出る範囲）は見るためのもので、記録には戻さない。
"""

import http.server
import json
import shutil
from pathlib import Path

from . import db

VIEWER_DIR = db.ROOT / "viewer"
PORTRAITS_DIR = db.ROOT / "portraits"
DEFAULT_OUT = db.ROOT / "build" / "site"

# 本人が死んだあとのことを書く種類。本人が生きていた証しにはしない。
POSTHUMOUS_KINDS = {"葬送", "遺跡", "顕彰"}


def _rows(con, sql, *args):
    return [dict(r) for r in con.execute(sql, args)]


def _events(con) -> list:
    eras = {r["id"]: r for r in con.execute("SELECT * FROM eras")}
    parts, evidence = {}, {}
    for r in con.execute("SELECT * FROM event_participants ORDER BY rowid"):
        parts.setdefault(r["event_id"], []).append({"role": r["role"], "name": r["name"], "person": r["person_id"]})
    for r in con.execute("SELECT x.* FROM event_evidence x JOIN passages p ON p.id = x.passage_id "
                         "ORDER BY p.layer DESC, p.char_offset"):
        evidence.setdefault(r["event_id"], []).append(r["passage_id"])
    same = {}  # 別の書・別の伝が書いた同じ出来事。どちらからも引けるようにする
    for r in con.execute("SELECT from_event, to_event FROM event_links WHERE kind = '同事' ORDER BY rowid"):
        same.setdefault(r["from_event"], []).append(r["to_event"])
        same.setdefault(r["to_event"], []).append(r["from_event"])
    out = []
    for e in con.execute("SELECT e.*, k.grp FROM events e LEFT JOIN event_kinds k ON k.kind = e.kind "
                         "ORDER BY e.person_id, e.seq, e.id"):
        era = eras.get(e["era_id"])
        year = era["start_year"] + e["era_year"] - 1 if era and e["era_year"] is not None else None
        read = None
        if era:
            read = era["name"] + (("元" if e["era_year"] == 1 else str(e["era_year"])) + "年" if e["era_year"] else "年間")
        out.append({
            "id": e["id"], "person": e["person_id"], "kind": e["kind"], "group": e["grp"],
            "category": e["category"], "office": e["office"],
            "date": e["date_original"], "year": year, "era": read,
            "dateCertainty": e["date_certainty"], "dateReason": e["date_reason"],
            "layer": e["layer"], "certainty": e["certainty"], "summary": e["summary"], "note": e["note"],
            "review": e["review"], "participants": parts.get(e["id"], []), "evidence": evidence.get(e["id"], []),
            **({"same": same[e["id"]]} if e["id"] in same else {}),
        })
    return out


def _ties(con, events: list) -> list:
    """人と人のつながり。a は記録の主、b は関わった者（続柄なら、a から見た b の続柄）。

    同じ記録に関わった者どうし（b と b）は、つながりにしない。
    """
    kinds = {(r["source"], r["name"]): r["grp"] for r in con.execute("SELECT * FROM tie_kinds")}
    out = []
    for r in con.execute("SELECT * FROM relations ORDER BY id"):
        out.append({"a": r["person_id"], "b": r["other_id"], "source": "続柄", "label": r["kind"],
                    "group": kinds.get(("続柄", r["kind"])), "year": None, "event": None, "note": r["note"],
                    "evidence": [x["passage_id"] for x in con.execute(
                        "SELECT passage_id FROM relation_evidence WHERE relation_id = ?", (r["id"],))]})
    for e in events:
        for p in e["participants"]:
            if p["person"] and p["person"] != e["person"]:
                out.append({"a": e["person"], "b": p["person"], "source": "役割", "label": p["role"],
                            "group": kinds.get(("役割", p["role"])), "year": e["year"], "event": e["id"],
                            "note": None, "evidence": []})
    return out


def _spans(con, events: list) -> dict:
    """人物ごとの、年の分かる記録に出る範囲と、没年。生年は計算しない。

    範囲は「その間は生きていた」と読める記録だけから作る。没年のあとの記録（追贈、名誉の回復など）と、
    生きていたとは限らない役割（前任など）は除く。没年は、死の記事か、殺された者として書かれた記録から取る。
    """
    marks = {r["name"]: r for r in con.execute("SELECT * FROM tie_kinds WHERE source = '役割'")}
    deaths, years, own_death = {}, {}, set()  # own_death：本人の死の記事の番号
    # 三國志が書いた同じ出来事は後ろに回し、没年の根拠は、後漢書に記事があればそちらを指す
    again = {r[0] for r in con.execute("SELECT from_event FROM event_links WHERE kind = '同事'")}
    events = sorted(events, key=lambda e: e["id"] in again)
    for e in events:
        if e["year"] is None:
            continue
        if e["kind"] == "死":
            known = deaths.setdefault(e["person"], [])
            behind = e["id"] in again and known and known[0][1] in own_death
            known.insert(len(known) if behind else 0, (e["year"], e["id"]))  # 本人の記録を先にする
            own_death.add(e["id"])
        if e["kind"] not in POSTHUMOUS_KINDS:
            years.setdefault(e["person"], []).append((e["year"], e["id"]))
        for p in e["participants"]:
            mark = marks.get(p["role"])
            if not p["person"]:
                continue
            if mark and mark["death"]:
                deaths.setdefault(p["person"], []).append((e["year"], e["id"]))
            if not mark or mark["living"]:
                years.setdefault(p["person"], []).append((e["year"], e["id"]))
    for e in events:  # 本人の伝に、同じ年に誅された記事があれば、没年の根拠はそちらを指す
        if e["kind"] == "誅" and e["year"] is not None and e["person"] in deaths:
            first = deaths[e["person"]][0]
            if first[0] == e["year"] and first[1] not in own_death:
                deaths[e["person"]].insert(0, (e["year"], e["id"]))
                own_death.add(e["id"])
    out = {}
    for pid in set(years) | set(deaths):
        death = deaths.get(pid, [None])[0]
        points = sorted({y for y, _ in years.get(pid, []) if not death or y <= death[0]} | ({death[0]} if death else set()))
        if points:
            out[pid] = {"first": points[0], "last": points[-1], "years": points,
                        "death": {"year": death[0], "event": death[1]} if death else None}
    return out


def _origins(con) -> tuple:
    """場所と、人物ごとの本貫、本貫を置けないわけ。県の分からない場所は county を None にし、県があるように見せない。"""
    places = [{
        "id": p["id"], "province": p["province"], "commandery": p["commandery"] or None, "county": p["county"] or None,
        "provinceBasis": p["province_basis"], "lat": p["lat"], "lon": p["lon"], "precision": p["precision"],
        "coordSource": p["coord_source"], "coordDate": p["coord_date"], "coordBasis": p["coord_basis"],
        "review": p["review"]} for p in con.execute("SELECT * FROM places ORDER BY id")]
    via = {}
    for r in con.execute("SELECT * FROM origin_via ORDER BY person_id, seq"):
        via.setdefault(r["person_id"], []).append({"person": r["via_person_id"], "evidence": r["passage_id"]})
    origins = [{
        "person": o["person_id"], "place": o["place_id"], "passage": o["passage_id"], "via": via.get(o["person_id"], []),
        "certainty": o["certainty"], "variant": bool(o["variant"]), "note": o["note"], "review": o["review"],
    } for o in con.execute("SELECT * FROM origins ORDER BY person_id")]
    return places, origins, {r["person_id"]: r["reason"] for r in con.execute("SELECT * FROM origin_gaps ORDER BY person_id")}


def load_portraits(persons: set, events: set, base: Path = PORTRAITS_DIR) -> list:
    """肖像（想像図）の一覧。史料の記録ではないので、データベースには入れず、ここで読む。"""
    index = Path(base) / "index.json"
    if not index.exists():
        return []
    records = json.loads(index.read_text(encoding="utf-8"))
    out = []
    for p in records["portraits"]:
        name = p["file"]
        if p["person"] not in persons:
            raise db.DataError("肖像が指す人物が無い: %s" % p["person"])
        if ".." in Path(name).parts or Path(name).is_absolute() or not (Path(base) / name).is_file():
            raise db.DataError("肖像の絵が無い: %s" % name)
        face = Path(name).with_name(Path(name).stem + "-face.jpg")
        if not (Path(base) / face).is_file():
            raise db.DataError("肖像の顔の絵が無い: %s（python3 tools/portrait.py faces で作る）" % face)
        for key in ("style", "made_with", "basis", "imagined"):  # 作り方の分からない絵は出さない
            if not p.get(key):
                raise db.DataError("肖像 %s に %s が無い" % (name, key))
        for e in p.get("related_events", []):
            if e not in events:
                raise db.DataError("肖像 %s が指す出来事が無い: %s" % (name, e))
        if p.get("prompt") and p["prompt"] not in records["prompts"]:
            raise db.DataError("肖像 %s が指す指示文が無い: %s" % (name, p["prompt"]))
        out.append({"person": p["person"], "src": "portraits/" + name, "face": "portraits/" + face.as_posix(), "style": p["style"],
                    "madeWith": p["made_with"], "receivedOn": p.get("received_on"),
                    "prompt": records["prompts"].get(p.get("prompt")), "basis": p["basis"], "imagined": p["imagined"],
                    "relatedEvents": p.get("related_events", [])})
    return out


def build(path: Path) -> dict:
    """ビューワに渡すデータ。どのビューもこれだけを読む。"""
    con = db.connect(path)
    try:
        if not con.execute("SELECT 1 FROM sqlite_master WHERE name = 'origins'").fetchone():
            raise db.DataError("データベースが古い。init --force と load で作り直す。")
        events = _events(con)
        spans = _spans(con, events)
        places, origins, gaps = _origins(con)
        names, surveyed = {}, {r["person_id"] for r in con.execute("SELECT person_id FROM surveys")}
        for r in con.execute("SELECT * FROM person_names ORDER BY rowid"):
            names.setdefault(r["person_id"], []).append({"name": r["name"], "kind": r["kind"]})
        return {
            "persons": [{"id": p["id"], "name": p["name"], "sort": p["sort"], "note": p["note"], "names": names.get(p["id"], []),
                         "surveyed": p["id"] in surveyed, "span": spans.get(p["id"])}
                        for p in con.execute("SELECT * FROM persons ORDER BY id")],
            "events": events,
            "ties": _ties(con, events),
            "portraits": load_portraits({r["id"] for r in con.execute("SELECT id FROM persons")}, {e["id"] for e in events}),
            "tieGroups": [r["grp"] for r in con.execute("SELECT grp FROM tie_kinds GROUP BY grp ORDER BY MIN(seq)")],
            "eras": _rows(con, "SELECT id, name, start_year AS start, end_year AS end FROM eras ORDER BY seq"),
            "passages": {p["id"]: {
                "quote": p["quote"], "book": p["book"], "juan": p["juan"], "common": p["juan_common"], "biography": p["biography"],
                "layer": p["layer"], "work": p["cited_work"], "leaf": p["leaf_from"], "url": p["url"],
                "checked": bool(p["scan_checked"])} for p in con.execute(
                    "SELECT p.*, s.title AS book FROM passages p JOIN sources s ON s.id = p.source_id")},
            "places": places, "origins": origins, "originGaps": gaps,
            "sources": _rows(con, "SELECT title, edition, site, url, license FROM sources"),
        }
    finally:
        con.close()


def to_json(data: dict) -> bytes:
    return json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def write_site(path: Path, out: Path) -> None:
    """viewer/ と data.json を out に置く。前に書き出したものだけを置き換える。"""
    built = build(path)
    data = to_json(built)
    out = Path(out)
    if out.exists():
        if any(out.iterdir()) and not (out / "data.json").exists():
            raise db.DataError("%s は書き出し先ではないらしい（data.json が無い）。空の場所を指す。" % out)
        shutil.rmtree(out)
    shutil.copytree(VIEWER_DIR, out, ignore=shutil.ignore_patterns("*.md", ".*"))
    (out / "data.json").write_bytes(data)
    for p in built["portraits"]:  # 一覧にある絵だけ。元の画像（originals/）は出さない
        for name in (p["src"], p["face"]):
            (out / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(db.ROOT / name, out / name)


def make_server(path: Path, port: int) -> http.server.ThreadingHTTPServer:
    def listed() -> set:  # 一覧にある絵だけを見せる
        index = PORTRAITS_DIR / "index.json"
        if not index.exists():
            return set()
        files = [p["file"] for p in json.loads(index.read_text(encoding="utf-8"))["portraits"]]
        return {"portraits/" + f for name in files for f in (name, name.rsplit(".", 1)[0] + "-face.jpg")}

    class Handler(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=str(VIEWER_DIR), **kwargs)

        def translate_path(self, url):
            name = url.split("?")[0].lstrip("/")
            if name in listed():
                return str(db.ROOT / name)
            return super().translate_path(url)

        def do_GET(self):
            if self.path.split("?")[0] != "/data.json":
                return super().do_GET()
            try:  # 開くたびに作る。load し直したら、再読み込みで新しくなる
                body, status, kind = to_json(build(path)), 200, "application/json"
            except Exception as e:
                body, status, kind = str(e).encode("utf-8"), 500, "text/plain"
            self.send_response(status)
            self.send_header("Content-Type", kind + "; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def end_headers(self):
            self.send_header("Cache-Control", "no-store")
            super().end_headers()

        def log_message(self, *args):
            pass

    class Server(http.server.ThreadingHTTPServer):
        request_queue_size = 64  # 既定の 5 では、ブラウザが同時に開く接続があふれて止まることがある

    return Server(("127.0.0.1", port), Handler)  # この Mac からだけ見える


def serve(path: Path, port: int) -> None:
    try:
        server = make_server(path, port)
    except OSError as e:
        raise db.DataError("ポート %d で開けない（%s）。--port で変える。" % (port, e.strerror))
    print("開いた: http://127.0.0.1:%d/（止めるのは Ctrl+C）" % port, flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print()
    finally:
        server.server_close()

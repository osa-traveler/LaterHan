"""データベースを作り、sources/ と data/ から投入する。

- 何度投入しても増えない（番号で置き換える）。
- 確認状態の高い行を、低い記録で上書きしない（機械抽出 < AI入力 < 人手確認済）。
- 根拠の引用は、底本の文字列にそのままあることを確かめてから入れる。
"""

import hashlib
import json
import sqlite3
import urllib.parse
from pathlib import Path
from typing import Dict, List, Optional

from .wikitext import Volume, build_volume

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DB = ROOT / "build" / "laterhan.sqlite"
SOURCES_DIR = ROOT / "sources"
DATA_DIR = ROOT / "data"
SOURCE_ID = "wikisource-skqs"
REVIEW_RANK = {"機械抽出": 0, "AI入力": 1, "人手確認済": 2}


class DataError(ValueError):
    """記録が底本や決まりに合わない。"""


def connect(path: Path) -> sqlite3.Connection:
    con = sqlite3.connect(str(path))
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    return con


def init_db(path: Path, force: bool = False) -> None:
    path = Path(path)
    if path.exists():
        if not force:
            raise DataError("%s は既にある。作り直すなら --force" % path)
        path.unlink()
    path.parent.mkdir(parents=True, exist_ok=True)
    con = connect(path)
    con.executescript((Path(__file__).parent / "schema.sql").read_text(encoding="utf-8"))
    con.commit()
    con.close()


# ---- 底本 ----


def load_volumes(sources_dir: Path = SOURCES_DIR) -> Dict[str, Volume]:
    """sources/ のウィキテキストから、巻ごとの本文と注を組み立てる。"""
    base = Path(sources_dir) / SOURCE_ID
    manifest = json.loads((base / "manifest.json").read_text(encoding="utf-8"))
    volumes = {}
    for juan, v in manifest["volumes"].items():
        pages = []
        for n in range(v["first_page"], v["last_page"] + 1):
            title = "Page:%s/%d" % (v["djvu"], n)
            info = manifest["pages"][title]
            text = (base / info["file"]).read_text(encoding="utf-8")
            if hashlib.sha256(text.encode("utf-8")).hexdigest() != info["sha256"]:
                raise DataError("取ってきたあとに変わっている: %s" % info["file"])
            pages.append((title, text))
        volumes[juan] = build_volume(pages, v["from_leaf"], v["to_leaf"])
    return volumes


def locate(volume: Volume, passage: dict) -> dict:
    """引用が底本のどこにあるかを求める。無ければ止める。"""
    quote, layer, bio = passage["quote"], passage["layer"], passage.get("biography")
    hits = []
    if layer == "本文":
        start = volume.text.find(quote)
        while start != -1:
            if bio is None or volume.heading_at(start) == bio:
                leaf_from, page = volume.leaf_at(start)
                leaf_to, _ = volume.leaf_at(start + len(quote) - 1)
                hits.append((start, leaf_from, leaf_to, page))
            start = volume.text.find(quote, start + 1)
    else:
        for note in volume.notes:
            if quote in note.text and (bio is None or volume.heading_at(note.anchor) == bio):
                hits.append((note.anchor, note.leaf, note.leaf, note.page))
    if not hits:
        raise DataError("引用が底本に無い（%s）: %s" % (passage["id"], quote))
    if len(hits) > 1:
        raise DataError("引用が一つに決まらない（%s）。もっと長く引く: %s" % (passage["id"], quote))
    offset, leaf_from, leaf_to, page = hits[0]
    return {
        "char_offset": offset,
        "leaf_from": leaf_from,
        "leaf_to": leaf_to,
        "page_title": page,
        "url": "https://zh.wikisource.org/wiki/" + urllib.parse.quote(page.replace(" ", "_")),
    }


# ---- 投入 ----


def _protected(con, table: str, row_id: str, review: str, report: list) -> bool:
    """既にある行のほうが確認状態が高ければ、上書きしない。"""
    if review not in REVIEW_RANK:
        raise DataError("確認状態が決まりに無い（%s）: %s" % (row_id, review))
    old = con.execute("SELECT review FROM %s WHERE id = ?" % table, (row_id,)).fetchone()
    if old and REVIEW_RANK[old["review"]] > REVIEW_RANK[review]:
        report.append("%s %s は「%s」なので、「%s」の記録で上書きしない" % (table, row_id, old["review"], review))
        return True
    return False


def _upsert(con, table: str, row: dict) -> None:
    """同じ番号の行があれば書き換え、無ければ足す。子の行は消さない。"""
    cols = list(row)
    con.execute(
        "INSERT INTO %s (%s) VALUES (%s) ON CONFLICT DO UPDATE SET %s"
        % (
            table,
            ", ".join(cols),
            ", ".join("?" for _ in cols),
            ", ".join("%s = excluded.%s" % (c, c) for c in cols),
        ),
        [row[c] for c in cols],
    )


def load_sources(con, sources_dir: Path = SOURCES_DIR) -> None:
    base = Path(sources_dir) / SOURCE_ID
    info = json.loads((base / "source.json").read_text(encoding="utf-8"))
    _upsert(con, "sources", dict(info, id=SOURCE_ID))
    manifest = json.loads((base / "manifest.json").read_text(encoding="utf-8"))
    for title, p in manifest["pages"].items():
        _upsert(
            con,
            "source_pages",
            {
                "page_title": title,
                "source_id": SOURCE_ID,
                "revid": p["revid"],
                "rev_timestamp": p["rev_timestamp"],
                "retrieved_at": p["retrieved_at"],
                "proofread": p["proofread"],
                "sha256": p["sha256"],
            },
        )


def load_records(con, records: dict, volumes: Dict[str, Volume], default_review: Optional[str] = None) -> List[str]:
    """1 つのファイルぶんの記録を入れる。上書きしなかったものの一覧を返す。"""
    report: List[str] = []
    review_of = lambda r: r.get("review") or default_review or records.get("review")

    for p in records.get("persons", []):
        if _protected(con, "persons", p["id"], review_of(p), report):
            continue
        _upsert(con, "persons", {"id": p["id"], "name": p["name"], "note": p.get("note"), "review": review_of(p)})
        con.execute("DELETE FROM person_names WHERE person_id = ?", (p["id"],))
        for n in p.get("names", []):
            _upsert(con, "person_names", {"person_id": p["id"], "name": n["name"], "kind": n["kind"]})

    for p in records.get("passages", []):
        p = dict(records.get("passage_defaults", {}), **p)  # 巻・伝など、ファイルで共通のもの
        if _protected(con, "passages", p["id"], review_of(p), report):
            continue
        juan = str(p["juan"])
        if juan not in volumes:
            raise DataError("巻 %s の底本が sources/ に無い（%s）" % (juan, p["id"]))
        where = locate(volumes[juan], p)
        _upsert(
            con,
            "passages",
            dict(
                where,
                id=p["id"],
                source_id=SOURCE_ID,
                juan=juan,
                juan_common=p.get("juan_common"),
                biography=p.get("biography"),
                layer=p["layer"],
                cited_work=p.get("cited_work"),
                quote=p["quote"],
                scan_checked=1 if p.get("scan_checked") else 0,
                review=review_of(p),
            ),
        )

    links = []
    for seq, e in enumerate(records.get("events", []), start=1):
        if _protected(con, "events", e["id"], review_of(e), report):
            continue
        if not e.get("evidence"):
            raise DataError("根拠の無い出来事は入れない: %s" % e["id"])
        _upsert(
            con,
            "events",
            {
                "id": e["id"],
                "person_id": e["person"],
                "seq": seq,
                "kind": e["kind"],
                "category": e.get("category"),
                "office": e.get("office"),
                "institution": e.get("institution"),
                "date_original": e.get("date_original"),
                "layer": e["layer"],
                "count_original": e.get("count_original"),
                "count_status": e.get("count_status"),
                "certainty": e.get("certainty", "明記"),
                "summary": e["summary"],
                "note": e.get("note"),
                "review": review_of(e),
            },
        )
        for t in ("event_participants", "event_evidence"):
            con.execute("DELETE FROM %s WHERE event_id = ?" % t, (e["id"],))
        con.execute("DELETE FROM event_links WHERE from_event = ?", (e["id"],))
        for part in e.get("participants", []):
            _upsert(
                con,
                "event_participants",
                {
                    "event_id": e["id"],
                    "role": part["role"],
                    "name": part["name"],
                    "person_id": part.get("person"),
                    "party_kind": "人物" if part.get("person") else "未登録",
                },
            )
        for pid in e["evidence"]:
            _upsert(con, "event_evidence", {"event_id": e["id"], "passage_id": pid})
        links += [(e["id"], l) for l in e.get("links", [])]
    for from_event, l in links:  # 相手の出来事が入ってから付ける
        _upsert(
            con,
            "event_links",
            {
                "from_event": from_event,
                "to_event": l["to"],
                "kind": l["kind"],
                "certainty": l.get("certainty", "明記"),
                "note": l.get("note"),
            },
        )

    for r in records.get("relations", []):
        if _protected(con, "relations", r["id"], review_of(r), report):
            continue
        if not r.get("evidence"):
            raise DataError("根拠の無い関係は入れない: %s" % r["id"])
        _upsert(
            con,
            "relations",
            {
                "id": r["id"],
                "person_id": r["person"],
                "kind": r["kind"],
                "other_id": r["other"],
                "layer": r["layer"],
                "note": r.get("note"),
                "review": review_of(r),
            },
        )
        con.execute("DELETE FROM relation_evidence WHERE relation_id = ?", (r["id"],))
        for pid in r["evidence"]:
            _upsert(con, "relation_evidence", {"relation_id": r["id"], "passage_id": pid})

    for s in records.get("surveys", []):
        _upsert(
            con,
            "surveys",
            {"person_id": s["person"], "topic": s["topic"], "status": s["status"], "note": s.get("note")},
        )
    return report


def load_notes(con, records: dict, default_review: Optional[str] = None) -> List[str]:
    """メモを入れる。指す先の記録があることを確かめるので、記録を全部入れた後に呼ぶ。"""
    report: List[str] = []
    ref_tables = {"出来事": ("events", "events"), "関係": ("relations", "relations"), "根拠": ("passages", "evidence")}
    for n in records.get("notes", []):
        review = n.get("review") or default_review or records.get("review")
        if _protected(con, "notes", n["id"], review, report):
            continue
        persons = ([n["person"]] if n.get("person") else []) + list(n.get("persons", []))
        if not persons:
            raise DataError("メモに人物が無い: %s" % n["id"])
        seq = con.execute("SELECT COALESCE(MAX(seq), 0) + 1 FROM notes WHERE id != ?", (n["id"],)).fetchone()[0]
        old = con.execute("SELECT seq FROM notes WHERE id = ?", (n["id"],)).fetchone()
        _upsert(
            con,
            "notes",
            {
                "id": n["id"],
                "seq": old["seq"] if old else seq,
                "kind": n["kind"],
                "question": n.get("question"),
                "title": n["title"],
                "detail": n["detail"],
                "author": n["author"],
                "certainty": n.get("certainty"),
                "status": n.get("status", "未着手"),
                "next_step": n.get("next_step"),
                "resolution": n.get("resolution"),
                "noted_on": n["date"],
                "review": review,
            },
        )
        con.execute("DELETE FROM note_persons WHERE note_id = ?", (n["id"],))
        con.execute("DELETE FROM note_refs WHERE note_id = ?", (n["id"],))
        for pid in persons:
            if not con.execute("SELECT 1 FROM persons WHERE id = ?", (pid,)).fetchone():
                raise DataError("メモ %s が指す人物が無い: %s" % (n["id"], pid))
            _upsert(con, "note_persons", {"note_id": n["id"], "person_id": pid})
        for ref_kind, (table, key) in ref_tables.items():
            for ref_id in n.get(key, []):
                if not con.execute("SELECT 1 FROM %s WHERE id = ?" % table, (ref_id,)).fetchone():
                    raise DataError("メモ %s が指す%sが無い: %s" % (n["id"], ref_kind, ref_id))
                _upsert(con, "note_refs", {"note_id": n["id"], "ref_kind": ref_kind, "ref_id": ref_id})
    return report


def _identify(con, passage_id: str, name: str, person_id: str, spec: dict) -> str:
    """登場と同定を 1 件入れる。呼び方が引用に無ければ止める。有効な同定なら登場の番号を返す。"""
    row = con.execute("SELECT quote FROM passages WHERE id = ?", (passage_id,)).fetchone()
    if not row:
        raise DataError("登場が指す根拠が無い: %s" % passage_id)
    if name not in row["quote"]:
        raise DataError("呼び方「%s」が根拠 %s の引用に無い" % (name, passage_id))
    person = con.execute("SELECT name FROM persons WHERE id = ?", (person_id,)).fetchone()
    if not person:
        raise DataError("同定の先の人物が無い: %s" % person_id)
    names = [person["name"]] + [r["name"] for r in con.execute(
        "SELECT name FROM person_names WHERE person_id = ? AND kind NOT LIKE '検索用%'", (person_id,))]
    full = any(n in name for n in names)
    certainty = spec.get("id_certainty") or spec.get("certainty") or ("明記" if full else "文脈")
    reason = spec.get("id_reason") or spec.get("reason") or (
        "姓名（または字）が書かれている。同姓同名の別人でないことは、伝の文脈による。" if full
        else "名や官だけで書かれている。伝の文脈から。")
    status = spec.get("id_status") or spec.get("status") or "有効"
    mention_id = "%s:%s" % (passage_id, name)
    _upsert(con, "mentions", {"id": mention_id, "passage_id": passage_id, "name": name})
    _upsert(con, "identifications", {
        "mention_id": mention_id, "person_id": person_id, "certainty": certainty, "reason": reason,
        "author": spec.get("id_author") or spec.get("author") or "AI", "status": status})
    return mention_id if status == "有効" else ""


def load_mentions(con, records: dict) -> None:
    """登場と同定を入れる。根拠と人物が全部入ってから呼ぶ。

    出来事の「関わった者」で人物を指しているものは、その出来事の根拠の中から呼び方を探して登場にする。
    同定を取り消したもの（id_status が「取り消し」）は、関わった者から人物を外す。同定の行は残す。
    """
    for e in records.get("events", []):
        for part in e.get("participants", []):
            if not part.get("person"):
                continue
            if not con.execute("SELECT 1 FROM event_participants WHERE event_id = ? AND role = ? AND name = ?",
                               (e["id"], part["role"], part["name"])).fetchone():
                continue  # 保護されて入らなかった出来事
            if part.get("implied"):
                continue  # 根拠に呼び方が無く、文脈だけで関わると読んだ者。登場は作らない
            found = [pid for pid in e["evidence"] if part["name"] in con.execute(
                "SELECT quote FROM passages WHERE id = ?", (pid,)).fetchone()["quote"]]
            if not found:
                raise DataError("出来事 %s の関わった者「%s」が、根拠の引用に無い。implied を付けるか、根拠を足す"
                                % (e["id"], part["name"]))
            mention_id = _identify(con, found[0], part["name"], part["person"], part)
            if mention_id:
                con.execute("UPDATE event_participants SET mention_id = ? WHERE event_id = ? AND role = ? AND name = ?",
                            (mention_id, e["id"], part["role"], part["name"]))
            else:
                con.execute("UPDATE event_participants SET person_id = NULL, party_kind = '未登録', mention_id = ? "
                            "WHERE event_id = ? AND role = ? AND name = ?",
                            ("%s:%s" % (found[0], part["name"]), e["id"], part["role"], part["name"]))
    for m in records.get("mentions", []):  # 出来事にしていない登場
        _identify(con, m["passage"], m["name"], m["person"], m)


def load_all(path: Path, data_dir: Path = DATA_DIR, sources_dir: Path = SOURCES_DIR) -> List[str]:
    """sources/ と data/*.json を全部入れる。失敗したら何も入れない。"""
    volumes = load_volumes(sources_dir)
    con = connect(path)
    report: List[str] = []
    try:
        con.execute("BEGIN")
        con.execute("PRAGMA defer_foreign_keys = ON")  # ファイルの順によらず入れる
        load_sources(con, sources_dir)
        files = [json.loads(f.read_text(encoding="utf-8")) for f in sorted(Path(data_dir).glob("*.json"))]
        for records in files:
            report += load_records(con, records, volumes)
        for records in files:  # 登場とメモは、指す先の記録が全部入ってから
            load_mentions(con, records)
            report += load_notes(con, records)
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()
    return report

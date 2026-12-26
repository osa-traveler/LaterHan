"""データベースを作り、sources/ と data/ から投入する。

- 何度投入しても増えない（番号で置き換える）。
- 確認状態の高い行を、低い記録で上書きしない（機械抽出 < AI入力 < 人手確認済）。
- 根拠の引用は、底本の文字列にそのままあることを確かめてから入れる。
"""

import hashlib
import json
import re
import sqlite3
import urllib.parse
from pathlib import Path
from typing import Dict, List, Optional

from .offices import Catalog
from .wikitext import Heading, Volume, build_volume, is_biography_heading

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DB = ROOT / "build" / "laterhan.sqlite"
SOURCES_DIR = ROOT / "sources"
DATA_DIR = ROOT / "data"
SCHEMA = Path(__file__).resolve().parent / "schema.sql"
# 底本。sources/ の下の置き場の名。巻の番号は、底本をまたいで重ならない（三國志は「魏1」のように書く）
SOURCE_IDS = ("wikisource-skqs", "wikisource-skqs-sgz")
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
    con.executescript(SCHEMA.read_text(encoding="utf-8"))
    con.commit()
    con.close()


# ---- 底本 ----


def load_volumes(sources_dir: Path = SOURCES_DIR) -> Dict[str, Volume]:
    """sources/ のウィキテキストから、巻ごとの本文と注を組み立てる。"""
    volumes: Dict[str, Volume] = {}
    for source_id in SOURCE_IDS:
        base = Path(sources_dir) / source_id
        manifest = json.loads((base / "manifest.json").read_text(encoding="utf-8"))
        sections = base / "sections.json"  # 底本に伝ごとの見出しが無い巻の、伝の区切り（このプロジェクトで付けたもの）
        sections = json.loads(sections.read_text(encoding="utf-8"))["volumes"] if sections.exists() else {}
        for juan, v in manifest["volumes"].items():
            if juan in volumes:
                raise DataError("巻の番号が、二つの底本で重なる: %s" % juan)
            pages = []
            for n in range(v["first_page"], v["last_page"] + 1):
                title = "Page:%s/%d" % (v["djvu"], n)
                info = manifest["pages"][title]
                text = (base / info["file"]).read_text(encoding="utf-8")
                if hashlib.sha256(text.encode("utf-8")).hexdigest() != info["sha256"]:
                    raise DataError("取ってきたあとに変わっている: %s" % info["file"])
                pages.append((title, text))
            volumes[juan] = build_volume(pages, v["from_leaf"], v["to_leaf"])
            volumes[juan].source_id = source_id
            if juan in sections:
                set_sections(volumes[juan], juan, sections[juan])
    return volumes


def set_sections(volume: Volume, juan: str, sections: List[dict]) -> None:
    """巻の頭に並ぶ伝の名のかわりに、書き出しの文から決めた伝の区切りを置く。"""
    marks = []
    for s in sections:
        if volume.text.count(s["start"]) != 1:
            raise DataError("伝の書き出しが一つに決まらない（巻%s）: %s" % (juan, s["start"]))
        offset = volume.text.index(s["start"])
        marks.append(Heading(s["title"], volume.leaf_at(offset)[0], offset))
    if [m.offset for m in marks] != sorted(m.offset for m in marks):
        raise DataError("伝の区切りが、本文の順でない: 巻%s" % juan)
    kept = [h for h in volume.headings if not is_biography_heading(h.text)]
    volume.headings = sorted(kept + marks, key=lambda h: h.offset)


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
            # 注は直前の字に付く。伝の末の注を、次の伝のものとしない
            if quote in note.text and (bio is None or volume.heading_at(max(note.anchor - 1, 0)) == bio):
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


def _protected(con, table: str, row_id: str, review: str, report: list, key: str = "id") -> bool:
    """既にある行のほうが確認状態が高ければ、上書きしない。"""
    if review not in REVIEW_RANK:
        raise DataError("確認状態が決まりに無い（%s）: %s" % (row_id, review))
    old = con.execute("SELECT review FROM %s WHERE %s = ?" % (table, key), (row_id,)).fetchone()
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
    for source_id in SOURCE_IDS:
        base = Path(sources_dir) / source_id
        info = json.loads((base / "source.json").read_text(encoding="utf-8"))
        _upsert(con, "sources", dict(info, id=source_id))
        manifest = json.loads((base / "manifest.json").read_text(encoding="utf-8"))
        for title, p in manifest["pages"].items():
            _upsert(con, "source_pages", {
                "page_title": title,
                "source_id": source_id,
                "revid": p["revid"],
                "rev_timestamp": p["rev_timestamp"],
                "retrieved_at": p["retrieved_at"],
                "proofread": p["proofread"],
                "sha256": p["sha256"],
            })


def load_records(con, records: dict, volumes: Dict[str, Volume], default_review: Optional[str] = None) -> List[str]:
    """1 つのファイルぶんの記録を入れる。上書きしなかったものの一覧を返す。"""
    report: List[str] = []
    review_of = lambda r: r.get("review") or default_review or records.get("review")

    for p in records.get("persons", []):
        if _protected(con, "persons", p["id"], review_of(p), report):
            continue
        _upsert(con, "persons", {"id": p["id"], "name": p["name"], "sort": p.get("sort", "人物"), "note": p.get("note"), "review": review_of(p)})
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
                source_id=volumes[juan].source_id,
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
            {"person_id": s["person"], "topic": s["topic"], "status": s["status"], "grp": s.get("group"), "note": s.get("note")},
        )
    return report


def load_kinds(con, records: dict) -> None:
    """出来事の種類の一覧を入れる。"""
    groups = records.get("kind_groups")
    if not groups:
        return
    con.execute("DELETE FROM event_kinds")
    seq = 0
    for g in groups:
        for k in g["kinds"]:
            seq += 1
            if con.execute("SELECT 1 FROM event_kinds WHERE kind = ?", (k["kind"],)).fetchone():
                raise DataError("出来事の種類が二度出る: %s" % k["kind"])
            _upsert(con, "event_kinds", {"kind": k["kind"], "grp": g["group"], "seq": seq, "note": k.get("note")})


def check_kinds(con) -> None:
    """一覧に無い種類の出来事があれば止める。種類を足すときは data/kinds.json に書く。"""
    if not con.execute("SELECT 1 FROM event_kinds").fetchone():
        return  # 一覧を置いていないデータ（試験用など）では確かめない
    bad = con.execute(
        "SELECT e.kind, GROUP_CONCAT(e.id, ' ') AS ids FROM events e "
        "WHERE e.kind NOT IN (SELECT kind FROM event_kinds) GROUP BY e.kind").fetchall()
    if bad:
        raise DataError("種類の一覧（data/kinds.json）に無い種類: " + "、".join(
            "%s（%s）" % (r["kind"], r["ids"]) for r in bad))


def load_offices(con, files: List[dict]) -> None:
    """官の一覧を入れ、出来事の官を一つずつに割る。一覧に無い官名があれば止める。"""
    records = next((r for r in files if r.get("office_groups")), None)
    if not records:
        return  # 一覧を置いていないデータ（試験用など）では割らない
    try:
        catalog = Catalog(records)
    except ValueError as e:
        raise DataError(str(e))
    con.execute("DELETE FROM event_offices")
    con.execute("DELETE FROM offices")
    for seq, (title, group) in enumerate(catalog.rows, start=1):
        _upsert(con, "offices", {"title": title, "grp": group, "seq": seq})
    bad = []
    for e in con.execute("SELECT id, office FROM events WHERE office IS NOT NULL").fetchall():
        for seq, o in enumerate(catalog.read(e["office"]), start=1):
            if o["title"] is None:
                bad.append("%s（%s）" % (o["written"], e["id"]))
                continue
            _upsert(con, "event_offices", dict(o, event_id=e["id"], seq=seq))
    if bad:
        raise DataError("官の一覧（data/offices.json）に無い官名: " + "、".join(bad))


def load_ties(con, records: dict) -> None:
    """関わった者の役割と、関係の続柄の分類を入れる。"""
    groups = records.get("tie_groups")
    if not groups:
        return
    con.execute("DELETE FROM tie_kinds")
    marks = records.get("tie_marks", {})
    for seq, g in enumerate(groups, start=1):
        for source, key in (("役割", "roles"), ("続柄", "relations")):
            for name in g.get(key, []):
                if con.execute("SELECT 1 FROM tie_kinds WHERE source = ? AND name = ?", (source, name)).fetchone():
                    raise DataError("つながりの分類に二度出る（%s）: %s" % (source, name))
                _upsert(con, "tie_kinds", {
                    "source": source, "name": name, "grp": g["group"], "seq": seq,
                    "living": 0 if source == "役割" and name in marks.get("not_living", []) else 1,
                    "death": 1 if source == "役割" and name in marks.get("death", []) else 0})
    for key, names in marks.items():
        for name in names:
            if not con.execute("SELECT 1 FROM tie_kinds WHERE source = '役割' AND name = ?", (name,)).fetchone():
                raise DataError("つながりの印（%s）が、一覧に無い役割を指す: %s" % (key, name))


def check_ties(con) -> None:
    """一覧に無い役割・続柄があれば止める。足すときは data/ties.json に書く。"""
    if not con.execute("SELECT 1 FROM tie_kinds").fetchone():
        return  # 一覧を置いていないデータ（試験用など）では確かめない
    for source, sql in (
        ("役割", "SELECT role AS name, GROUP_CONCAT(event_id, ' ') AS ids FROM event_participants GROUP BY role"),
        ("続柄", "SELECT kind AS name, GROUP_CONCAT(id, ' ') AS ids FROM relations GROUP BY kind"),
    ):
        known = {r["name"] for r in con.execute("SELECT name FROM tie_kinds WHERE source = ?", (source,))}
        bad = [r for r in con.execute(sql) if r["name"] not in known]
        if bad:
            raise DataError("つながりの分類（data/ties.json）に無い%s: " % source + "、".join(
                "%s（%s）" % (r["name"], r["ids"]) for r in bad))


def load_eras(con, records: dict, default_review: Optional[str] = None) -> List[str]:
    """年号の一覧を入れる。根拠（本紀の記事）が入ってから呼ぶ。"""
    report: List[str] = []
    basis = records.get("era_basis")
    for seq, a in enumerate(records.get("eras", []), start=1):
        review = a.get("review") or default_review or records.get("review")
        if _protected(con, "eras", a["id"], review, report):
            continue
        if not a.get("evidence"):
            raise DataError("根拠の無い年号は入れない: %s" % a["id"])
        if a["end"] < a["start"]:
            raise DataError("年号の終わりが始まりより前: %s" % a["id"])
        _upsert(con, "eras", {
            "id": a["id"], "seq": seq, "name": a["name"], "start_year": a["start"], "end_year": a["end"],
            "juan": a.get("juan"), "basis": a.get("basis") or basis, "note": a.get("note"), "review": review})
        con.execute("DELETE FROM era_names WHERE era_id = ?", (a["id"],))
        con.execute("DELETE FROM era_evidence WHERE era_id = ?", (a["id"],))
        for n in a.get("names", []):
            _upsert(con, "era_names", {"era_id": a["id"], "name": n["name"], "kind": n["kind"]})
        for pid in a["evidence"]:
            row = con.execute("SELECT quote FROM passages WHERE id = ?", (pid,)).fetchone()
            if not row:
                raise DataError("年号 %s が指す根拠が無い: %s" % (a["id"], pid))
            _upsert(con, "era_evidence", {"era_id": a["id"], "passage_id": pid})
    return report


NUMERALS = {"元": 1, "一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}


def year_number(text: str) -> Optional[int]:
    """「元」「九」「十一」「二十三」を数にする。読めなければ None。"""
    if text in NUMERALS:
        return NUMERALS[text]
    if "十" in text and all(c in NUMERALS or c == "十" for c in text) and "元" not in text:
        tens, _, ones = text.partition("十")
        if len(tens) <= 1 and len(ones) <= 1:
            return (NUMERALS[tens] if tens else 1) * 10 + (NUMERALS[ones] if ones else 0)
    return None


def era_names(con) -> Dict[str, str]:
    """年号の書き方（別の表記を含む）から、年号の番号を引く表。"""
    names = {r["name"]: r["id"] for r in con.execute("SELECT id, name FROM eras")}
    for r in con.execute("SELECT era_id, name FROM era_names"):
        if names.setdefault(r["name"], r["era_id"]) != r["era_id"]:
            raise DataError("同じ書き方の年号が二つある: %s" % r["name"])
    return names


def load_dates(con, records: dict) -> None:
    """出来事の「時」を年号の一覧に引き当てる。年号が全部入ってから呼ぶ。

    原文が「延熹二年」「永和中」のように年号で始まれば、そのまま引き当てる（明記）。
    年号が省かれているものは、記録に date_reading（年号・年・確かさ・理由）があるときだけ引き当てる。
    原文の書き方（date_original）は変えない。
    """
    names = era_names(con)
    for e in records.get("events", []):
        spec = e.get("date_reading")
        text = e.get("date_original") or ""
        era_id = year = certainty = reason = None
        if spec and spec.get("era") is None:  # 原文は年号に見えるが、引き当てないと決めたもの
            if not spec.get("reason"):
                raise DataError("出来事 %s の時の読みに理由が無い" % e["id"])
            reason = spec["reason"]
        elif spec:
            if spec["era"] not in names:
                raise DataError("出来事 %s の時の読みが指す年号が無い: %s" % (e["id"], spec["era"]))
            if not spec.get("reason"):
                raise DataError("出来事 %s の時の読みに理由が無い" % e["id"])
            era_id, year = names[spec["era"]], spec.get("year")
            certainty, reason = spec.get("certainty", "文脈"), spec["reason"]
        else:
            for name in sorted(names, key=len, reverse=True):
                if not text.startswith(name):
                    continue
                rest = text[len(name):]
                if rest in ("中", "初", "末"):
                    era_id, certainty = names[name], "明記"
                else:  # 「建武元年正月」のように、年のあとに月などが続いてもよい
                    m = re.match(r"(元|[一二三四五六七八九十]{1,3})年", rest)
                    if m and year_number(m.group(1)):
                        era_id, year, certainty = names[name], year_number(m.group(1)), "明記"
                break
        if era_id and year is not None:
            a = con.execute("SELECT * FROM eras WHERE id = ?", (era_id,)).fetchone()
            if not 1 <= year <= a["end_year"] - a["start_year"] + 1:
                raise DataError("出来事 %s：%s に %d 年は無い" % (e["id"], a["name"], year))
        con.execute(
            "UPDATE events SET era_id = ?, era_year = ?, date_certainty = ?, date_reason = ? "
            "WHERE id = ? AND review = ?",  # 保護されて入らなかった出来事には触らない
            (era_id, year, certainty, reason, e["id"], e.get("review") or records.get("review")))


def western(era, year: Optional[int]) -> str:
    """年号と年から、西暦の書き方を作る。年が無ければ年号の範囲。"""
    if year is None:
        if era["start_year"] == era["end_year"]:
            return "西暦%d年" % era["start_year"]
        return "西暦%d〜%d年" % (era["start_year"], era["end_year"])
    return "西暦%d年" % (era["start_year"] + year - 1)


def load_tenures(con, records: dict) -> List[str]:
    """三公の在任を入れる。人物・年号・根拠が全部入ってから呼ぶ。"""
    report: List[str] = []
    names = era_names(con)
    seqs: Dict[str, int] = {}
    last: Dict[str, int] = {}
    for t in records.get("tenures", []):
        seat = t["seat"]
        seqs[seat] = seqs.get(seat, 0) + 1
        row = {"id": t["id"], "seat": seat, "seq": seqs[seat], "title": t["title"], "duty": t.get("duty"),
               "name": t["name"], "person_id": t.get("person"), "end_kind": t["end"]["kind"],
               "end_to": t["end"].get("to"), "note": t.get("note"), "review": t.get("review") or records.get("review")}
        if t.get("person") and not con.execute("SELECT 1 FROM persons WHERE id = ?", (t["person"],)).fetchone():
            raise DataError("在任 %s が指す人物が無い: %s" % (t["id"], t["person"]))
        west = {}
        for side in ("start", "end"):
            d = t[side]
            if d["era"] not in names:
                raise DataError("在任 %s が指す年号が無い: %s" % (t["id"], d["era"]))
            if not con.execute("SELECT 1 FROM passages WHERE id = ?", (d["passage"],)).fetchone():
                raise DataError("在任 %s が指す根拠が無い: %s" % (t["id"], d["passage"]))
            era = con.execute("SELECT * FROM eras WHERE id = ?", (names[d["era"]],)).fetchone()
            if not 1 <= d["year"] <= era["end_year"] - era["start_year"] + 1:
                raise DataError("在任 %s：%s に %d 年は無い" % (t["id"], d["era"], d["year"]))
            west[side] = era["start_year"] + d["year"] - 1
            row.update({side + "_era": era["id"], side + "_year": d["year"], side + "_month": d.get("month"),
                        side + "_day": d.get("day"), side + "_passage": d["passage"]})
        if not last.get(seat, 0) <= west["start"] <= west["end"]:
            raise DataError("在任 %s の年が、前の人か本人の退任と前後する" % t["id"])
        last[seat] = west["end"]
        if not _protected(con, "tenures", t["id"], row["review"], report):
            _upsert(con, "tenures", row)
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


def load_places(con, records: dict) -> List[str]:
    """場所の表を入れる。"""
    report: List[str] = []
    for p in records.get("places", []):
        review = p.get("review") or records.get("review")
        if _protected(con, "places", p["id"], review, report):
            continue
        if not (p["commandery"] or p["county"]):
            raise DataError("郡も県も無い場所: %s" % p["id"])
        if p.get("lat") is not None and not all(p.get(k) for k in ("coord_source", "coord_date", "coord_basis")):
            raise DataError("座標の出どころ・取った日・根拠が無い: %s" % p["id"])
        row = {k: p.get(k) for k in ("id", "province", "commandery", "county", "lat", "lon", "coord_source",
                                     "coord_date", "coord_basis", "precision")}
        _upsert(con, "places", dict(
            row, province_basis=p.get("province_basis") or records.get("province_basis"), review=review))
    return report


def _is_biography_of(con, biography: Optional[str], person_id: str) -> bool:
    """伝の見出し（附伝の括弧を除く）が、その人のものか。"""
    head = re.split("[（(]", biography or "")[0]
    names = [r["name"] for r in con.execute(
        "SELECT name FROM persons WHERE id = ? UNION SELECT name FROM person_names WHERE person_id = ? "
        "AND (kind LIKE '%表記%' OR kind LIKE '%別名%')", (person_id, person_id))]
    return any(head.startswith(n) for n in names)


def _names_emperor(con, passage, person_id: str) -> bool:
    """本紀には伝の見出しが無い。引用がその帝の諱（「諱秀」）を書いていれば、その人のものと見る。"""
    if passage["biography"]:
        return False
    names = con.execute("SELECT name FROM person_names WHERE person_id = ? AND kind = '諱'", (person_id,))
    return any("諱" + r["name"] in passage["quote"] for r in names)


def load_origins(con, records: dict) -> List[str]:
    """本貫を入れる。人物・場所・引用が全部入ってから呼ぶ。"""
    report: List[str] = []

    def need(table: str, row_id: str, person: str, what: str):
        row = con.execute("SELECT * FROM %s WHERE id = ?" % table, (row_id,)).fetchone()
        if not row:
            raise DataError("本貫（%s）が指す%sが無い: %s" % (person, what, row_id))
        return row

    for o in records.get("origins", []):
        person, review = o["person"], o.get("review") or records.get("review")
        need("persons", person, person, "人物")
        if _protected(con, "origins", person, review, report, key="person_id"):
            continue
        place = need("places", o["place"], person, "場所")
        passage = need("passages", o["passage"], person, "引用")
        via, links = o.get("via", []), o.get("via_evidence", [])
        missing = [n for n in (place["commandery"], place["county"]) if n and n not in passage["quote"]]
        if missing and not (o.get("variant") and o.get("note")):
            raise DataError("本貫（%s）の引用 %s に「%s」が無い。字体の違いなら variant を付け、note に書く"
                            % (person, o["passage"], "・".join(missing)))
        if o.get("variant") and not missing:
            raise DataError("本貫（%s）は引用と字が合っているのに、variant が付いている" % person)
        if len(via) != len(links):
            raise DataError("本貫（%s）の、たどった人とつながりの根拠の数が合わない" % person)
        if person in via or len(set(via)) != len(via):
            raise DataError("本貫（%s）の、たどった人が重なっている" % person)
        for v, l in zip(via, links):
            need("persons", v, person, "たどった人")
            need("passages", l, person, "つながりの根拠")
        if via and not (_is_biography_of(con, passage["biography"], via[-1]) or _names_emperor(con, passage, via[-1])):
            raise DataError("本貫（%s）の引用 %s は、たどった先の人（%s）の伝のものでない" % (person, o["passage"], via[-1]))
        _upsert(con, "origins", {
            "person_id": person, "place_id": o["place"], "passage_id": o["passage"],
            "certainty": o.get("certainty", "明記"), "variant": 1 if o.get("variant") else 0,
            "note": o.get("note"), "review": review})
        con.execute("DELETE FROM origin_via WHERE person_id = ?", (person,))
        con.execute("DELETE FROM origin_gaps WHERE person_id = ?", (person,))
        for seq, (v, l) in enumerate(zip(via, links), start=1):
            _upsert(con, "origin_via", {"person_id": person, "seq": seq, "via_person_id": v, "passage_id": l})
    for g in records.get("origin_gaps", []):
        need("persons", g["person"], g["person"], "人物")
        if not g.get("reason"):
            raise DataError("本貫を置けないわけが無い: %s" % g["person"])
        _upsert(con, "origin_gaps", {"person_id": g["person"], "reason": g["reason"]})
    return report


def check_unique_origins(files: List[dict]) -> None:
    """一人に本貫が二つ以上あれば止める。移った家は note に書く。"""
    seen = set()
    for records in files:
        for o in records.get("origins", []) + records.get("origin_gaps", []):
            if o["person"] in seen:
                raise DataError("一人に本貫が二つ以上ある（置けない人の一覧を含む）: %s" % o["person"])
            seen.add(o["person"])


def check_unique_ids(files: List[dict]) -> None:
    """記録の番号が、ファイルの中でも間でも重なっていないことを確かめる。重なると、後のものが前のものを黙って置き換える。"""
    for key in ("passages", "events", "relations", "notes", "places", "tenures"):
        seen = set()
        for records in files:
            for r in records.get(key, []):
                if r["id"] in seen:
                    raise DataError("番号が重なっている（%s）: %s" % (key, r["id"]))
                seen.add(r["id"])


def load_all(path: Path, data_dir: Path = DATA_DIR, sources_dir: Path = SOURCES_DIR) -> List[str]:
    """sources/ と data/*.json を全部入れる。失敗したら何も入れない。"""
    volumes = load_volumes(sources_dir)
    con = connect(path)
    con.executescript(SCHEMA.read_text(encoding="utf-8"))  # あとから足した表が無ければ作る
    report: List[str] = []
    try:
        con.execute("BEGIN")
        con.execute("PRAGMA defer_foreign_keys = ON")  # ファイルの順によらず入れる
        load_sources(con, sources_dir)
        files = [json.loads(f.read_text(encoding="utf-8")) for f in sorted(Path(data_dir).glob("*.json"))]
        check_unique_ids(files)
        check_unique_origins(files)
        for records in files:
            load_kinds(con, records)
            load_ties(con, records)
            report += load_records(con, records, volumes)
        check_kinds(con)
        check_ties(con)
        load_offices(con, files)
        for records in files:  # 年号は、根拠が入ってから
            report += load_eras(con, records)
        for records in files:  # 時の読み・登場・メモは、指す先の記録が全部入ってから
            load_dates(con, records)
            load_mentions(con, records)
            report += load_tenures(con, records)
            report += load_notes(con, records)
        for records in files:
            report += load_places(con, records)
        for records in files:  # 本貫は、場所と引用が全部入ってから
            report += load_origins(con, records)
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()
    return report

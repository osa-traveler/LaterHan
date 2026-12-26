"""照会のコマンド。

  python3 -m laterhan init [--force]     データベースを作る
  python3 -m laterhan load               sources/ と data/ から投入する（何度でも）
  python3 -m laterhan people             人物の一覧
  python3 -m laterhan timeline 胡廣      人物の履歴と根拠
  python3 -m laterhan evidence hg-e06    出来事の根拠
  python3 -m laterhan mentions 胡廣      どの記録に、どんな呼び方で出るか（登場と同定）
  python3 -m laterhan notes [胡廣]       メモ（未解決点・考察・調べたいこと）
                                        --kind 考察、--status 未着手 で絞る
  python3 -m laterhan stats 孝廉         科目ごとの集計
  python3 -m laterhan eras [延熹]        年号と西暦の一覧（名を付けると根拠も）
  python3 -m laterhan check [曹騰|108]    影印と見比べるための一覧（ページごと。--done で照合済み）
  python3 -m laterhan kinds [官歴]       出来事の種類と分類、件数（分類か種類を付けると出来事も）
  python3 -m laterhan sangong [太尉]      三公の在任を年の順に（人物でも引ける。--full で根拠）
  python3 -m laterhan text 黨錮          底本の本文と注を語で探す（記録に拾っていない記事も出る）
  python3 -m laterhan view               ビューワを開く（http://127.0.0.1:8025/。止めるのは Ctrl+C）
  python3 -m laterhan export             ビューワを build/site/ に書き出す（置けばそのまま動く）
  python3 -m laterhan site               GitHub Pages に出すページを site/ に書き出す
  python3 -m laterhan pages              公開する一式（site/ とビューワ）を build/pages/ に組み立てる
"""

import argparse
import sys
from pathlib import Path

from . import db, export, search, site


def find_person(con, key: str):
    rows = con.execute(
        "SELECT DISTINCT p.* FROM persons p LEFT JOIN person_names n ON n.person_id = p.id "
        "WHERE p.id = ? OR p.name = ? OR n.name = ?",
        (key, key, key),
    ).fetchall()
    if not rows:
        raise SystemExit("人物が見つからない: %s" % key)
    if len(rows) > 1:  # 名前の一致だけで一人に決めない
        raise SystemExit("一人に決まらない。番号で指す: " + "、".join(r["id"] for r in rows))
    return rows[0]


def passage_line(p) -> str:
    where = p["leaf_from"] if p["leaf_from"] == p["leaf_to"] else "%s〜%s" % (p["leaf_from"], p["leaf_to"])
    layer = p["layer"] + ("・" + p["cited_work"] if p["cited_work"] else "")
    checked = "影印と照合済" if p["scan_checked"] else "影印と未照合"
    common = "（通行の巻%s）" % p["juan_common"] if p["juan_common"] else ""
    juan = p["juan"][0] + "志 巻" + p["juan"][1:] if p["juan"][0] in "魏蜀吳" else "巻" + p["juan"]
    return "「%s」\n        %s %s%s%s %s［%s］%s\n        %s" % (
        p["quote"], p["title"], juan, common, p["biography"] or "", where, layer, checked, p["url"],
    )


def evidence_rows(con, table: str, key: str, row_id: str):
    return con.execute(
        "SELECT p.*, s.title FROM %s x JOIN passages p ON p.id = x.passage_id "
        "JOIN sources s ON s.id = p.source_id WHERE x.%s = ? ORDER BY p.layer DESC, p.char_offset" % (table, key),
        (row_id,),
    ).fetchall()


def date_text(con, e) -> str:
    """出来事の時。原文の書き方のあとに、年号の一覧から引いた西暦を括弧で添える。"""
    text = e["date_original"] or ""
    if not e["era_id"]:
        return text
    era = con.execute("SELECT * FROM eras WHERE id = ?", (e["era_id"],)).fetchone()
    west = db.western(era, e["era_year"])
    if e["date_reason"]:  # 原文に年号が無く、読んで補ったもの
        read = era["name"] + ("%d年" % e["era_year"] if e["era_year"] else "")
        return "%s（%sと読む・%s。%s）" % (text, read, e["date_certainty"], west)
    return "%s（%s）" % (text, west)


def event_head(con, e) -> str:
    what = e["kind"]
    if e["category"]:
        what += "（%s）" % e["category"]
    if e["office"]:
        what += " " + e["office"]
    when = " 時：%s" % date_text(con, e) if e["date_original"] else ""
    return "%s [%s] %s%s" % (e["id"], e["layer"], what, when)


def print_event(con, e, with_evidence: bool = True) -> None:
    print(event_head(con, e))
    print("    " + e["summary"])
    if e["date_reason"]:
        print("    時の読み：" + e["date_reason"])
    parts = con.execute("SELECT * FROM event_participants WHERE event_id = ? ORDER BY role, name", (e["id"],)).fetchall()
    if parts:
        print("    関わった者：" + "、".join(
            "%s＝%s%s" % (p["role"], p["name"], "" if p["person_id"] else "（未登録）") for p in parts))
    extra = [x for x in (
        "回数の原文：%s" % e["count_original"] if e["count_original"] else None,
        e["count_status"],
        "確かさ：%s" % e["certainty"] if e["certainty"] != "明記" else None,
        "確認：%s" % e["review"],
    ) if x]
    print("    " + " / ".join(extra))
    for l in con.execute("SELECT * FROM event_links WHERE from_event = ? ORDER BY to_event", (e["id"],)):
        print("    → %s：%s%s" % (l["kind"], l["to_event"], "（%s）" % l["certainty"] if l["certainty"] != "明記" else ""))
    if e["note"]:
        print("    注記：" + e["note"])
    if with_evidence:
        for p in evidence_rows(con, "event_evidence", "event_id", e["id"]):
            print("    根拠 " + passage_line(p))


def cmd_people(con, args) -> None:
    for p in con.execute("SELECT * FROM persons ORDER BY sort, id"):
        n = con.execute("SELECT COUNT(*) FROM events WHERE person_id = ?", (p["id"],)).fetchone()[0]
        names = [r["name"] for r in con.execute("SELECT name FROM person_names WHERE person_id = ? ORDER BY kind", (p["id"],))]
        print("%-12s %s%s%s 出来事 %d 件" % (p["id"], p["name"], "［国・部族］" if p["sort"] != "人物" else "", "（%s）" % "、".join(names) if names else "", n))


def cmd_timeline(con, args) -> None:
    person = find_person(con, args.person)
    print("# %s（%s）" % (person["name"], person["id"]))
    print("伝の中での順に並べる（年代の順ではない）。[注] は李賢注が引く別の書の伝え。")
    print("時は原文の書き方。括弧の西暦は年号の一覧（eras）から引いたもので、原文には無い。"
          "年の終わりの月は、西暦では翌年に入ることがある。\n")
    print("## 家族")
    for r in con.execute(
        "SELECT r.*, o.name AS other_name FROM relations r JOIN persons o ON o.id = r.other_id "
        "WHERE r.person_id = ? ORDER BY r.id", (person["id"],)):
        print("%s [%s] %s＝%s" % (r["id"], r["layer"], r["kind"], r["other_name"]))
        for e in con.execute("SELECT * FROM events WHERE person_id = ? AND kind = '官歴の記載'", (r["other_id"],)):
            print("    官：%s（%s）%s" % (e["office"], e["id"], " " + e["note"] if e["note"] else ""))
        if r["note"]:
            print("    注記：" + r["note"])
        for p in evidence_rows(con, "relation_evidence", "relation_id", r["id"]):
            print("    根拠 " + passage_line(p))
    print("\n## 履歴")
    for e in con.execute("SELECT * FROM events WHERE person_id = ? ORDER BY seq", (person["id"],)):
        print_event(con, e, not args.brief)
    print("\n## ほかの人の記録での登場")
    others = con.execute(
        "SELECT e.*, s.name AS subject, x.role, x.name AS written FROM event_participants x "
        "JOIN events e ON e.id = x.event_id JOIN persons s ON s.id = e.person_id "
        "WHERE x.person_id = ? AND e.person_id != ? ORDER BY e.person_id, e.seq", (person["id"], person["id"])).fetchall()
    for e in others:
        print("%s [%s] %sの%s%s に「%s」（%s）として" % (
            e["id"], e["layer"], e["subject"], e["kind"], " " + e["office"] if e["office"] else "", e["written"], e["role"]))
        print("    " + e["summary"])
    if not others:
        print("（なし）")
    print("\n## メモ（未解決点・考察・調べたいこと。史料の記録ではない）")
    print_notes(con, person["id"], None, None, False)


def print_notes(con, person_id, kind, status, with_evidence: bool) -> int:
    sql = "SELECT n.* FROM notes n WHERE 1 = 1"
    args = []
    if person_id:
        sql += " AND n.id IN (SELECT note_id FROM note_persons WHERE person_id = ?)"
        args.append(person_id)
    if kind:
        sql += " AND n.kind = ?"
        args.append(kind)
    if status:
        sql += " AND n.status = ?"
        args.append(status)
    rows = con.execute(sql + " ORDER BY n.seq", args).fetchall()
    for n in rows:
        print("%s [%s・%s] %s" % (n["id"], n["kind"], n["status"], n["title"]))
        if n["question"]:
            print("    きっかけの問い：" + n["question"])
        print("    " + n["detail"])
        who = "、".join(r["name"] for r in con.execute(
            "SELECT p.name FROM note_persons x JOIN persons p ON p.id = x.person_id WHERE x.note_id = ? ORDER BY p.id", (n["id"],)))
        print("    " + " / ".join(x for x in (
            "人物：" + who, "だれの考えか：" + n["author"],
            "確かさ：" + n["certainty"] if n["certainty"] else None, n["noted_on"]) if x))
        if n["next_step"]:
            print("    次に見るもの：" + n["next_step"])
        if n["resolution"]:
            print("    分かったこと：" + n["resolution"])
        refs = con.execute("SELECT * FROM note_refs WHERE note_id = ? ORDER BY ref_kind, ref_id", (n["id"],)).fetchall()
        ids = [r["ref_id"] for r in refs if r["ref_kind"] != "根拠"]
        if ids:
            print("    関わる記録：" + "、".join(ids))
        if with_evidence:
            for r in refs:
                if r["ref_kind"] == "根拠":
                    p = con.execute("SELECT p.*, s.title FROM passages p JOIN sources s ON s.id = p.source_id WHERE p.id = ?", (r["ref_id"],)).fetchone()
                    print("    根拠 " + passage_line(p))
    return len(rows)


def cmd_mentions(con, args) -> None:
    person = find_person(con, args.person)
    print("# %s（%s）の登場" % (person["name"], person["id"]))
    print("根拠の一節に、どんな呼び方で出て、なぜこの人物と見なしたか。\n")
    rows = con.execute(
        "SELECT m.*, i.certainty, i.reason, i.author, i.status, p.juan, p.juan_common, p.biography, p.layer, "
        "p.leaf_from, p.quote FROM identifications i JOIN mentions m ON m.id = i.mention_id "
        "JOIN passages p ON p.id = m.passage_id WHERE i.person_id = ? ORDER BY p.juan, p.char_offset, m.name",
        (person["id"],)).fetchall()
    for m in rows:
        events = [r["event_id"] for r in con.execute(
            "SELECT event_id FROM event_participants WHERE mention_id = ? ORDER BY event_id", (m["id"],))]
        print("「%s」 %s 巻%s（通行の巻%s）%s %s［%s］" % (
            m["name"], m["passage_id"], m["juan"], m["juan_common"], m["biography"] or "", m["leaf_from"], m["layer"]))
        print("    同定：%s / 確かさ：%s / 決めた者：%s" % (m["status"], m["certainty"], m["author"]))
        print("    理由：" + m["reason"])
        if events:
            print("    出来事：" + "、".join(events))
        if not args.brief:
            print("    原文：「%s」" % m["quote"])
    valid = sum(1 for m in rows if m["status"] == "有効")
    print("\n%d 件（有効 %d、取り消し %d）" % (len(rows), valid, len(rows) - valid))
    print("本人の伝の中で、主体として書かれている箇所は含まない（timeline で見る）。")


def cmd_notes(con, args) -> None:
    person = find_person(con, args.person) if args.person else None
    if person:
        print("# %s（%s）のメモ" % (person["name"], person["id"]))
    n = print_notes(con, person["id"] if person else None, args.kind, args.status, not args.brief)
    print("\n%d 件" % n)


def cmd_eras(con, args) -> None:
    rows = con.execute("SELECT * FROM eras ORDER BY seq").fetchall()
    if args.name:
        names = db.era_names(con)
        if args.name not in names:
            raise SystemExit("年号が見つからない: %s" % args.name)
        rows = [r for r in rows if r["id"] == names[args.name]]
    else:
        print("# 年号と西暦")
        print("年号は底本（本紀）の表記。西暦は本文には無く、下の出どころによる。")
        print("元年から数えて「元年の西暦＋年−1」で引き当てる。年の終わりの月は、西暦では翌年に入ることがある。\n")
    for a in rows:
        others = ["%s（%s）" % (r["name"], r["kind"]) for r in con.execute(
            "SELECT * FROM era_names WHERE era_id = ? ORDER BY name", (a["id"],))]
        span = "%d" % a["start_year"] if a["start_year"] == a["end_year"] else "%d〜%d" % (a["start_year"], a["end_year"])
        print("%-4s %s 巻%s%s" % (a["name"], span, a["juan"], " 別の書き方：" + "、".join(others) if others else ""))
        if a["note"]:
            print("    注記：" + a["note"])
        if args.name:
            print("    西暦の出どころ：" + a["basis"])
            print("    確認：" + a["review"])
            for p in evidence_rows(con, "era_evidence", "era_id", a["id"]):
                print("    根拠 " + passage_line(p))
    if not args.name:
        print("\n%d 件。西暦の出どころ：%s" % (len(rows), rows[0]["basis"] if rows else ""))


def cmd_check(con, args) -> None:
    """影印と見比べるための一覧。ページ（影印の画像）ごとに、そこに載る引用を並べる。"""
    where, params, label = ["p.scan_checked = ?"], [1 if args.done else 0], "全部"
    if args.target:
        if con.execute("SELECT 1 FROM passages WHERE juan = ?", (args.target,)).fetchone():
            where.append("p.juan = ?")
            params.append(args.target)
            label = "巻" + args.target
        else:
            person = find_person(con, args.target)
            label = person["name"]
            where.append(
                "p.id IN (SELECT x.passage_id FROM event_evidence x JOIN events e ON e.id = x.event_id WHERE e.person_id = ? "
                "UNION SELECT x.passage_id FROM relation_evidence x JOIN relations r ON r.id = x.relation_id WHERE r.person_id = ?)")
            params += [person["id"], person["id"]]
    rows = con.execute(
        "SELECT p.* FROM passages p WHERE %s ORDER BY p.page_title, p.char_offset, p.id" % " AND ".join(where), params).fetchall()
    pages = []
    for p in rows:
        if not pages or pages[-1][0] != p["page_title"]:
            pages.append((p["page_title"], p["url"], []))
        pages[-1][2].append(p)
    print("# 影印との照合：%s（%s %d 件、%d ページ）" % (label, "照合済み" if args.done else "未照合", len(rows), len(pages)))
    print("ページを開くと、右に影印の画像、左に文字起こしが出る。引用の字を画像と見比べる。")
    print("合っていたら、data/ の記録のその引用に \"scan_checked\": true を足して load する。")
    print("違っていたら、引用は直さず、メモ（未解決点）に書く。\n")
    for title, url, items in pages:
        print("## 巻%s %s　%s" % (items[0]["juan"], title.split("/")[-1] + " ページ", url))
        for p in items:
            leaf = p["leaf_from"] if p["leaf_from"] == p["leaf_to"] else "%s〜%s" % (p["leaf_from"], p["leaf_to"])
            mark = "[x]" if p["scan_checked"] else "[ ]"
            print("  %s %s %s［%s］「%s」" % (mark, p["id"], leaf, p["layer"], p["quote"]))


def cmd_kinds(con, args) -> None:
    rows = con.execute(
        "SELECT k.*, (SELECT COUNT(*) FROM events e WHERE e.kind = k.kind) AS n FROM event_kinds k ORDER BY k.seq").fetchall()
    if args.name:
        picked = [r for r in rows if args.name in (r["grp"], r["kind"])]
        if not picked:
            raise SystemExit("分類・種類が見つからない: %s" % args.name)
        for r in picked:
            print("## %s（分類：%s）%d 件 — %s" % (r["kind"], r["grp"], r["n"], r["note"] or ""))
            for e in con.execute(
                    "SELECT e.id, e.summary, p.name FROM events e JOIN persons p ON p.id = e.person_id "
                    "WHERE e.kind = ? ORDER BY e.id", (r["kind"],)):
                print("  %s %s：%s" % (e["id"], e["name"], e["summary"]))
        return
    print("# 出来事の種類")
    print("種類は data/kinds.json に登録したものだけを使う。分類は見るためのまとまり。")
    print("集計が頼る種類は、推薦・辞退・任命。\n")
    group = None
    for r in rows:
        if r["grp"] != group:
            group = r["grp"]
            total = sum(x["n"] for x in rows if x["grp"] == group)
            print("## %s（%d 件）" % (group, total))
        print("  %s %d — %s" % (r["kind"], r["n"], r["note"] or ""))
    print("\n%d 種類、%d 件" % (len(rows), sum(r["n"] for r in rows)))


def cmd_offices(con, args) -> None:
    rows = con.execute(
        "SELECT o.*, (SELECT COUNT(*) FROM event_offices x WHERE x.title = o.title) AS n FROM offices o ORDER BY o.seq").fetchall()
    if not args.name:
        print("# 官")
        print("官名は data/offices.json の一覧に引き当てる。数は、出来事に書かれた回数で、就いた人の数ではない。\n")
        group = None
        for r in rows:
            if r["grp"] != group:
                group = r["grp"]
                print("## %s（%d 件）" % (group, sum(x["n"] for x in rows if x["grp"] == group)))
            if r["n"]:
                print("  %s %d" % (r["title"], r["n"]))
        return
    found = con.execute(
        "SELECT x.*, e.kind, e.office, e.era_year, p.name AS person_name, r.name AS era_name, "
        "r.start_year + COALESCE(e.era_year, 1) - 1 AS west, "
        "(SELECT COUNT(*) FROM event_offices y WHERE y.event_id = x.event_id) AS together "
        "FROM event_offices x JOIN events e ON e.id = x.event_id JOIN persons p ON p.id = e.person_id "
        "LEFT JOIN eras r ON r.id = e.era_id WHERE x.title = ? OR x.written = ? OR x.place || x.title = ? "
        "ORDER BY west IS NULL, west, e.rowid", (args.name,) * 3).fetchall()
    if not found:
        raise SystemExit("官が見つからない: %s" % args.name)
    # 三國志が書いた同じ就任は、結んだ先（後漢書か、三國志の別の伝）の行にまとめる
    listed, also = {r["event_id"] for r in found}, {}
    for l in con.execute("SELECT from_event, to_event FROM event_links WHERE kind = '同事'"):
        if l["from_event"] in listed and l["to_event"] in listed:
            also.setdefault(l["to_event"], []).append(l["from_event"])
    merged = {i for ids in also.values() for i in ids}
    found = [r for r in found if r["event_id"] not in merged]
    print("# %s（%d 件）" % (args.name, len(found)))
    print("「ほかの官と一緒」の年は、出来事の年で、この官に就いた年とは限らない。\n")
    for r in found:
        when = "%d年ごろ" % r["west"] if r["west"] and r["era_year"] is None else "%d年" % r["west"] if r["west"] else "年不明"
        print("  %s %s：%s%s（%s、%s）%s" % (
            when, r["person_name"], r["written"], "［%s］" % r["duty"] if r["duty"] else "", r["kind"], r["event_id"],
            (" ほかの官と一緒" if r["together"] > 1 else "")
            + ("（三國志も書く：%s）" % "、".join(also[r["event_id"]]) if r["event_id"] in also else "")))


SEAT_WAS = {"太尉": "大司馬", "司徒": "大司徒", "司空": "大司空"}


def cmd_sangong(con, args) -> None:
    """三公の在任を、席ごとに年の順で出す。人を付ければ、その人の分だけ。"""
    seat = next((s for s, was in SEAT_WAS.items() if args.name in (s, was)), None)
    where, key = ("t.seat = ?", (seat,)) if seat else ("1", ())
    if args.name and not seat:
        rows = con.execute("SELECT 1 FROM tenures WHERE name = ?", (args.name,)).fetchone()
        where, key = ("t.name = ?", (args.name,)) if rows else ("t.person_id = ?", (find_person(con, args.name)["id"],))
    rows = con.execute(
        "SELECT t.*, a.name AS sera, a.start_year + t.start_year - 1 AS swest, b.name AS eera, "
        "b.start_year + t.end_year - 1 AS ewest FROM tenures t JOIN eras a ON a.id = t.start_era "
        "JOIN eras b ON b.id = t.end_era WHERE " + where +
        " ORDER BY CASE t.seat WHEN '太尉' THEN 1 WHEN '司徒' THEN 2 ELSE 3 END, t.seq", key).fetchall()
    if not rows:
        raise SystemExit("三公の在任が見つからない: %s" % args.name)
    print("# 三公の在任（%d 件、%d 人）" % (len(rows), len({r["person_id"] or r["name"] for r in rows})))
    print("本紀の任免の記事による。西暦は年号の年を直したもので、年の終わりの月は翌年に入ることがある。")
    print("建武二十七年（51）に、大司馬を太尉に改め、大司徒・大司空から「大」を取った。\n")
    shown = None
    for r in rows:
        if r["seat"] != shown:
            shown = r["seat"]
            print("## %s（建武二十七年より前は%s）" % (shown, SEAT_WAS[shown]))
        when = lambda s, era, west: "%d（%s%s年%s%s）" % (west, era, "元" if r[s + "_year"] == 1 else r[s + "_year"], r[s + "_month"] or "", r[s + "_day"] or "")
        end = "%sへ" % r["end_to"] if r["end_to"] else r["end_kind"]
        print("  %s %s：%s 〜 %s %s%s" % (
            r["id"], r["name"], when("start", r["sera"], r["swest"]), when("end", r["eera"], r["ewest"]), end,
            "［%s%s］" % (r["duty"], r["title"]) if r["duty"] else ""))
        if args.full:
            for key in ("start_passage", "end_passage"):
                p = con.execute("SELECT p.*, s.title FROM passages p JOIN sources s ON s.id = p.source_id WHERE p.id = ?", (r[key],)).fetchone()
                print("    根拠 " + passage_line(p))
        if r["note"]:
            print("    注記：" + r["note"])


def cmd_compare(con, args) -> None:
    """別の書や伝が書いた同じ出来事を、引用つきで並べる。"""
    person = find_person(con, args.person)["id"] if args.person else None
    rows = [r for r in con.execute(
        "SELECT l.*, a.person_id AS ap, b.person_id AS bp FROM event_links l JOIN events a ON a.id = l.from_event "
        "JOIN events b ON b.id = l.to_event WHERE l.kind = '同事' ORDER BY a.person_id, a.seq, l.rowid")
        if person in (None, r["ap"], r["bp"])]
    print("# 別の書・伝が書いた同じ出来事（%d 組）\n" % len(rows))
    for r in rows:
        for event_id in (r["from_event"], r["to_event"]):
            e = con.execute("SELECT e.*, p.name FROM events e JOIN persons p ON p.id = e.person_id WHERE e.id = ?", (event_id,)).fetchone()
            print("%s %s：%s" % (e["id"], e["name"], e["summary"]))
            for p in evidence_rows(con, "event_evidence", "event_id", event_id):
                print("    『%s』%s" % (p["title"], p["quote"]))
        print("    注記：%s\n" % r["note"] if r["note"] else "")


EDICT_SQL = (
    "SELECT e.*, p.name AS person_name, r.name AS era_name, r.start_year + COALESCE(e.era_year, 1) - 1 AS west "
    "FROM events e JOIN persons p ON p.id = e.person_id LEFT JOIN eras r ON r.id = e.era_id "
    "WHERE e.kind = '制度' OR (e.kind = '詔命' AND e.category IS NOT NULL) "
    "ORDER BY west IS NULL, west, e.rowid")
# 登用の入口に当たる種類。年表と当てるのは、これらのうち年の読めるもの。
ENTRY_KINDS = ("推薦", "試験", "辟召", "徴召", "招聘")


def edict_line(e) -> str:
    year = "%s%s年" % (e["era_name"], "元" if e["era_year"] == 1 else e["era_year"]) if e["era_year"] else "年不明"
    return "%s %s %s %s（%s） %s" % (year, e["date_original"] or "", e["person_name"], e["kind"], e["category"] or "-", e["id"])


def cmd_edicts_for(con, person) -> None:
    """人物の、登用の入口の出来事に、同じ年・前の年の詔と、そのとき効いていた決まりを当てる。"""
    edicts = [e for e in con.execute(EDICT_SQL) if e["west"] and e["era_year"]]
    print("# %s（%s）の登用と、そのときの詔・制度" % (person["name"], person["id"]))
    print("年の読める出来事だけを当てる。同じ年と前の年の詔、同じ科目でそれまでに出た最後の決まりを並べる。"
          "並ぶのは年が近いというだけで、その詔による挙だと史料が書いているとは限らない。\n")
    shown = 0
    rows = con.execute(
        "SELECT e.*, r.name AS era_name, r.start_year + e.era_year - 1 AS west FROM events e "
        "LEFT JOIN eras r ON r.id = e.era_id WHERE e.person_id = ? AND e.kind IN (%s) ORDER BY e.seq"
        % ",".join("?" * len(ENTRY_KINDS)), (person["id"],) + ENTRY_KINDS).fetchall()
    for e in rows:
        if not e["west"]:
            continue
        shown += 1
        print("%s 西暦%d年 %s" % (e["id"], e["west"], event_head(con, e).split(" ", 1)[1]))
        print("    " + e["summary"])
        near = [x for x in edicts if x["kind"] == "詔命" and e["west"] - 1 <= x["west"] <= e["west"]]
        for x in near:
            print("    詔：%s%s" % (edict_line(x), "【同じ科目】" if e["category"] and x["category"] == e["category"] else ""))
        rules = [x for x in edicts if x["kind"] == "制度" and x["category"] == e["category"] and x["west"] <= e["west"]] if e["category"] else []
        for x in rules[-2:]:
            print("    決まり：西暦%d年 %s" % (x["west"], edict_line(x)))
        if not near and not rules:
            print("    （当たる詔・決まりは、年表に無い）")
    undated = [e["id"] for e in rows if not e["west"]]
    if not shown:
        print("（年の読める出来事が無い）")
    if undated:
        print("\n年が読めず、当てられないもの：" + "、".join(undated))


def cmd_edicts(con, args) -> None:
    """推薦を命じる詔（詔命で科目のあるもの）と、制度の記事を、年の順に並べる。"""
    if args.person:
        cmd_edicts_for(con, find_person(con, args.person))
        return
    rows = con.execute(EDICT_SQL).fetchall()
    if args.word:
        rows = [e for e in rows if args.word in (e["category"] or "") or args.word in e["summary"]]
        if not rows:
            raise SystemExit("当てはまる記事が無い: %s" % args.word)
    print("# 推薦を命じる詔と、選挙の制度の記事" + ("（%s）" % args.word if args.word else ""))
    print("年の順。同じ年の中は記録の順で、月日の順とは限らない。本紀のほか、列伝と志の注の記事を含む。西暦は年号の一覧（eras）から引いたもので、原文には無い。"
          "年の終わりの月は、西暦では翌年に入ることがある。\n")
    for e in rows:
        if e["west"] and e["era_year"]:
            when = "西暦%d年 %s%s年" % (e["west"], e["era_name"], "元" if e["era_year"] == 1 else e["era_year"])
        elif e["era_id"]:
            when = db.western(con.execute("SELECT * FROM eras WHERE id = ?", (e["era_id"],)).fetchone(), None)
        else:
            when = "年不明"
        print("%s %s %s %s（%s） %s" % (when, e["date_original"] or "", e["person_name"], e["kind"], e["category"] or "-", e["id"]))
        print("    " + e["summary"])
        if args.full:
            if e["note"]:
                print("    注記：" + e["note"])
            for p in evidence_rows(con, "event_evidence", "event_id", e["id"]):
                print("    根拠 " + passage_line(p))
    by = {}
    for e in rows:
        by[e["kind"]] = by.get(e["kind"], 0) + 1
    print("\n%d 件（%s）" % (len(rows), "、".join("%s %d" % kv for kv in sorted(by.items()))))


# 人を挙げる・用いる側の役割（関わった者として書かれるもの）と、その出来事での本人の立場
PATRON_ROLES = {"推薦者": "挙げた", "辟した者": "辟した", "徴した者": "徴した", "招聘者": "招いた", "招いた者": "招いた",
                "発見者": "見いだした", "薦めさせた者": "薦めさせた", "用いた者": "用いた", "進言者": "用いるよう言った"}
# 本人が挙げる側の出来事で、相手に当たる役割
CLIENT_ROLES = ("被推薦者", "辟された者", "推し進められた者", "用いられた者")


def cmd_patrons(con, args) -> None:
    """だれが、だれを挙げ・辟し・徴し・薦めたかを、挙げた側から並べる。"""
    acts = {}  # 挙げた側（人物番号か、未登録の名）→ [(動き, 相手, 出来事)]

    def add(key, name, verb, target, e):
        acts.setdefault((key, name), []).append((verb, target, e))

    for x in con.execute(
            "SELECT x.role, x.name AS written, x.person_id AS actor_id, a.name AS actor, e.*, s.name AS subject FROM event_participants x "
            "JOIN events e ON e.id = x.event_id JOIN persons s ON s.id = e.person_id "
            "LEFT JOIN persons a ON a.id = x.person_id WHERE x.role IN (%s) ORDER BY e.rowid"
            % ",".join("?" * len(PATRON_ROLES)), tuple(PATRON_ROLES)):
        add(x["actor_id"] or "未登録:" + x["written"], x["actor"] or x["written"], PATRON_ROLES[x["role"]], x["subject"], (x, True))
    for x in con.execute(
            "SELECT x.role, x.name AS target, e.*, s.name AS subject FROM event_participants x "
            "JOIN events e ON e.id = x.event_id JOIN persons s ON s.id = e.person_id "
            "WHERE x.role IN (%s) AND e.kind IN ('人物の推薦', '人選', '任用') ORDER BY e.rowid"
            % ",".join("?" * len(CLIENT_ROLES)), CLIENT_ROLES):
        add(x["person_id"], x["subject"], "薦めた・用いた", x["target"], (x, False))
    if args.person:
        person = find_person(con, args.person)
        acts = {k: v for k, v in acts.items() if k[0] == person["id"]}
        if not acts:
            raise SystemExit("%s が人を挙げた・用いた記録は無い。" % person["name"])
    print("# 人を挙げた側から見た一覧")
    print("出来事の「関わった者」の役割（推薦者・辟した者・徴した者・発見者など）と、本人が人を薦めた出来事から拾う。"
          "書かれた名のまま拾うので、「公卿」「州郡」のような集団も出る。（未登録）は人物として登録していない名。\n")
    for (key, name), items in sorted(acts.items(), key=lambda kv: (-len(kv[1]), kv[0][1])):
        print("## %s%s %d 件" % (name, "（未登録）" if str(key).startswith("未登録:") else "", len(items)))
        for verb, target, (e, with_office) in items:
            # 官名は、挙げられた側の出来事のときだけ出す（本人の出来事の官名は、本人のそのときの官）
            what = e["kind"] + ("（%s）" % e["category"] if e["category"] else "") + (" " + e["office"] if e["office"] and with_office else "")
            print("  %s → %s：%s [%s] %s" % (verb, target, what, e["layer"], e["id"]))
            if not args.brief:
                print("      " + e["summary"])
    print("\n%d 者、%d 件" % (len(acts), sum(len(v) for v in acts.values())))


def cmd_evidence(con, args) -> None:
    e = con.execute("SELECT * FROM events WHERE id = ?", (args.event,)).fetchone()
    if not e:
        raise SystemExit("出来事が見つからない: %s" % args.event)
    print_event(con, e)


def outcome(con, event_id: str) -> str:
    """推薦が、就任・辞退のどちらにつながったかを、つながりから求める。"""
    declined = con.execute(
        "SELECT 1 FROM event_links l JOIN events e ON e.id = l.from_event "
        "WHERE l.to_event = ? AND l.kind = '応答' AND e.kind = '辞退'", (event_id,)).fetchone()
    if declined:
        return "辞退"
    seen, todo = set(), [event_id]
    while todo:
        cur = todo.pop()
        for l in con.execute(
            "SELECT e.id, e.kind FROM event_links l JOIN events e ON e.id = l.to_event "
            "WHERE l.from_event = ? AND l.kind = '経路'", (cur,)):
            if l["kind"] == "任命":
                return "就任"
            if l["id"] not in seen:
                seen.add(l["id"])
                todo.append(l["id"])
    return "不明"


def cmd_stats(con, args) -> None:
    topic = args.category
    print("# %s の推薦の集計" % topic)
    print("本文の記録だけを数える。注が引く別の伝えは、下に別に挙げる。\n")
    all_surveyed = con.execute(
        "SELECT p.id, p.name, s.status, s.grp, s.note FROM surveys s JOIN persons p ON p.id = s.person_id "
        "WHERE s.topic = ? ORDER BY p.id", (topic,)).fetchall()
    # 伝は調べたが、この科目の経路にそもそも乗らない人（宦者・女性・帝など）は、分母に入れない
    surveyed = [s for s in all_surveyed if s["status"] != "該当なし"]
    not_applicable = [s for s in all_surveyed if s["status"] == "該当なし"]
    excluded = con.execute(
        "SELECT id, name FROM persons WHERE sort = '人物' AND id NOT IN (SELECT person_id FROM surveys WHERE topic = ?) ORDER BY id",
        (topic,)).fetchall()
    print("## 分母（この科目について伝を調べた人物）：%d 人" % len(surveyed))
    for s in surveyed:
        print("  %s（%s）%s — %s" % (s["name"], s["id"], s["status"], s["note"] or ""))
    print("\n## 対象外：%d 人（伝は調べたが、この科目の経路に乗らない。分母に入れない）" % len(not_applicable))
    for s in not_applicable:
        print("  %s（%s）— %s" % (s["name"], s["id"], s["note"] or ""))
    print("\n## 除外：%d 人（理由：未調査。名前が出るだけで、本人の伝を調べていない）" % len(excluded))
    print("  " + "、".join(e["name"] for e in excluded))

    events = con.execute(
        "SELECT e.*, p.name AS person_name FROM events e JOIN persons p ON p.id = e.person_id "
        "WHERE e.kind = '推薦' AND e.category = ? AND e.person_id IN "
        "(SELECT person_id FROM surveys WHERE topic = ? AND status != '該当なし') "
        "ORDER BY e.person_id, e.seq", (topic, topic)).fetchall()
    main = [e for e in events if e["layer"] == "本文"]
    # 二つの書が書いた同じ推薦は、一件に数える（後漢書の側を残す）
    twice = [e for e in main if con.execute(
        "SELECT 1 FROM event_links l JOIN events o ON o.id = l.to_event "
        "WHERE l.from_event = ? AND l.kind = '同事' AND o.kind = '推薦'", (e["id"],)).fetchone()]
    main = [e for e in main if e not in twice]
    notes = [e for e in events if e["layer"] == "注"]
    results = {e["id"]: outcome(con, e["id"]) for e in main}
    # 同じ名の別人がいるので、番号で数える
    persons = sorted({(e["person_name"], e["person_id"]) for e in main})
    unsure = [e for e in main if e["count_status"] != "1件"]

    print("\n## 推薦（本文）")
    for e in main:
        print("  %s %s：%s → %s（%s）" % (e["id"], e["person_name"], e["summary"], results[e["id"]], e["count_status"]))
    print("\n## 数")
    print("  推薦を受けた人：%d 人 / 分母 %d 人（%s）" % (len(persons), len(surveyed), "、".join(n for n, _ in persons)))
    # 断った人ばかりの巻などを入れると分母が偏るので、組ごとにも出す
    groups = sorted({s["grp"] or "" for s in surveyed}, reverse=True)
    for g in groups if len(groups) > 1 else []:
        members = {s["id"] for s in surveyed if (s["grp"] or "") == g}
        got = [n for n, i in persons if i in members]
        print("    うち%s：%d 人 / %d 人（%s）" % (g or "そのほか", len(got), len(members), "、".join(got) or "なし"))
    print("  推薦の記録：%d 件（うち回数を決められない記録 %d 件。推薦の回数は「少なくとも %d 回」）"
          % (len(main), len(unsure), len(main)))
    for label in ("就任", "辞退", "不明"):
        who = sorted({e["person_name"] for e in main if results[e["id"]] == label})
        print("  この推薦から%s：%d 人（%s）" % (label if label != "不明" else "の行き先が不明", len(who), "、".join(who) or "なし"))
    recommended = {i for _, i in persons}
    missing = [s["name"] for s in surveyed if s["status"] == "記載あり" and s["id"] not in recommended]
    print("  欠損（記載ありとしたのに推薦の記録が無い）：%d 人%s" % (len(missing), "（%s）" % "、".join(missing) if missing else ""))

    if twice:
        print("\n## 三國志も書く同じ推薦（数に入れない）")
        for e in twice:
            print("  %s %s：%s" % (e["id"], e["person_name"], e["summary"]))
    print("\n## 注が引く別の伝え（数に入れない）")
    for e in notes:
        print("  %s %s：%s%s" % (e["id"], e["person_name"], e["summary"],
                                "［原文の回数：%s］" % e["count_original"] if e["count_original"] else ""))
    print("\n根拠は evidence <番号> で見る。")


def cmd_text(con, args) -> None:
    """底本を語で探し、前後の文と、その箇所を根拠にした記録の番号を出す。"""
    hits = search.search(db.load_volumes(), args.word, search.fold_table(db.DATA_DIR), args.juan)
    if args.layer:
        hits = [h for h in hits if h["layer"] == args.layer]
    size = len(args.word)
    for h in hits[: args.limit]:
        used = []
        for p in con.execute("SELECT id, quote, char_offset FROM passages WHERE juan = ? AND layer = ?",
                             (h["juan"], h["layer"])):
            start = p["char_offset"] if h["layer"] == "本文" else h["text"].find(p["quote"])
            if h["layer"] == "注" and (p["char_offset"] != h["offset"] or start == -1):
                continue
            if start < h["at"] + size and h["at"] < start + len(p["quote"]):
                used += [r[0] for r in con.execute(
                    "SELECT event_id FROM event_evidence WHERE passage_id = ? ORDER BY event_id", (p["id"],))]
        common = con.execute("SELECT juan_common FROM passages WHERE juan = ? AND juan_common IS NOT NULL LIMIT 1",
                             (h["juan"],)).fetchone()
        title = con.execute("SELECT title FROM sources WHERE id = ?", (h["source_id"],)).fetchone()
        text, at = h["text"], h["at"]
        print("%s 巻%s%s %s［%s・%s］ 記録：%s" % (
            title[0] if title else h["source_id"], h["juan"], "（通行の巻%s）" % common[0] if common else "",
            h["biography"] or "", h["leaf"], h["layer"], "、".join(dict.fromkeys(used)) or "無し"))
        print("    …%s【%s】%s…" % (text[max(at - args.width, 0) : at], text[at : at + size],
                                   text[at + size : at + size + args.width]))
    more = "（はじめの %d 件を出した。--limit で増やす）" % args.limit if len(hits) > args.limit else ""
    print("\n%d 件（本文 %d、注 %d）%s" % (len(hits), sum(h["layer"] == "本文" for h in hits),
                                      sum(h["layer"] == "注" for h in hits), more))


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="laterhan", description="後漢社会データベース（第一段階）")
    parser.add_argument("--db", type=Path, default=db.DEFAULT_DB, help="データベースの場所")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("init", help="データベースを作る")
    p.add_argument("--force", action="store_true", help="既にあれば消して作り直す")
    sub.add_parser("load", help="sources/ と data/ から投入する")
    sub.add_parser("people", help="人物の一覧")
    p = sub.add_parser("timeline", help="人物の履歴と根拠")
    p.add_argument("person")
    p.add_argument("--brief", action="store_true", help="根拠の原文を出さない")
    p = sub.add_parser("evidence", help="出来事の根拠")
    p.add_argument("event")
    p = sub.add_parser("mentions", help="どの記録に、どんな呼び方で出るか")
    p.add_argument("person")
    p.add_argument("--brief", action="store_true", help="原文を出さない")
    p = sub.add_parser("notes", help="メモ（未解決点・考察・調べたいこと）")
    p.add_argument("person", nargs="?")
    p.add_argument("--kind", choices=["未解決点", "考察", "調べたいこと"])
    p.add_argument("--status", choices=["未着手", "調べ中", "済み"])
    p.add_argument("--brief", action="store_true", help="根拠の原文を出さない")
    p = sub.add_parser("stats", help="科目ごとの推薦の集計")
    p.add_argument("category", nargs="?", default="孝廉")
    p = sub.add_parser("eras", help="年号と西暦の一覧")
    p.add_argument("name", nargs="?")
    p = sub.add_parser("check", help="影印と見比べるための一覧")
    p.add_argument("target", nargs="?", help="人物か、底本の巻")
    p.add_argument("--done", action="store_true", help="照合済みのものを出す")
    p = sub.add_parser("kinds", help="出来事の種類と分類")
    p.add_argument("name", nargs="?")
    p = sub.add_parser("offices", help="官の一覧と、その官が出る人")
    p.add_argument("name", nargs="?", help="官名（太尉、潁川太守 など）")
    p = sub.add_parser("sangong", help="三公（太尉・司徒・司空）の在任を年の順に")
    p.add_argument("name", nargs="?", help="官（太尉 など）か、人物")
    p.add_argument("--full", action="store_true", help="根拠の原文を出す")
    p = sub.add_parser("compare", help="別の書・伝が書いた同じ出来事を並べる")
    p.add_argument("person", nargs="?", help="人物（番号か名）")
    p = sub.add_parser("edicts", help="推薦を命じる詔と、選挙の制度の年表")
    p.add_argument("word", nargs="?", help="科目か、要約に含まれる語")
    p.add_argument("--full", action="store_true", help="注記と根拠の原文を出す")
    p.add_argument("--for", dest="person", help="人物の登用の出来事に、近い年の詔と決まりを当てる")
    p = sub.add_parser("patrons", help="人を挙げた・用いた側から見た一覧")
    p.add_argument("person", nargs="?")
    p.add_argument("--brief", action="store_true", help="要約を出さない")
    p = sub.add_parser("text", help="底本の本文と注を語で探す")
    p.add_argument("word", help="探す語（字体の違いはならして探す）")
    p.add_argument("--juan", help="底本の巻（96、104上、魏1 など）")
    p.add_argument("--layer", choices=["本文", "注"])
    p.add_argument("--limit", type=int, default=30, help="出す件数")
    p.add_argument("--width", type=int, default=40, help="前後に出す字数")
    p = sub.add_parser("view", help="ビューワを手元で開く")
    p.add_argument("--port", type=int, default=8025)
    p = sub.add_parser("export", help="ビューワを、置けばそのまま動くファイルに書き出す")
    p.add_argument("out", nargs="?", type=Path, default=export.DEFAULT_OUT)
    p = sub.add_parser("site", help="GitHub Pages に出すページを書き出す")
    p.add_argument("out", nargs="?", type=Path, default=site.DEFAULT_OUT)
    p = sub.add_parser("pages", help="公開する一式（site/ とビューワ）を組み立てる")
    p.add_argument("out", nargs="?", type=Path, default=site.PAGES_OUT)
    args = parser.parse_args(argv)

    try:
        if args.command == "init":
            db.init_db(args.db, args.force)
            print("作った: %s" % args.db)
            return 0
        if not args.db.exists():
            raise SystemExit("データベースが無い。先に init と load を実行する。")
        if args.command == "load":
            report = db.load_all(args.db)
            con = db.connect(args.db)
            counts = ["%s %d" % (t, con.execute("SELECT COUNT(*) FROM %s" % t).fetchone()[0])
                      for t in ("persons", "passages", "events", "relations", "event_links", "notes", "mentions", "eras", "tenures")]
            print("投入した: " + "、".join(counts))
            for line in report:
                print("  保護: " + line)
            return 0
        if args.command == "view":
            export.serve(args.db, args.port)
            return 0
        if args.command == "export":
            export.write_site(args.db, args.out)
            print("書き出した: %s" % args.out)
            return 0
        if args.command == "site":
            print("書き出した: %s" % site.write(args.db, args.out))
            return 0
        if args.command == "pages":
            print("組み立てた: %s" % site.write_pages(args.db, args.out))
            return 0
        con = db.connect(args.db)
        {"people": cmd_people, "timeline": cmd_timeline, "evidence": cmd_evidence, "mentions": cmd_mentions, "notes": cmd_notes, "stats": cmd_stats, "eras": cmd_eras, "kinds": cmd_kinds, "offices": cmd_offices, "sangong": cmd_sangong, "compare": cmd_compare, "check": cmd_check, "edicts": cmd_edicts, "patrons": cmd_patrons, "text": cmd_text}[args.command](con, args)
    except db.DataError as e:
        print("エラー: %s" % e, file=sys.stderr)
        return 1
    return 0

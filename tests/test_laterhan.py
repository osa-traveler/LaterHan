"""第一段階の完了条件を確かめる。

  python3 -m unittest discover -s tests -t .

底本の文字列は sources/ のものを使う。試験のために史実でない記録を data/ に混ぜない。
"""

import contextlib
import io
import json
import re
import tempfile
import unittest
from pathlib import Path

from laterhan import cli, db, export, search, site
from laterhan.offices import Catalog
from laterhan.wikitext import UnknownMarkup, build_volume, page_segments

PAGE = (
    '<noinclude><pagequality level="1" user="x" /></noinclude><section begin="葉1a" />\n'
    "{{gap|2em}}某傳{{small|子某}}<br>\n"
    "甲乙{{DL|右の行|左の行}}丙<br>\n"
    '<section end="葉1a" />\n'
    '<section begin="葉1b" />\n'
    "{{DL|注の続き{{SKchar|12}}|終わり}}丁<br>\n"
    '<section end="葉1b" /><noinclude></noinclude>'
)


class WikitextTest(unittest.TestCase):
    def test_main_text_and_notes_are_separated(self):
        vol = build_volume([("Page:x/1", PAGE)], "葉1a", "葉1b")
        self.assertEqual(vol.text, "甲乙丙丁")
        self.assertEqual([h.text for h in vol.headings], ["某傳（子某）"])
        # 双行の注は右、左の順。行をまたぐ注は一つにつなぐ。
        self.assertEqual([n.text for n in vol.notes], ["右の行左の行", "注の続き⟦SKchar:12⟧終わり"])
        self.assertEqual(vol.notes[0].anchor, 2)
        self.assertEqual(vol.leaf_at(3)[0], "葉1b")

    def test_note_on_heading_line_stays_in_heading(self):
        page = '<section begin="葉1a" />{{gap|2em}}某紀{{DL|題の|注}}<br>甲<section end="葉1a" />'
        vol = build_volume([("Page:x/1", page)], "葉1a", "葉1a")
        self.assertEqual([h.text for h in vol.headings], ["某紀（題の注）"])
        self.assertEqual(vol.text, "甲")

    def test_nested_markup(self):
        # 字間を詰めた行（DG）の中に注が、注の中に字下げ（gap）が入れ子で出る
        page = ('<section begin="葉1a" />{{DG|甲乙{{DL|右|左}}丙}}<br>\n'
                '丁{{DL|{{gap|1em}}注の|続き}}戊<br><section end="葉1a" />')
        vol = build_volume([("Page:x/1", page)], "葉1a", "葉1a")
        self.assertEqual(vol.text, "甲乙丙丁戊")
        self.assertEqual([(n.text, n.anchor) for n in vol.notes], [("右左", 2), ("注の続き", 4)])

    def test_second_series_of_characters(self):
        # 文字コードの無い字には、番号の並びが二つある。混ぜずに残す
        page = '<section begin="葉1a" />甲{{SKchar2|12}}乙{{SKchar|12}}<br><section end="葉1a" />'
        self.assertEqual(build_volume([("Page:x/1", page)], "葉1a", "葉1a").text, "甲⟦SKchar2:12⟧乙⟦SKchar:12⟧")

    def test_unknown_markup_stops(self):
        with self.assertRaises(UnknownMarkup):
            page_segments("Page:x/1", '<section begin="葉1a" />{{謎|甲}}<section end="葉1a" />')


class DatabaseTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.path = Path(cls.tmp.name) / "test.sqlite"
        db.init_db(cls.path)
        db.load_all(cls.path)
        cls.volumes = db.load_volumes()

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def setUp(self):
        self.con = db.connect(self.path)

    def tearDown(self):
        self.con.close()

    def counts(self):
        tables = ["sources", "source_pages", "persons", "person_names", "passages", "events",
                  "event_participants", "event_evidence", "event_links", "relations",
                  "relation_evidence", "surveys", "notes", "note_persons", "note_refs", "mentions", "identifications",
                  "eras", "era_names", "era_evidence", "places", "origins", "origin_via", "origin_gaps", "tenures"]
        return {t: self.con.execute("SELECT COUNT(*) FROM %s" % t).fetchone()[0] for t in tables}

    def run_cli(self, *argv):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            cli.main(["--db", str(self.path)] + list(argv))
        return out.getvalue()

    def test_reload_does_not_duplicate(self):
        before = self.counts()
        self.assertGreater(before["events"], 0)
        db.load_all(self.path)
        self.assertEqual(self.counts(), before)

    def test_init_refuses_to_overwrite(self):
        with self.assertRaises(db.DataError):
            db.init_db(self.path)

    def test_every_event_and_relation_has_evidence(self):
        for table, child, key in (("events", "event_evidence", "event_id"),
                                  ("relations", "relation_evidence", "relation_id")):
            orphans = self.con.execute(
                "SELECT id FROM %s WHERE id NOT IN (SELECT %s FROM %s)" % (table, key, child)).fetchall()
            self.assertEqual(orphans, [])

    def test_quotes_exist_in_source(self):
        for p in self.con.execute("SELECT * FROM passages"):
            vol = self.volumes[p["juan"]]
            if p["layer"] == "本文":
                self.assertEqual(vol.text[p["char_offset"]:p["char_offset"] + len(p["quote"])], p["quote"])
            else:
                self.assertTrue(any(p["quote"] in n.text for n in vol.notes))

    def test_quote_not_in_source_is_rejected(self):
        bad = {"review": "AI入力", "passages": [
            {"id": "x-p1", "juan": 74, "biography": "胡廣傳", "layer": "本文", "quote": "底本に無い文字列"}]}
        with self.assertRaises(db.DataError):
            db.load_records(self.con, bad, self.volumes)
        self.con.rollback()

    def test_event_without_evidence_is_rejected(self):
        bad = {"review": "AI入力", "events": [
            {"id": "x-e1", "person": "hu-guang", "kind": "任命", "layer": "本文", "summary": "x", "evidence": []}]}
        with self.assertRaises(db.DataError):
            db.load_records(self.con, bad, self.volumes)
        self.con.rollback()

    def test_human_checked_row_is_protected(self):
        data = json.loads((db.DATA_DIR / "hu-guang.json").read_text(encoding="utf-8"))
        event = next(e for e in data["events"] if e["id"] == "hg-e06")
        try:
            # 人が確かめて直した、という状態を作る（内容は変えず、注記だけ足す）。
            checked = dict(event, review="人手確認済", note="人が確かめた")
            db.load_records(self.con, {"events": [checked]}, self.volumes)
            # 同じ番号の、確認状態の低い記録を入れ直しても、上書きされない。
            report = db.load_records(self.con, {"review": "機械抽出", "events": [event]}, self.volumes)
            row = self.con.execute("SELECT review, note FROM events WHERE id = 'hg-e06'").fetchone()
            self.assertEqual((row["review"], row["note"]), ("人手確認済", "人が確かめた"))
            self.assertEqual(len(report), 1)
            # 関わった者と根拠も残っている。
            n = self.con.execute("SELECT COUNT(*) FROM event_evidence WHERE event_id = 'hg-e06'").fetchone()[0]
            self.assertEqual(n, 2)
        finally:
            self.con.rollback()

    def test_fa_zhen_and_fa_xiong_roles_are_distinct(self):
        roles = {(r["kind"], r["role"], r["person_id"]) for r in self.con.execute(
            "SELECT e.kind, p.role, p.person_id FROM event_participants p JOIN events e ON e.id = p.event_id "
            "WHERE e.person_id = 'hu-guang' AND p.person_id IN ('fa-zhen', 'fa-xiong')")}
        self.assertEqual(roles, {("発見", "発見者", "fa-zhen"), ("発見", "依頼者", "fa-xiong"),
                                 ("推薦", "推薦者", "fa-xiong")})

    def test_father_office_and_poverty_are_both_recorded(self):
        kinds = {r["kind"] for r in self.con.execute(
            "SELECT kind FROM events WHERE id IN ('hg-e02', 'hg-e03')")}
        self.assertEqual(kinds, {"官歴の記載", "境遇"})

    def test_text_search_folds_variants_and_shows_records(self):
        out = self.run_cli("text", "初仕郡挙孝廉", "--juan", "96")  # 底本は「舉」「亷」
        self.assertIn("【初仕郡舉孝亷】", out)
        self.assertIn("cf-e", out)
        self.assertIn("1 件（本文 1、注 0）", out)
        self.assertIn("0 件", self.run_cli("text", "無此語無此語"))

    def test_text_search_keeps_positions(self):
        table = search.fold_table(db.DATA_DIR)
        for key, char in table.items():  # 1 字を 1 字にならす。ならした先は、もう動かない
            self.assertEqual(len(char), 1)
            self.assertNotIn(ord(char), table)

    def test_li_gu_decline_is_not_counted_as_appointment(self):
        self.assertEqual(cli.outcome(self.con, "lg-e05"), "辞退")
        self.assertEqual(cli.outcome(self.con, "hg-e06"), "就任")
        row = self.con.execute("SELECT count_status FROM events WHERE id = 'lg-e05'").fetchone()
        self.assertEqual(row["count_status"], "件数不定")

    def test_stats_separates_people_and_records(self):
        out = self.run_cli("stats", "孝廉")
        # 李爕は伝を調べたが孝廉の記載が無い。分母には入り、推薦を受けた人には入らない。
        # 人を足すたびに数は変わるので、数は記録から数え直して比べる。
        denom = self.con.execute(
            "SELECT COUNT(*) FROM surveys WHERE topic = '孝廉' AND status != '該当なし'").fetchone()[0]
        got = self.con.execute(
            "SELECT COUNT(DISTINCT e.person_id) FROM events e JOIN surveys s ON s.person_id = e.person_id "
            "WHERE e.kind = '推薦' AND e.category = '孝廉' AND e.layer = '本文' "
            "AND s.topic = '孝廉' AND s.status != '該当なし'").fetchone()[0]
        # 荀彧の孝廉は二つの書が書く。一件に数え、三國志のほうは別に挙げる
        self.assertNotIn("sxy-e04", out.split("## 数")[0])
        self.assertIn("sxy-e04", out.split("三國志も書く同じ推薦")[1])
        self.assertIn("推薦を受けた人：%d 人 / 分母 %d 人" % (got, denom), out)
        self.assertGreater(denom, got)
        self.assertIn("李爕（li-xie）記載なし", out)
        self.assertRegex(out, r"推薦の記録：\d+ 件（うち回数を決められない記録 \d+ 件")
        took = out.split("この推薦から就任：")[1].split("\n")[0]
        for name in ("李膺", "第五倫", "胡廣"):
            self.assertIn(name, took)
        self.assertIn("李固", out.split("この推薦から辞退：")[1].split("\n")[0])
        # 宦者・女性・帝は、伝を調べても孝廉の分母に入れない。
        na = out.split("## 対象外")[1].split("## 除外")[0]
        for name in ("蔡倫", "班昭", "光武帝"):
            self.assertIn(name, na)
            self.assertNotIn(name + "（", out.split("## 対象外")[0])
        self.assertRegex(out, r"除外：\d+ 人（理由：未調査")
        # 注（謝承書）の「五察孝廉」は数に入れず、別に挙げる。
        self.assertIn("lg-e08", out.split("注が引く別の伝え")[-1])

    def test_notes_are_loaded_and_filtered(self):
        out = self.run_cli("notes", "李固", "--kind", "未解決点")
        self.assertIn("lg-q01 [未解決点・未着手] 孝廉に挙げられた回数", out)
        self.assertIn("「謝承書曰五察孝亷益州再舉茂才不應五府連辟皆辭以疾」", out)
        # 考察は、きっかけの問い・だれの考えか・確かさを持つ。
        out = self.run_cli("notes", "胡廣", "--kind", "考察", "--brief")
        self.assertIn("きっかけの問い：法眞が、窓の間から、何をみたんでしょうか", out)
        self.assertIn("だれの考えか：AI / 確かさ：推測", out)
        self.assertNotIn("[未解決点", out)
        # 人物をまたぐメモは、どちらの人物からも引ける。
        self.assertIn("th-q02", self.run_cli("notes", "李固", "--brief"))
        self.assertIn("th-q02", self.run_cli("timeline", "胡廣", "--brief"))
        # 法眞の伝を読んで済みになった。分かったことは、メモの側に残る。
        out = self.run_cli("notes", "--kind", "調べたいこと", "--status", "済み", "--brief")
        self.assertIn("hg-q13", out)
        self.assertIn("分かったこと：", out)
        self.assertIn("hg-q16", self.run_cli("notes", "--kind", "調べたいこと", "--status", "調べ中", "--brief"))

    def test_notes_do_not_change_records_or_stats(self):
        # メモは記録を指すだけ。出来事・関係・集計の表に行を足さない。
        tables = ("events", "relations", "event_links", "surveys")
        before = {t: self.con.execute("SELECT COUNT(*) FROM %s" % t).fetchone()[0] for t in tables}
        stats = self.run_cli("stats", "孝廉")
        note = {"review": "AI入力", "notes": [{
            "id": "x-q1", "kind": "考察", "person": "hu-guang", "title": "x", "detail": "x",
            "author": "AI", "certainty": "推測", "date": "2026-12-22", "events": ["hg-e06"]}]}
        try:
            db.load_notes(self.con, note)
            after = {t: self.con.execute("SELECT COUNT(*) FROM %s" % t).fetchone()[0] for t in tables}
            self.assertEqual(after, before)
            self.assertEqual(cli.outcome(self.con, "hg-e06"), "就任")
        finally:
            self.con.rollback()
        self.assertEqual(self.run_cli("stats", "孝廉"), stats)

    def test_note_pointing_to_missing_record_is_rejected(self):
        bad = {"review": "AI入力", "notes": [{
            "id": "x-q1", "kind": "考察", "person": "hu-guang", "title": "x", "detail": "x",
            "author": "AI", "date": "2026-12-22", "events": ["無い番号"]}]}
        with self.assertRaises(db.DataError):
            db.load_notes(self.con, bad)
        self.con.rollback()

    def test_hu_guang_appears_in_li_gu_biography(self):
        # 李固伝に出る胡廣が、同じ人物の番号に紐づく。呼び方と、そう見なした理由を持つ。
        rows = self.con.execute(
            "SELECT m.name, i.certainty FROM identifications i JOIN mentions m ON m.id = i.mention_id "
            "JOIN passages p ON p.id = m.passage_id WHERE i.person_id = 'hu-guang' AND p.juan = '93' "
            "AND i.status = '有効'").fetchall()
        self.assertEqual({(r["name"], r["certainty"]) for r in rows}, {("胡廣", "明記"), ("廣", "文脈")})
        out = self.run_cli("timeline", "胡廣", "--brief")
        self.assertIn("lg-e48 [本文] 李固の議 太尉 に「胡廣」（離反者）として", out)
        self.assertIn("同定：有効 / 確かさ：文脈", self.run_cli("mentions", "胡廣", "--brief"))

    def test_mention_must_be_in_quote(self):
        # 呼び方は、根拠の引用の中に無ければ入らない。
        bad = {"mentions": [{"passage": "lg-p45", "name": "引用に無い名", "person": "hu-guang"}]}
        with self.assertRaises(db.DataError):
            db.load_mentions(self.con, bad)
        bad = {"events": [{"id": "lg-e47", "evidence": ["lg-p45"],
                           "participants": [{"role": "共同者", "name": "胡廣", "person": "hu-guang"},
                                            {"role": "相手", "name": "冀", "person": "liang-ji"}]}]}
        db.load_mentions(self.con, bad)  # 引用にあるものは通る
        bad["events"][0]["evidence"] = ["lg-p01"]
        with self.assertRaises(db.DataError):
            db.load_mentions(self.con, bad)
        self.con.rollback()

    def test_revoked_identification_unlinks_person_but_keeps_records(self):
        # 同定を取り消すと、出来事から人物が外れる。出来事・引用・登場・同定の行は残る。
        revoked = {"events": [{"id": "lg-e52", "evidence": ["lg-p51", "lg-p52"], "participants": [
            {"role": "相手", "name": "胡廣", "person": "hu-guang", "id_status": "取り消し",
             "id_reason": "試験：別人と分かったとする"}]}]}
        try:
            db.load_mentions(self.con, revoked)
            row = self.con.execute("SELECT person_id, party_kind, mention_id FROM event_participants "
                                   "WHERE event_id = 'lg-e52' AND name = '胡廣'").fetchone()
            self.assertEqual((row["person_id"], row["party_kind"], row["mention_id"]), (None, "未登録", "lg-p51:胡廣"))
            ident = self.con.execute("SELECT status, reason FROM identifications WHERE mention_id = 'lg-p51:胡廣'").fetchone()
            self.assertEqual((ident["status"], ident["reason"]), ("取り消し", "試験：別人と分かったとする"))
            self.assertEqual(self.con.execute("SELECT COUNT(*) FROM events WHERE id = 'lg-e52'").fetchone()[0], 1)
            self.assertEqual(self.con.execute("SELECT COUNT(*) FROM passages WHERE id = 'lg-p51'").fetchone()[0], 1)
        finally:
            self.con.rollback()

    def test_hu_guang_office_summary_matches_appointments(self):
        # 本文の総括「一履司空再作司徒三登太尉又爲太傅」と、本文の任命の数が合う。
        rows = self.con.execute(
            "SELECT office, COUNT(*) AS n FROM events WHERE person_id = 'hu-guang' AND layer = '本文' "
            "AND kind IN ('任命', '昇進') AND office IN ('司空', '司徒', '太尉', '太傅') GROUP BY office").fetchall()
        self.assertEqual({r["office"]: r["n"] for r in rows}, {"司空": 1, "司徒": 2, "太尉": 3, "太傅": 1})

    def test_offices_are_split_and_catalogued(self):
        """まとめて書いた官は一つずつに割れ、任地と兼摂が分かれる。"""
        rows = lambda e: [tuple(r) for r in self.con.execute(
            "SELECT title, place, duty FROM event_offices WHERE event_id = ? ORDER BY seq", (e,))]
        self.assertEqual(rows("yb-e06")[0], ("刺史", "豫州", None))
        self.assertEqual(len([r for r in rows("yb-e06") if r[0] == "刺史"]), 4)
        missing = self.con.execute(
            "SELECT id FROM events WHERE office IS NOT NULL AND id NOT IN (SELECT event_id FROM event_offices)").fetchall()
        self.assertEqual(missing, [])

    def test_same_event_in_two_books(self):
        """「同事」は、三國志の出来事から、後漢書か、三國志の別の巻の出来事へ結ぶ。同じ巻の中では張らない。"""
        books, juans = (lambda e, c=c: {r[0] for r in self.con.execute(
            "SELECT DISTINCT p.%s FROM event_evidence x JOIN passages p ON p.id = x.passage_id WHERE x.event_id = ?" % c, (e,))}
            for c in ("source_id", "juan"))
        rows = self.con.execute("SELECT from_event, to_event FROM event_links WHERE kind = '同事'").fetchall()
        self.assertGreater(len(rows), 0)
        for r in rows:
            self.assertEqual(books(r["from_event"]), {"wikisource-skqs-sgz"}, r["from_event"])
            self.assertEqual(len(books(r["to_event"])), 1, r["to_event"])
            self.assertFalse(juans(r["from_event"]) & juans(r["to_event"]), r["from_event"])
        # 往復や輪にならない
        pairs = {(r["from_event"], r["to_event"]) for r in rows}
        self.assertFalse({(b, a) for a, b in pairs} & pairs)
        # 赤壁は、呉・蜀・魏の伝と後漢書の本紀の四つが結ばれる
        self.assertLessEqual({("sqn-e19", "sbe-e48"), ("sqn-e19", "wdj-e41"), ("sbe-e48", "wdj-e41"), ("wdj-e41", "xdi-e35")}, pairs)

    def test_unknown_office_is_not_read(self):
        catalog = Catalog({"office_chars": {"禄": "祿"}, "office_groups": [
            {"group": "中央", "titles": [{"title": "光祿大夫"}]},
            {"group": "郡", "titles": [], "local": [{"suffix": "太守", "title": "太守"}]}]})
        read = lambda t: [(o["title"], o["place"], o["duty"]) for o in catalog.read(t)]
        self.assertEqual(read("守光禄大夫・行南陽太守事"), [("光祿大夫", None, "守"), ("太守", "南陽", "行")])
        self.assertEqual(read("架空の官"), [(None, None, None)])

    def test_same_name_is_linked_or_explained(self):
        """登録した人と同じ姓名の者は、結び付けるか、別の人とした理由を残す。"""
        rows = self.con.execute(
            "SELECT p.event_id, p.name FROM event_participants p JOIN persons q ON q.name = p.name "
            "WHERE p.party_kind = '未登録' AND p.mention_id IS NULL").fetchall()
        self.assertEqual([tuple(r) for r in rows], [])

    def test_eras_are_continuous_and_have_evidence(self):
        rows = self.con.execute("SELECT * FROM eras ORDER BY seq").fetchall()
        self.assertEqual(rows[0]["name"], "建武")
        for a, b in zip(rows, rows[1:]):
            self.assertLessEqual(a["start_year"], a["end_year"])
            # 次の年号は、前の年号の最後の年か、その翌年に始まる
            self.assertIn(b["start_year"] - a["end_year"], (0, 1), "%s → %s" % (a["name"], b["name"]))
        missing = self.con.execute(
            "SELECT id FROM eras WHERE id NOT IN (SELECT era_id FROM era_evidence)").fetchall()
        self.assertEqual(missing, [])
        # 通行の表記でも引ける
        self.assertEqual(db.era_names(self.con)["建寧"], db.era_names(self.con)["建寜"])

    def test_tenures_follow_the_annals(self):
        """三公の在任：席ごとに、就任の記事が本紀に出る順に並ぶ。退任は就任より後で、次の人の就任より後にならない。"""
        order = {j: i for i, j in enumerate(["1上", "1下", "2", "3", "4", "5", "6", "7", "8", "9"])}
        at = {r["id"]: (order.get(r["juan"], -1), r["char_offset"], r["char_offset"] + len(r["quote"])) for r in
              self.con.execute("SELECT id, juan, char_offset, quote FROM passages WHERE id LIKE 'sg-%'")}
        for seat in ("太尉", "司徒", "司空"):
            rows = self.con.execute("SELECT * FROM tenures WHERE seat = ? ORDER BY seq", (seat,)).fetchall()
            self.assertGreater(len(rows), 60)
            for r in rows:
                self.assertLess(at[r["start_passage"]][:2], at[r["end_passage"]][::2], r["id"])
            for a, b in zip(rows, rows[1:]):
                self.assertLess(at[a["start_passage"]][:2], at[b["start_passage"]][:2], b["id"])
                self.assertLessEqual(at[a["end_passage"]][:2], at[b["start_passage"]][::2], b["id"])

    def test_tenure_titles_change_in_jianwu_27(self):
        old = {"太尉": "大司馬", "司徒": "大司徒", "司空": "大司空"}
        for r in self.con.execute("SELECT t.*, e.name AS era FROM tenures t JOIN eras e ON e.id = t.start_era"):
            before = r["era"] == "建武" and r["start_year"] < 27
            self.assertEqual(r["title"], old[r["seat"]] if before else r["seat"], r["id"])

    def test_tenures_name_known_persons(self):
        """登録した人と同じ姓名なら、結び付けるか、注記にわけを書く。"""
        rows = self.con.execute("SELECT t.id FROM tenures t JOIN persons p ON p.name = t.name "
                                "WHERE t.person_id IS NULL AND t.note IS NULL").fetchall()
        self.assertEqual([tuple(r) for r in rows], [])

    def test_sangong_command(self):
        out = self.run_cli("sangong", "太尉")
        self.assertIn("李固：144（建康元年八月）", out)
        self.assertNotIn("## 司徒", out)
        self.assertIn("司徒", self.run_cli("sangong", "胡廣", "--full"))

    def test_site_page_is_up_to_date(self):
        """site/ のページが、いまのデータから書き出したものと同じか。違えば `python3 -m laterhan site` で作り直す。"""
        page = (db.ROOT / "site" / "sangong.html").read_text(encoding="utf-8")
        self.assertTrue(page == site.sangong_page(self.con), "site/sangong.html が古い")
        self.assertEqual(page.count("<li id="), self.con.execute("SELECT COUNT(*) FROM tenures").fetchone()[0])

    def test_year_numbers(self):
        self.assertEqual([db.year_number(x) for x in ("元", "九", "十", "十一", "二十", "二十五")], [1, 9, 10, 11, 20, 25])
        self.assertIsNone(db.year_number("中"))

    def test_western_year_is_added_without_changing_original(self):
        e = self.con.execute("SELECT * FROM events WHERE id = 'hg-e32'").fetchone()
        self.assertEqual((e["date_original"], e["era_year"], e["date_certainty"]), ("延熹二年", 2, "明記"))
        self.assertIn("時：延熹二年（西暦159年）", self.run_cli("evidence", "hg-e32"))
        # 年号の省かれた「九年」は、原文のまま。読みと理由を別に持つ
        e = self.con.execute("SELECT * FROM events WHERE id = 'hg-e35'").fetchone()
        self.assertEqual((e["date_original"], e["era_year"], e["date_certainty"]), ("九年", 9, "文脈"))
        self.assertTrue(e["date_reason"])
        self.assertIn("時：九年（延熹9年と読む・文脈。西暦166年）", self.run_cli("evidence", "hg-e35"))
        # 年号の無い書き方には、西暦を付けない
        self.assertIsNone(self.con.execute("SELECT era_id FROM events WHERE id = 'hg-e05'").fetchone()[0])
        # 年代の合わない「初平中」は、引き当てないと決めて理由を残す
        e = self.con.execute("SELECT * FROM events WHERE id = 'fx-e10'").fetchone()
        self.assertIsNone(e["era_id"])
        self.assertTrue(e["date_reason"])

    def test_year_outside_era_is_rejected(self):
        records = {"review": "AI入力", "events": [{"id": "hg-e32", "date_original": "延熹二十年"}]}
        with self.assertRaises(db.DataError):
            db.load_dates(self.con, records)
        self.con.rollback()

    def test_fa_zhen_declines_every_call(self):
        # 法眞は、誘い・辟・挙・徴のどれにも就いていない。任命の記録は無い。
        kinds = [r["kind"] for r in self.con.execute("SELECT kind FROM events WHERE person_id = 'fa-zhen'")]
        self.assertNotIn("任命", kinds)
        self.assertEqual(kinds.count("辞退"), 3)
        self.assertEqual(cli.outcome(self.con, "fz-e08"), "辞退")
        # 胡廣伝と法眞伝は、同じ人物の番号でつながる
        self.assertIn("hg-e05", self.run_cli("timeline", "法眞", "--brief"))

    def test_annals_mention_hu_guang(self):
        rows = self.con.execute(
            "SELECT p.juan FROM identifications i JOIN mentions m ON m.id = i.mention_id "
            "JOIN passages p ON p.id = m.passage_id WHERE i.person_id = 'hu-guang' AND p.biography IS NULL").fetchall()
        self.assertEqual(sorted({r["juan"] for r in rows}), ["6", "7", "8"])

    def test_headings_without_zhuan_are_biographies(self):
        # 見出しに「傳」の付かない伝（第五倫、曹世叔妻）も、伝として引ける。紀の題は伝にしない。
        self.assertEqual(self.volumes["71"].heading_at(10), "第五倫（曾孫種）")
        self.assertEqual(self.volumes["114"].heading_at(1000), "曹世叔妻")
        self.assertIsNone(self.volumes["1上"].heading_at(10))
        self.assertEqual(self.volumes["46"].heading_at(10), "鄧禹傳（子訓孫隲）")

    def test_li_ying_was_summoned_by_hu_guang(self):
        # 李膺伝の「為司徒胡廣所辟」が、胡廣の側からも引ける。
        out = self.run_cli("timeline", "胡廣", "--brief")
        self.assertIn("李膺の辟召", out.split("## ほかの人の記録での登場")[1])
        self.assertEqual(cli.outcome(self.con, "ly-e05"), "就任")

    def test_date_with_month_and_variant_era_name(self):
        e = self.con.execute("SELECT era_year FROM events WHERE id = 'dy-e12'").fetchone()
        self.assertEqual(e["era_year"], 1)  # 「建武元年正月」
        names = db.era_names(self.con)
        self.assertEqual(names["永夀"], names["永壽"])
        # 王莽・更始の年号は一覧に無いので、引き当てない
        self.assertIsNone(self.con.execute("SELECT era_id FROM events WHERE id = 'gw-e06'").fetchone()[0])

    def test_event_kinds_are_registered(self):
        groups = {r["grp"] for r in self.con.execute("SELECT grp FROM event_kinds")}
        self.assertIn("登用の入口", groups)
        self.assertEqual(self.con.execute(
            "SELECT COUNT(*) FROM events WHERE kind NOT IN (SELECT kind FROM event_kinds)").fetchone()[0], 0)
        out = self.run_cli("kinds")
        self.assertIn("## 応じ方", out)
        self.assertIn("lh-e03", self.run_cli("kinds", "謝絶"))
        # 一覧に無い種類は止める
        self.con.execute("UPDATE events SET kind = '無い種類' WHERE id = 'hg-e01'")
        with self.assertRaises(db.DataError):
            db.check_kinds(self.con)
        self.con.rollback()

    def test_check_lists_pages(self):
        out = self.run_cli("check", "曹騰", "--done")
        self.assertIn("[x] ct-p07", out)
        self.assertNotIn("ct-a01", out)  # 孫程伝の引用は、まだ見比べていない
        self.assertIn("[ ] ct-a01", self.run_cli("check", "曹騰"))
        self.assertRegex(self.run_cli("check", "108"), r"未照合 \d+ 件")

    def test_edicts_are_in_year_order(self):
        out = self.run_cli("edicts")
        years = [int(m) for m in __import__("re").findall(r"^西暦(\d+)年", out, flags=8)]
        n = self.con.execute("SELECT COUNT(*) FROM events WHERE kind = '制度' "
                             "OR (kind = '詔命' AND category IS NOT NULL)").fetchone()[0]
        self.assertEqual(len(years) + out.count("\n年不明 "), n)  # 年の読めないものは末に並ぶ
        self.assertEqual(years, sorted(years))
        # 順帝の陽嘉元年の、孝廉の年齢の限りは西暦132年
        self.assertRegex(out, r"西暦132年 陽嘉元年 辛夘 順帝 制度（孝廉） ed-e\d+")
        # 科目で絞れる。根拠は --full で出す
        only = self.run_cli("edicts", "孝廉", "--full")
        self.assertIn("緣邊郡口十萬以上歲舉孝廉一人", only)
        self.assertNotIn("鴻都門", only)

    def test_duplicate_ids_are_rejected(self):
        files = [{"passages": [{"id": "x-p1"}]}, {"passages": [{"id": "x-p1"}]}]
        with self.assertRaises(db.DataError):
            db.check_unique_ids(files)
        db.check_unique_ids([{"passages": [{"id": "x-p1"}], "events": [{"id": "x-p1"}]}])  # 種類が違えば別

    def test_rules_outside_annals_and_zuo_xiong(self):
        # 内郡の孝廉の人口比は丁鴻伝、茂才の決まりは百官志の注
        out = self.run_cli("edicts", "--full")
        self.assertIn("自今郡國率二十萬口嵗舉孝廉一人", out)
        self.assertRegex(out, r"西暦36年 建武12年 建武十二年八月乙未 光武帝 制度（茂才） ex-e02")
        self.assertIn("［注・漢官目錄］", out)
        # 左雄伝の陽嘉二年の記事に、胡廣（免）と李膺（郎中）が出る
        roles = {r["person_id"]: r["role"] for r in self.con.execute(
            "SELECT person_id, role FROM event_participants WHERE event_id = 'zx-e10' AND person_id IS NOT NULL")}
        self.assertEqual(roles["hu-guang"], "免じられた者")
        self.assertEqual(roles["li-ying"], "郎中に拝された者")
        # 李膺の孝廉は、原文に年が無く、左雄伝から陽嘉二年と読む
        e = self.con.execute("SELECT date_original, era_year, date_certainty FROM events WHERE id = 'ly-e05'").fetchone()
        self.assertEqual(tuple(e), ("初", 2, "文脈"))

    def test_edicts_for_person(self):
        out = self.run_cli("edicts", "--for", "李膺")
        self.assertIn("ly-e05 西暦133年", out)
        self.assertIn("決まり：西暦132年", out)
        self.assertIn("zx-e09", out)
        self.assertIn("年が読めず、当てられないもの：ly-e06", out)

    def test_patrons_lists_from_the_recommending_side(self):
        out = self.run_cli("patrons", "胡廣")
        self.assertIn("辟した → 李膺", out)
        self.assertIn("挙げた → 李咸", out)
        self.assertNotIn("## 李固", out)
        # 挙げた側は、関わった者の人物で引く（出来事の本人と取り違えない）
        whole = self.run_cli("patrons", "--brief")
        self.assertRegex(whole, r"## 魏文帝 1 件\n  徴した → 楊彪")
        n = int(__import__("re").search(r"(\d+) 者、(\d+) 件", whole).group(2))
        self.assertEqual(n, whole.count(" → "))

    def test_eunuchs_and_recluse(self):
        # 蔡倫は、清河孝王慶傳に取り調べの役で出る
        m = self.con.execute("SELECT p.juan, p.biography FROM mentions m JOIN passages p ON p.id = m.passage_id "
                             "JOIN identifications i ON i.mention_id = m.id "
                             "WHERE i.person_id = 'cai-lun' AND p.juan = '85'").fetchone()
        self.assertEqual(m["biography"], "清河孝王慶傳")
        e = self.con.execute("SELECT era_year, date_certainty FROM events WHERE id = 'cl-e14'").fetchone()
        self.assertEqual((e["era_year"], e["date_certainty"]), (7, "文脈"))
        # 曹騰は推薦する側。良賀は薦めなかった
        self.assertEqual(self.con.execute("SELECT kind FROM events WHERE id = 'ct-e12'").fetchone()[0], "人物の推薦")
        self.assertEqual(self.con.execute("SELECT category FROM events WHERE id = 'lh-e03'").fetchone()[0], "武猛")
        # 嚴光は、任命を受けなかった
        self.assertEqual(self.con.execute(
            "SELECT e.kind FROM event_links l JOIN events e ON e.id = l.from_event "
            "WHERE l.to_event = 'yg-e16' AND l.kind = '応答'").fetchone()[0], "辞退")
        out = self.run_cli("stats", "孝廉")
        self.assertIn("鄭衆", out.split("## 対象外")[1].split("## 除外")[0])

    def test_yimin_liezhuan(self):
        # 戴良は孝廉に挙げられて就かなかった
        self.assertEqual(cli.outcome(self.con, "dl-e09"), "辞退")
        self.assertEqual(cli.outcome(self.con, "gf-e07"), "辞退")
        # 分母の偏りが見えるよう、逸民を分けて出す。名の無い老人は対象外
        out = self.run_cli("stats", "孝廉")
        self.assertIn("うち逸民列傳：1 人 / 14 人（戴良）", out)
        self.assertIn("漢隂老父", out.split("## 対象外")[1].split("## 除外")[0])
        n = {g: c for g, c in self.con.execute(
            "SELECT grp, COUNT(*) FROM surveys WHERE topic = '孝廉' AND status != '該当なし' GROUP BY grp")}
        self.assertRegex(out, r"うちそのほか：\d+ 人 / %d 人" % n[None])
        # 同姓同名：李爕をかくまった王成と、周黨と並ぶ山陽の王成は別の人
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM persons WHERE name = '王成'").fetchone()[0], 2)

    def test_chen_fan(self):
        self.assertEqual(cli.outcome(self.con, "cf-e03"), "就任")
        self.assertEqual(cli.outcome(self.con, "cf-e10"), "辞退")
        # 桓帝の后の竇太后と、章帝の后の竇太后は別の人
        who = {r[0] for r in self.con.execute(
            "SELECT person_id FROM event_participants WHERE event_id IN ('cf-e44', 'cf-e46')")}
        self.assertEqual(who, {"dou-miao"})
        # 趙宣と戴良のメモは、どちらの人物からも引ける
        self.assertIn("cf-q04", self.run_cli("notes", "戴良", "--brief"))

    def test_he_yong_he_jin_wang_yun(self):
        self.assertEqual(cli.outcome(self.con, "wy-e10"), "就任")
        # 陳蕃が弁護した太守と、王允が仕えた太守は同じ人
        who = self.con.execute("SELECT person_id FROM event_participants WHERE event_id IN ('cf-e40', 'wy-e05') "
                               "AND name = '劉瓆'").fetchall()
        self.assertEqual([r[0] for r in who], ["liu-zhi-tw"] * 2)
        # 何顒は、挙げる側ではなく評する側に出る
        self.assertIn("荀彧", self.run_cli("timeline", "何顒", "--brief"))

    def test_dong_zhuo(self):
        # 少府の徴には就かず、幷州牧の任命は辞退と数えない
        self.assertEqual(cli.outcome(self.con, "dgz-e20"), "辞退")
        self.assertNotEqual(cli.outcome(self.con, "dgz-e22"), "辞退")
        # 董卓は、用いた側として出る
        out = self.run_cli("patrons", "董卓", "--brief")
        for name in ("荀爽", "韓馥", "劉岱", "何顒"):
            self.assertIn(name, out)
        # 同姓同名：司空の張濟と、董卓の部曲の張濟は別の人
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM persons WHERE name = '張濟'").fetchone()[0], 2)
        # 伍瓊と伍孚は、決めずに別の人のまま置く
        self.assertIn("dgz-q01", self.run_cli("notes", "伍孚", "--brief"))

    def test_lv_bu(self):
        # 底本は「吕布」と「呂布」の両方で書く。どちらでも同じ人が引ける
        self.assertEqual(self.run_cli("timeline", "呂布", "--brief"), self.run_cli("timeline", "吕布", "--brief"))
        # 楊震の子の楊奉と、李傕の将だった楊奉は別の人
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM persons WHERE name = '楊奉'").fetchone()[0], 2)
        self.assertEqual(self.con.execute("SELECT status FROM notes WHERE id = 'dgz-q06'").fetchone()[0], "済み")

    def test_sanguozhi_biographies(self):
        """三國志の巻は伝ごとの見出しが無いので、sections.json の区切りで伝を決める。"""
        v = self.volumes["魏6"]
        self.assertEqual(v.heading_at(0), "董卓傳")
        self.assertEqual(v.heading_at(v.text.index("紹有姿貌威容")), "袁紹傳")
        self.assertEqual(v.heading_at(v.text.index("評曰董卓狼戾")), "評")
        with self.assertRaises(db.DataError):
            db.set_sections(self.volumes["魏7"], "魏7", [{"title": "無い伝", "start": "本文に無い書き出し"}])
        # 注は、引く書の名を持つ。裴松之自身の言葉には、書の名が無い
        work = lambda q: self.con.execute("SELECT cited_work FROM passages WHERE juan = '魏10' AND quote LIKE ?", (q,)).fetchone()[0]
        self.assertEqual(work("太祖饋彧食%"), "魏氏春秋")
        self.assertIsNone(work("凡諸云云%"))
        # 没年の根拠は後漢書を先にする。後漢書で年の分からない荀彧は、三國志から分かる
        spans = {p["id"]: p["span"] for p in export.build(self.path)["persons"]}
        self.assertEqual(spans["lv-bu"]["death"]["event"], "lvb-e33")
        self.assertEqual(spans["xun-yu"]["death"], {"year": 212, "event": "xyu-e17"})
        # 二つの書が書いた同じ就任は、官の一覧で一行にする
        out = self.run_cli("offices", "相國")
        self.assertIn("三國志も書く：sdz-e29", out)
        self.assertEqual(out.count("董卓："), 1)

    def test_liu_bei_and_sun_quan(self):
        # 孫權の孝廉と茂才は、どちらも奉義校尉につながる。劉備には孝廉の記事が無い
        self.assertEqual(cli.outcome(self.con, "sqn-e04"), "就任")
        status = lambda p: self.con.execute(
            "SELECT status FROM surveys WHERE topic = '孝廉' AND person_id = ?", (p,)).fetchone()[0]
        self.assertEqual((status("sun-quan"), status("liu-bei")), ("記載あり", "記載なし"))
        # 範囲は 220 年まで。没年は範囲の外なので付かない
        spans = {p["id"]: p["span"] for p in export.build(self.path)["persons"]}
        for p in ("liu-bei", "sun-quan"):
            self.assertEqual((spans[p]["last"], spans[p]["death"]), (220, None))
        # 赤壁を、魏・蜀・呉と後漢書で並べる
        out = self.run_cli("compare", "孫權")
        for i in ("sbe-e48", "wdj-e41", "xdi-e35"):
            self.assertIn(i, out)

    def test_red_cliffs_people(self):
        # 五人の伝：没年は範囲の中の四人だけに付く。諸葛亮は 220 年のあとも生きている
        spans = {p["id"]: p["span"] for p in export.build(self.path)["persons"]}
        death = lambda p: (spans[p]["death"] or {}).get("year")
        self.assertEqual([death(p) for p in ("sun-ce", "zhou-yu", "lu-su", "guan-yu", "zhuge-kongming")],
                         [200, 210, 217, 219, None])
        # 孫權を茂才に挙げた嚴象は、孫策傳の本文から分かる
        r = self.con.execute("SELECT to_event FROM event_links WHERE from_event = 'sce-e20' AND kind = '同事'").fetchall()
        self.assertEqual([x[0] for x in r], ["sqn-e05"])
        # 周瑜は、三國志の伝と後漢書の本紀の両方で赤壁に出る
        self.assertIn("xdi-e35", self.run_cli("compare", "周瑜"))
        # 楊奉を斬ったのは二つの書とも劉備。韓暹は、後漢書では別の人に殺される
        killer = lambda e: {x[0] for x in self.con.execute(
            "SELECT name FROM event_participants WHERE event_id = ? AND role = '殺した者'", (e,))}
        self.assertEqual((killer("dgz-e81"), killer("dgz-e82")), ({"劉備"}, {"張宣"}))

    def test_an_shun_period(self):
        # 100〜150 年ごろ：孝廉に挙げられて就かなかった二人と、行き先の書かれない一人
        self.assertEqual(cli.outcome(self.con, "zgn-e02"), "辞退")
        self.assertEqual(cli.outcome(self.con, "zju-e18"), "辞退")
        self.assertEqual(cli.outcome(self.con, "dqi-e02"), "不明")
        # 三人の太后は、孝廉の分母に入れない
        n = self.con.execute("SELECT COUNT(*) FROM surveys WHERE status = '該当なし' AND person_id IN "
                             "('deng-taihou', 'yan-taihou', 'liang-taihou')").fetchone()[0]
        self.assertEqual(n, 3)
        # 周舉伝の「延熹四年」は原文のまま残し、読みだけを延光にする
        row = self.con.execute("SELECT date_original FROM events WHERE id = 'zju-e02'").fetchone()
        self.assertEqual(row[0], "延熹四年")
        self.assertIn("西暦125年", self.run_cli("evidence", "zju-e02"))

    def test_road_to_three_kingdoms(self):
        # 孝廉に挙げられて、就いた人・就かなかった人
        self.assertEqual(cli.outcome(self.con, "lto-e05"), "就任")
        self.assertEqual(cli.outcome(self.con, "zhe-e03"), "辞退")
        # 鄧騭の召しを断ってから応じた馬融は、辞退として数える
        self.assertEqual(cli.outcome(self.con, "mrg-e04"), "辞退")
        # 同じ場面が、二つの伝から引ける：梁冀の座の馬融と吳祐、徴された陳寔を推した鍾皓
        who = {r[0] for r in self.con.execute("SELECT person_id FROM event_participants WHERE event_id = 'wyo-e12'")}
        self.assertLessEqual({"liang-ji", "li-gu", "ma-rong"}, who)
        self.assertIn("鍾皓", self.run_cli("timeline", "陳寔", "--brief"))
        # 女性と、宦者から出た人は、孝廉の分母に入れない
        n = self.con.execute("SELECT COUNT(*) FROM surveys WHERE status = '該当なし' AND person_id IN "
                             "('deng-huanghou-huan', 'huangfu-gui-qi', 'luan-ba')").fetchone()[0]
        self.assertEqual(n, 3)

    def test_warlords_scholars_and_women(self):
        q = lambda sql, *a: [r[0] for r in self.con.execute(sql, a)]
        # 孝廉を受けて就かなかった人は、就任に数えない
        for person in ("zheng-tai", "fu-rong", "hua-tuo", "wang-lie"):
            self.assertIn("辞退", q("SELECT kind FROM events WHERE person_id = ?", person), person)
        # 皇后と列女は対象外。孝廉の記事の無い人とは分ける
        for person in ("dou-miao", "he-taihou", "fu-shou", "xun-cai", "cai-yan"):
            self.assertEqual(q("SELECT status FROM surveys WHERE person_id = ?", person), ["該当なし"], person)
        # 蔡邕伝の「楊球」と本伝の「陽球」は同じ人物
        self.assertEqual(q("SELECT id FROM persons WHERE name IN ('陽球', '楊球')"), ["yang-qiu"])

    def test_empresses_officials_and_plain_people(self):
        q = lambda sql, *a: [r[0] for r in self.con.execute(sql, a)]
        # 名の同じ別人を分ける
        for name, ids in (("王渙", {"wang-huan", "wang-huan-kc"}), ("陳重", {"chen-zhong-jg"})):
            self.assertEqual({i for i, n in self.con.execute("SELECT id, name FROM persons") if n.startswith(name)}, ids)
        # 寒朗は二度挙げられた。回数を一度にまとめない
        self.assertEqual(len(q("SELECT id FROM events WHERE person_id = 'han-lang' AND kind = '推薦' AND category = '孝廉'")), 2)
        # 孝廉に挙げられて就かなかった人
        for person in ("zhou-xie-yz", "xiang-xu", "liu-yi"):
            self.assertIn("辞退", q("SELECT kind FROM events WHERE person_id = ?", person), person)
        # 皇后と列女と宦者の養子は対象外
        for person in ("yin-lihua", "ma-huanghou", "cao-e", "ma-lun", "wang-ji"):
            self.assertEqual(q("SELECT status FROM surveys WHERE person_id = ?", person), ["該当なし"], person)

    def test_path_links_go_forward(self):
        """「経路」は前の出来事から後の出来事へ張る。逆だと、推薦から就任をたどれない。"""
        back = []
        for path in sorted(db.DATA_DIR.glob("*.json")):
            data = json.loads(path.read_text(encoding="utf-8"))
            events = data.get("events", []) if isinstance(data, dict) else []
            order = {e["id"]: i for i, e in enumerate(events)}
            back += [e["id"] for e in events for l in e.get("links", [])
                     if l["kind"] == "経路" and order.get(l["to"], len(events)) < order[e["id"]]]
        self.assertEqual(back, [])

    def test_reading_refs(self):
        """読み物が引く番号は、すべて記録にある。"""
        import re
        from pathlib import Path
        text = (Path(__file__).resolve().parent.parent / "Docs" / "road-to-sanguo.md").read_text(encoding="utf-8")
        refs = set(re.findall(r"`([a-z]+-[eq]\d+)`", text))
        have = {r[0] for r in self.con.execute("SELECT id FROM events UNION SELECT id FROM notes")}
        self.assertTrue(refs)
        self.assertEqual(refs - have, set())

    def test_no_missing_recommendation(self):
        """記載ありとした人には、推薦の記録がある。"""
        self.assertIn("欠損（記載ありとしたのに推薦の記録が無い）：0 人", self.run_cli("stats", "孝廉"))

    def test_note_at_end_of_biography_belongs_to_it(self):
        # 伝の末の字に付く注は、次の伝の見出しの位置と重なるが、前の伝のもの
        p = {"id": "x", "layer": "注", "quote": "君公明易為郎"}
        self.assertTrue(db.locate(self.volumes["113"], dict(p, biography="逢萌傳")))
        with self.assertRaises(db.DataError):
            db.locate(self.volumes["113"], dict(p, biography="周黨傳"))

    def test_timeline_shows_evidence(self):
        out = self.run_cli("timeline", "胡広")
        self.assertIn("「廣少孤貧親執家苦」", out)
        self.assertIn("葉204b", out)
        out = self.run_cli("timeline", "李固")
        self.assertIn("「司𨽻益州並命郡舉孝廉辟司空掾皆不就」", out)


    def test_ties_are_classified(self):
        for source, sql in (("役割", "SELECT role FROM event_participants"), ("続柄", "SELECT kind FROM relations")):
            self.assertEqual(self.con.execute(
                "SELECT COUNT(*) FROM tie_kinds WHERE source = ? AND name NOT IN (%s)" % sql, (source,)).fetchone()[0], 0)
        self.assertTrue(all(t["group"] for t in export.build(self.path)["ties"]))

    def test_unclassified_role_stops(self):
        self.con.execute("DELETE FROM tie_kinds WHERE name = '推薦者'")
        try:
            with self.assertRaisesRegex(db.DataError, "推薦者"):
                db.check_ties(self.con)
        finally:
            self.con.rollback()

    # ---- 本貫 ----

    def origin(self, person):
        row = self.con.execute(
            "SELECT o.*, p.province, p.commandery, p.county, g.quote FROM origins o JOIN places p ON p.id = o.place_id "
            "JOIN passages g ON g.id = o.passage_id WHERE o.person_id = ?", (person,)).fetchone()
        via = [r["via_person_id"] for r in self.con.execute(
            "SELECT via_person_id FROM origin_via WHERE person_id = ? ORDER BY seq", (person,))]
        return row, via

    def reject_origin(self, message, **change):
        base = {"person": "li-ying", "place": "yingchuan-xiangcheng", "passage": "ly-p01"}
        with self.assertRaisesRegex(db.DataError, message):
            db.load_origins(self.con, {"review": "AI入力", "origins": [dict(base, **change)]})
        self.con.rollback()

    def test_origins(self):
        row, via = self.origin("yang-biao")
        self.assertEqual((row["commandery"], row["county"]), ("𢎞農", "華隂"))
        self.assertEqual(via, ["yang-ci", "yang-bing", "yang-zhen"])
        row, via = self.origin("dong-zhuo")  # 生まれたと伝えられる潁川ではない
        self.assertEqual((row["commandery"], row["county"], via), ("隴西", "臨洮", []))
        self.assertEqual(self.origin("cao-jie")[0]["county"], "新野")
        self.assertEqual(self.origin("zuo-xiong")[0]["commandery"], "南郡")  # 底本の字のまま
        self.assertIsNone(self.origin("huangfu-gui-qi")[0])  # 夫の本貫を入れない
        row, via = self.origin("liu-cang")  # 諸王は、本紀の光武帝までたどる
        self.assertEqual((row["commandery"], row["county"], via), ("南陽", "蔡陽", ["guangwu-di"]))

    def test_origin_without_county_stays_without_county(self):
        for person in ("zhang-rang", "cai-lun", "chen-gui", "ban-zhao"):
            row, _ = self.origin(person)
            self.assertEqual(row["county"], "", person)
            place = self.con.execute("SELECT * FROM places WHERE id = ?", (row["place_id"],)).fetchone()
            self.assertEqual(place["precision"], "郡のどこか")

    def test_every_place_is_used_and_gaps_are_separate(self):
        self.assertEqual([r["id"] for r in self.con.execute(
            "SELECT id FROM places WHERE id NOT IN (SELECT place_id FROM origins)")], [])
        both = self.con.execute("SELECT person_id FROM origin_gaps WHERE person_id IN (SELECT person_id FROM origins)")
        self.assertEqual(both.fetchall(), [])

    def test_origin_pointing_to_missing_record_is_rejected(self):
        self.reject_origin("人物が無い", person="nobody")
        self.reject_origin("場所が無い", place="nowhere")
        self.reject_origin("引用が無い", passage="nothing")

    def test_origin_place_must_be_in_quote(self):
        self.reject_origin("引用 ly-p01 に", place="longxi-lintao")
        self.reject_origin("引用 ly-p01 に", place="longxi-lintao", variant=True)  # わけを書かなければ通さない
        self.reject_origin("variant が付いている", variant=True, note="字体の違い")

    def test_origin_via_must_end_at_biography_of_ancestor(self):
        base = {"person": "yang-biao", "place": "hongnong-huayin", "passage": "yz-p01"}
        self.reject_origin("伝のものでない", via=["yang-ci"], via_evidence=["yc-p36"], **base)
        self.reject_origin("数が合わない", via=["yang-zhen"], **base)

    def test_two_origins_for_one_person_are_rejected(self):
        with self.assertRaisesRegex(db.DataError, "二つ以上"):
            db.check_unique_origins([{"origins": [{"person": "cao-jie"}]}, {"origins": [{"person": "cao-jie"}]}])

    def test_viewer_data_points_to_existing_records(self):
        data = export.build(self.path)
        persons = {p["id"] for p in data["persons"]}
        events = {e["id"] for e in data["events"]}
        for t in data["ties"]:
            self.assertTrue({t["a"], t["b"]} <= persons)
            self.assertTrue(t["event"] in events if t["event"] else t["evidence"])
        for e in data["events"]:
            self.assertTrue(e["evidence"] and all(p in data["passages"] for p in e["evidence"]))

    def test_viewer_origins(self):
        data = export.build(self.path)
        persons, places = {p["id"]: p for p in data["persons"]}, {p["id"]: p for p in data["places"]}
        for o in data["origins"]:
            self.assertTrue({o["person"], *(v["person"] for v in o["via"])} <= set(persons), o)
            self.assertTrue({o["passage"], *(v["evidence"] for v in o["via"])} <= set(data["passages"]), o)
            self.assertIn(o["place"], places)
        by = {o["person"]: o for o in data["origins"]}
        self.assertEqual([v["person"] for v in by["yang-biao"]["via"]], ["yang-ci", "yang-bing", "yang-zhen"])
        for person in ("zhang-rang", "cai-lun"):  # 県が無いのに、県があるように見せない
            self.assertIsNone(places[by[person]["place"]]["county"])
        # 地図に置いた人と置けない人は重ならない
        gaps = set(data["originGaps"])
        self.assertFalse(gaps & set(by))
        self.assertTrue(gaps <= set(persons))

    def test_spans_do_not_go_past_death(self):
        spans = {p["id"]: p["span"] for p in export.build(self.path)["persons"]}
        # 陳蕃は 168 年に死ぬ。189 年に名誉を戻された記録で、範囲を延ばさない
        self.assertEqual((spans["chen-fan"]["last"], spans["chen-fan"]["death"]["year"]), (168, 168))
        self.assertEqual(spans["dong-zhuo"]["death"], {"year": 192, "event": "dgz-e64"})
        # 王允が董卓を誅した記事を、王允の死と取り違えない
        self.assertEqual(spans["wang-yun"]["death"]["event"], "wy-e30")
        for span in spans.values():
            if span and span["death"]:
                self.assertEqual(span["last"], span["death"]["year"])

    def test_peoples_are_not_persons(self):
        # 国・部族は伝の主だが、人ではない。孝廉の調べ・本貫・肖像・死の記事を付けない
        ids = {r["id"] for r in self.con.execute("SELECT id FROM persons WHERE sort = '国・部族'")}
        self.assertIn("xiongnu", ids)
        for table in ("surveys", "origins", "origin_gaps"):
            used = {r[0] for r in self.con.execute("SELECT person_id FROM %s" % table)}
            self.assertEqual(used & ids, set(), table)
        self.assertEqual(ids & {p["person"] for p in export.build(self.path)["portraits"]}, set())
        for pid in ids:
            kinds = {r[0] for r in self.con.execute("SELECT kind FROM events WHERE person_id = ?", (pid,))}
            self.assertTrue(kinds, pid)  # 名だけの国を置かない
            self.assertNotIn("死", kinds, pid)
        # 伝の人として立てた四夷の人は、人物の側に入る
        self.assertEqual({r["sort"] for r in self.con.execute(
            "SELECT sort FROM persons WHERE id IN ('beimihu', 'tanshihuai', 'wang-zhaojun')")}, {"人物"})

    def test_portraits(self):
        data = export.build(self.path)
        self.assertIn("yang-biao", {p["person"] for p in data["portraits"]})
        out = Path(self.tmp.name) / "site-portraits"
        export.write_site(self.path, out)
        written = {str(f.relative_to(out)) for f in (out / "portraits").rglob("*") if f.is_file()}
        self.assertEqual(written, {p[k] for p in data["portraits"] for k in ("src", "face")})  # 元の画像は出さない
        # 絵は史料ではない。指す先の無いもの、作り方の書かれていないものは止める
        base = Path(self.tmp.name) / "portraits"
        base.mkdir()
        for name in ("a.jpg", "a-face.jpg", "c.jpg"):  # c には顔の絵が無い
            (base / name).write_bytes(b"x")
        good = {"person": "p", "file": "a.jpg", "style": "水墨", "made_with": "x", "basis": "x", "imagined": "x"}
        for change, ok in (({}, True), ({"person": "q"}, False), ({"file": "b.jpg"}, False), ({"file": "c.jpg"}, False), ({"file": "../a.jpg"}, False),
                           ({"basis": ""}, False), ({"related_events": ["e9"]}, False), ({"prompt": "無い"}, False)):
            (base / "index.json").write_text(json.dumps({"prompts": {}, "portraits": [dict(good, **change)]}), encoding="utf-8")
            if ok:
                self.assertEqual(len(export.load_portraits({"p"}, {"e1"}, base)), 1)
            else:
                with self.assertRaises(db.DataError):
                    export.load_portraits({"p"}, {"e1"}, base)

    def test_export_writes_site(self):
        out = Path(self.tmp.name) / "site"
        export.write_site(self.path, out)
        export.write_site(self.path, out)  # 二度目は置き換える
        self.assertTrue((out / "index.html").exists())
        self.assertTrue(json.loads((out / "geo" / "base.json").read_text(encoding="utf-8"))["source"])  # 地図の下絵も入る
        self.assertEqual(len(json.loads((out / "data.json").read_text(encoding="utf-8"))["events"]),
                         self.con.execute("SELECT COUNT(*) FROM events").fetchone()[0])
        other = Path(self.tmp.name) / "other"
        other.mkdir()
        (other / "x").write_text("x")
        with self.assertRaises(db.DataError):  # 書き出し先でない場所は消さない
            export.write_site(self.path, other)
        self.assertTrue((other / "x").exists())

    def test_pages(self):
        """公開する一式。トップページのリンクの先が、みな揃っているか。"""
        out = Path(self.tmp.name) / "pages"
        site.write_pages(self.path, out)
        site.write_pages(self.path, out)  # 二度目は置き換える
        top = (out / "index.html").read_text(encoding="utf-8")
        links = [x for x in re.findall(r'href="([^"]+)"', top) if not x.startswith("http")]
        self.assertIn("viewer/", links)
        for x in links:
            self.assertTrue((out / x / "index.html" if x.endswith("/") else out / x).is_file(), x)
        other = Path(self.tmp.name) / "pages-other"
        other.mkdir()
        (other / "x").write_text("x")
        with self.assertRaises(db.DataError):  # 組み立て先でない場所は消さない
            site.write_pages(self.path, other)
        self.assertTrue((other / "x").exists())


if __name__ == "__main__":
    unittest.main()

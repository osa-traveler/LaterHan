"""第一段階の完了条件を確かめる。

  python3 -m unittest discover -s tests -t .

底本の文字列は sources/ のものを使う。試験のために史実でない記録を data/ に混ぜない。
"""

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from laterhan import cli, db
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
                  "relation_evidence", "surveys"]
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

    def test_li_gu_decline_is_not_counted_as_appointment(self):
        self.assertEqual(cli.outcome(self.con, "lg-e05"), "辞退")
        self.assertEqual(cli.outcome(self.con, "hg-e06"), "就任")
        row = self.con.execute("SELECT count_status FROM events WHERE id = 'lg-e05'").fetchone()
        self.assertEqual(row["count_status"], "件数不定")

    def test_stats_separates_people_and_records(self):
        out = self.run_cli("stats", "孝廉")
        self.assertIn("推薦を受けた人：2 人 / 分母 2 人", out)
        self.assertIn("推薦の記録：2 件（うち回数を決められない記録 1 件", out)
        self.assertIn("この推薦から就任：1 人（胡廣）", out)
        self.assertIn("この推薦から辞退：1 人（李固）", out)
        self.assertIn("除外：14 人（理由：未調査", out)
        # 注（謝承書）の「五察孝廉」は数に入れず、別に挙げる。
        self.assertIn("lg-e08", out.split("注が引く別の伝え")[-1])

    def test_timeline_shows_evidence(self):
        out = self.run_cli("timeline", "胡広")
        self.assertIn("「廣少孤貧親執家苦」", out)
        self.assertIn("葉204b", out)
        out = self.run_cli("timeline", "李固")
        self.assertIn("「司𨽻益州並命郡舉孝廉辟司空掾皆不就」", out)


if __name__ == "__main__":
    unittest.main()

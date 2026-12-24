"""肖像を登録する道具の試験。絵は描かない（Codex を呼ばない）。"""

import contextlib
import importlib.util
import io
import json
import re
import shutil
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("portrait_tool", ROOT / "tools" / "portrait.py")
tool = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tool)

RECORD = {"basis": "記録", "imagined": "顔立ち", "related_events": ["e1"], "face": [0.44, 0.32, 0.34]}


class PortraitToolTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        (self.base / "originals" / "drafts").mkdir(parents=True)
        (self.base / "index.json").write_text('{"prompts": {}, "portraits": []}', encoding="utf-8")
        for n, sample in ((1, "hu-guang"), (2, "dong-zhuo")):
            shutil.copyfile(ROOT / "portraits" / sample / "ink.jpg", self.draft(n))
            self.draft(n).with_suffix(".txt").write_text("指示 %d\n" % n, encoding="utf-8")

    def draft(self, n):
        return self.base / "originals" / "drafts" / ("p-%d.png" % n)

    def add(self, n, replace=False, **change):
        record = self.base / "record.json"
        record.write_text(json.dumps({**RECORD, **change}), encoding="utf-8")
        with contextlib.redirect_stdout(io.StringIO()):
            tool.add("p", record, n, replace, self.base)
        return tool.index(self.base)

    @unittest.skipUnless(shutil.which("sips"), "sips は macOS だけ")
    def test_add_and_replace(self):
        data = self.add(1)
        entry = data["portraits"][0]
        self.assertEqual((entry["file"], data["prompts"][entry["prompt"]]), ("p/ink.jpg", "指示 1"))
        self.assertLessEqual((self.base / "p" / "ink.jpg").stat().st_size, tool.LIMIT)
        face = self.base / "p" / "ink-face.jpg"  # 丸に使う小さな絵も一緒にできる
        first = face.read_bytes()
        self.assertLess(len(first), 40_000)
        with self.assertRaises(SystemExit):  # 黙って差し替えない
            self.add(2)
        data = self.add(2, replace=True)
        self.assertNotEqual(face.read_bytes(), first)  # 差し替えたら、顔の絵も替わる
        self.assertEqual([p["person"] for p in data["portraits"]], ["p"])
        self.assertEqual(list(data["prompts"].values()), ["指示 2"])  # 使わなくなった指示文は残さない
        originals = self.base / "originals"
        self.assertEqual((originals / "p-ink-1.png").read_bytes(), self.draft(1).read_bytes())  # 前の元の画像は残す
        self.assertEqual((originals / "p-ink.png").read_bytes(), self.draft(2).read_bytes())

    def test_refused(self):
        before = (self.base / "index.json").read_text(encoding="utf-8")
        for change in ({"basis": ""}, {"extra": "x"}, {"face": [0.5]}, {"basis": "/Users/someone/x"}, {"imagined": "a@example.com"}):
            with self.subTest(change), self.assertRaises(SystemExit):
                self.add(1, **change)
        with self.assertRaises(SystemExit):
            self.add(3)
        self.assertEqual((self.base / "index.json").read_text(encoding="utf-8"), before)

    def test_words(self):
        for quote in ("卓素充肥脂流於地", "時年已八十而心力克壯", "廣所患風疾", "著布單衣鹿皮冠杖而入"):
            self.assertTrue(tool.LOOKS.search(quote), quote)
        for quote in ("服闋刺史周景辟别駕從事", "宦官由此疾蕃彌甚"):
            self.assertFalse(tool.LOOKS.search(quote), quote)

    def test_clothing_quotes_are_in_the_text(self):
        """スキルの衣冠の決まりに引いた「」が、輿服志下の本文か注にそのままある。"""
        base = ROOT / "sources" / "wikisource-skqs"
        volume = json.loads((base / "manifest.json").read_text(encoding="utf-8"))["volumes"]["40"]
        body, notes = "", ""
        for n in range(volume["first_page"], volume["last_page"] + 1):
            page = (base / "0252" / ("%03d.wikitext" % n)).read_text(encoding="utf-8")
            page = re.sub(r"<noinclude>.*?</noinclude>|<[^>]+>|\s", "", page, flags=re.S)
            page = re.sub(r"\{\{(?:gap|SKchar)[^{}]*\}\}", "", page)
            page = re.sub(r"\{\{(?:DG|small)\|([^{}]*)\}\}", r"\1", page)
            notes += "".join("".join(m) for m in re.findall(r"\{\{DL\|([^|{}]*)\|([^{}]*)\}\}", page))
            body += re.sub(r"\{\{DL\|[^{}]*\}\}", "", page)
        rules = (ROOT / ".claude" / "skills" / "portrait" / "clothing.md").read_text(encoding="utf-8")
        found = 0
        for line in rules.splitlines():
            if not line.startswith("- "):
                continue
            for quote in re.findall(r"「([^」]+)」", line):
                if len(quote) < 5 or quote == "公侯":
                    continue
                found += 1
                self.assertTrue(quote in (notes if "注（" in line else body), quote)
        self.assertGreater(found, 25)


if __name__ == "__main__":
    unittest.main()

"""官名の読み分け。

出来事の office（底本の表記。「潁川太守・共令」のように並べて書いたものもある）を、
一つずつの官に割り、data/offices.json の一覧に引き当てる。office の文字列は変えない。
"""

import re
from typing import List, Optional

SEPARATOR = re.compile("[・、]")
MARK_RE = re.compile(r"^(.*)（(自称|贈)）$")
# 兼ねる・代わりに行う書き方。「行…事」は両側を外す
DUTY_RES = (
    ("行", re.compile(r"^行(.+)事$")),
    ("行", re.compile(r"^行(.+)$")),
    ("守", re.compile(r"^守(.+)$")),
    ("領", re.compile(r"^領(.+)$")),
    ("參", re.compile(r"^參(録尚書事)$")),
    ("給事", re.compile(r"^給事(尚書)$")),
)


class Catalog:
    """官の一覧。一覧に無い官名は読まない（None を返す）。"""

    def __init__(self, records: dict):
        self.chars = str.maketrans(records.get("office_chars", {}))
        self.splits = {self.plain(k): v for k, v in records.get("office_splits", {}).items()}
        self.titles, self.local, self.rows = {}, [], []
        for g in records["office_groups"]:
            for t in g["titles"]:
                self._row(t["title"], g["group"])
                for name in [t["title"]] + t.get("also", []):
                    if self.titles.setdefault(self.plain(name), t["title"]) != t["title"]:
                        raise ValueError("官の一覧に二度出る: %s" % name)
            for t in g.get("local", []):
                self._row(t["title"], g["group"])
                self.local.append((self.plain(t["suffix"]), t["title"]))
        self.local.sort(key=lambda x: -len(x[0]))  # 長い終わり方から当てる（屬國都尉 → 都尉）

    def _row(self, title: str, group: str) -> None:
        old = dict(self.rows).get(title)
        if old and old != group:
            raise ValueError("官が二つの分類に出る: %s" % title)
        if not old:
            self.rows.append((title, group))

    def plain(self, text: str) -> str:
        """字体の違いをならした書き方。引き当てにだけ使う。"""
        return text.translate(self.chars)

    def _one(self, written: str) -> Optional[dict]:
        text, duty = self.plain(written), None
        m = MARK_RE.match(text)
        if m:
            text, duty = m.group(1), m.group(2)
        if text in self.titles:
            return {"title": self.titles[text], "place": None, "duty": duty}
        for name, pattern in DUTY_RES:
            m = pattern.match(text)
            rest = m and self._one(m.group(1))
            if rest:
                return dict(rest, duty=name)
        for suffix, title in self.local:
            if text.endswith(suffix) and len(text) > len(suffix):
                return {"title": title, "place": text[:-len(suffix)], "duty": duty}
        return None

    def read(self, office: str) -> List[dict]:
        """office を、書かれた順の官の並びにする。読めないものは title が None。"""
        out = []
        for part in SEPARATOR.split(office):
            for written in self.splits.get(self.plain(part), [part]):
                out.append(dict(self._one(written) or {"title": None, "place": None, "duty": None}, written=written))
        return out

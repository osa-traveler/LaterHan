"""維基文庫の四庫全書本（Page: 名前空間）のウィキテキストを、本文と注に分ける。

字は一切直さない。取るのは、記号を外して並べ直すことだけ。

- <section begin="葉204a" /> … <section end="葉204a" />  半葉ごとの区切り
- <br>                      版面の行の終わり（文の切れ目ではない）
- {{DL|右|左}}              双行の注。右の行、左の行の順に読む
- {{small|…}}               小字。見出しの中では副題、本文の行の中では注の続き
- {{gap|…}}                 字下げ。行の頭にあれば、その行は題・見出し
- {{SKchar|番号}}           文字コードの無い字。⟦SKchar:番号⟧ と書き換えて残す
                            （ほかの記号の中に入れ子で出るため）。SKchar2 は別の番号の並び
- {{?}}                     起こせなかった字。⟦?⟧ と書き換えて残す
- {{DG|…}}                  本文の行（字間を詰めた行の印）。中身は本文。中に注が入れ子で出る
"""

import re
from dataclasses import dataclass, field
from typing import List, Optional

SECTION_RE = re.compile(
    r'<section begin="?([^"/>]+?)"?\s*/>(.*?)<section end="?[^"/>]+?"?\s*/>', re.S
)
NOINCLUDE_RE = re.compile(r"<noinclude>.*?</noinclude>", re.S)
TOKEN_RE = re.compile(r"\{\{(DL|small|gap|DG)\|([^{}]*)\}\}")
# 入れ子で出るもの：DG の中の注、注の中の字下げ
WRAP_RE = re.compile(r"\{\{DG\|((?:[^{}]|\{\{(?:DL|small)\|[^{}]*\}\})*)\}\}")
GAP_RE = re.compile(r"\{\{gap\|[^{}]*\}\}")
SKCHAR_RE = re.compile(r"\{\{(SKchar2?)\|(\d+)\}\}")
ANY_TEMPLATE_RE = re.compile(r"\{\{([^|{}]+)")
KNOWN_TEMPLATES = {"DL", "small", "gap", "SKchar", "SKchar2", "?", "DG"}


class UnknownMarkup(ValueError):
    """知らない記号があった。黙って捨てずに止める。"""


@dataclass
class Segment:
    kind: str  # "text"（本文）/ "note"（注）/ "heading"（題・見出し）
    leaf: str  # 葉の番号（例：葉204b）
    page: str  # 維基文庫のページ名
    text: str


@dataclass
class Note:
    text: str
    leaf: str  # 注の始まる葉
    page: str
    anchor: int  # 本文の何字目の後ろに付くか


@dataclass
class Heading:
    text: str
    leaf: str
    offset: int  # 本文の何字目から、この見出しの下か


@dataclass
class Volume:
    """1 巻ぶんの本文と注。"""

    source_id: str = ""  # どの底本か（sources/ の下の置き場の名）
    text: str = ""  # 本文だけをつないだもの（注・見出しを除く）
    leaf_starts: List[tuple] = field(default_factory=list)  # (本文の位置, 葉, ページ名)
    notes: List[Note] = field(default_factory=list)
    headings: List[Heading] = field(default_factory=list)

    def leaf_at(self, offset: int) -> tuple:
        """本文の位置から (葉, ページ名) を引く。"""
        found = self.leaf_starts[0][1:]
        for start, leaf, page in self.leaf_starts:
            if start > offset:
                break
            found = (leaf, page)
        return found

    def heading_at(self, offset: int) -> Optional[str]:
        """本文の位置から、その場所の伝の見出しを引く。"""
        found = None
        for h in self.headings:
            if h.offset > offset:
                break
            if is_biography_heading(h.text):
                found = h.text
        return found


FRONT_RE = re.compile(r"^(欽定四庫全書|後漢書[卷巻]|[魏蜀吳]志[卷巻]|.*撰$|.*賢注$|.*裴松之注$|（)|第[一二三四五六七八九十百]+[上下]?$")


def is_biography_heading(text: str) -> bool:
    """伝の見出しか。巻の題・撰者の行・「…列傳第六」「…紀第一上」・巻末の考證の行は除く。

    見出しには「傳」の付かないものもある（「第五倫（曾孫種）」「曹世叔妻」）。
    """
    return not FRONT_RE.search(text.replace("\u3000", ""))


def check_markup(wikitext: str) -> None:
    names = {m.group(1).strip() for m in ANY_TEMPLATE_RE.finditer(wikitext)}
    unknown = names - KNOWN_TEMPLATES
    if unknown:
        raise UnknownMarkup("知らないテンプレート: " + "、".join(sorted(unknown)))


def page_segments(page_title: str, wikitext: str) -> List[Segment]:
    """1 ページのウィキテキストを、葉と行の順に、本文・注・見出しの切れに分ける。"""
    body = NOINCLUDE_RE.sub("", wikitext)
    check_markup(body)
    body = SKCHAR_RE.sub(r"⟦\1:\2⟧", body)
    body = body.replace("{{?}}", "⟦?⟧")
    out: List[Segment] = []
    for leaf, content in SECTION_RE.findall(body):
        for line in content.split("<br>"):
            # 行の途中の改行は、文字起こしで <br> が落ちたところ。底本の字ではないので除く
            line = line.strip().replace("\n", "")
            if not line:
                continue
            if line == "欽定四庫全書" or line.startswith("{{gap|"):
                text, before = line, None
                while text != before:  # 副題の中に字下げが入れ子で出る
                    before, text = text, TOKEN_RE.sub(_heading_token, text)
                out.append(Segment("heading", leaf, page_title, text.strip()))
                continue
            line = WRAP_RE.sub(r"\1", GAP_RE.sub("", line))
            pos = 0
            for m in TOKEN_RE.finditer(line):
                if m.start() > pos:
                    out.append(Segment("text", leaf, page_title, line[pos : m.start()]))
                name, arg = m.group(1), m.group(2)
                if name == "DL":
                    out.append(Segment("note", leaf, page_title, arg.replace("|", "")))
                elif name == "small":
                    out.append(Segment("note", leaf, page_title, arg))
                elif name == "DG":
                    out.append(Segment("text", leaf, page_title, arg))
                pos = m.end()
            if pos < len(line):
                out.append(Segment("text", leaf, page_title, line[pos:]))
    return out


def _heading_token(m: "re.Match") -> str:
    name, arg = m.group(1), m.group(2)
    if name == "gap":
        return ""
    if name == "small":
        return "（" + arg + "）"
    if name == "DL":  # 題の行に付いた双行の注。題の中に括弧で残す
        return "（" + arg.replace("|", "") + "）"
    return arg


def build_volume(pages: List[tuple], from_leaf: str, to_leaf: str) -> Volume:
    """ページの並び [(ページ名, ウィキテキスト), …] から、葉の範囲を切り出して 1 巻にする。"""
    segments: List[Segment] = []
    for title, wikitext in pages:
        segments.extend(page_segments(title, wikitext))
    leaves = [s.leaf for s in segments]
    if from_leaf not in leaves or to_leaf not in leaves:
        raise ValueError("葉が見つからない: %s 〜 %s" % (from_leaf, to_leaf))
    first = leaves.index(from_leaf)
    last = len(leaves) - 1 - leaves[::-1].index(to_leaf)

    vol = Volume()
    parts: List[str] = []
    length = 0
    current_leaf = None
    open_note: Optional[Note] = None
    for seg in segments[first : last + 1]:
        if seg.leaf != current_leaf:
            current_leaf = seg.leaf
            vol.leaf_starts.append((length, seg.leaf, seg.page))
        if seg.kind == "note":
            if open_note is None:
                open_note = Note(seg.text, seg.leaf, seg.page, length)
                vol.notes.append(open_note)
            else:
                open_note.text += seg.text
            continue
        open_note = None
        if seg.kind == "heading":
            vol.headings.append(Heading(seg.text, seg.leaf, length))
            continue
        parts.append(seg.text)
        length += len(seg.text)
    vol.text = "".join(parts)
    if "{{" in vol.text or "}}" in vol.text:
        raise UnknownMarkup("本文に記号が残っている")
    return vol

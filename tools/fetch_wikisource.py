#!/usr/bin/env python3
"""維基文庫から、四庫全書本の『後漢書』『三國志』の巻を取ってきて sources/ に置く。

使い方:  python3 tools/fetch_wikisource.py 74 93 1上 6
          python3 tools/fetch_wikisource.py 魏1
（四庫全書本の巻で指す。上下に分かれる巻は「1上」、三國志は「魏1」「蜀5」「吳2」のように書く）

四庫全書本は志（30 巻）を紀の後ろに置くので、巻の番号が通行の本と違う。
  紀（巻1〜10）は同じ。巻11〜40 は志。巻41〜120 は列伝で、通行の巻＝四庫本の巻−30。

- 巻のページ（後漢書 (四庫全書本)/卷074）から、影印のどのページ・どの葉かを読む。
- そのページ（Page: 名前空間）のウィキテキストを、版の番号つきで保存する。
- 問い合わせは、巻の定義に 1 回、ページは 50 枚ごとに 1 回。間を空ける。取りすぎると 429 が返る。
- 取ってきた文字は直さない。
"""

import hashlib
import json
import re
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

API = "https://zh.wikisource.org/w/api.php"
USER_AGENT = "LaterHan-research-script/0.1"
ROOT = Path(__file__).resolve().parent.parent
HOUHANSHU = ROOT / "sources" / "wikisource-skqs"
SANGUOZHI = ROOT / "sources" / "wikisource-skqs-sgz"


def sanguozhi_title(arg):
    """「魏1」→ 巻のページの題。三國志の巻でなければ None。"""
    m = re.match(r"([魏蜀吳])(\d+)$", arg)
    return m and "三國志 (四庫全書本)/%s志/卷%02d" % (m.group(1), int(m.group(2)))


def split_juan(arg):
    """「1上」→ (1, "上")、「74」→ (74, "")。"""
    m = re.match(r"(\d+)([上下]?)$", arg)
    if not m:
        raise SystemExit("巻の書き方が違う: %s" % arg)
    return int(m.group(1)), m.group(2)


def common_juan(number, part):
    """四庫全書本の巻から、通行の巻を出す。志（巻11〜40）は対応を決めていない。"""
    if number <= 10:
        return "%d%s" % (number, part)
    if number >= 41:
        return "%d%s" % (number - 30, part)
    return None


def api(titles, extra_prop=""):
    params = {
        "action": "query",
        "prop": "revisions" + extra_prop,
        "rvprop": "ids|timestamp|content",
        "rvslots": "main",
        "titles": "|".join(titles),
        "format": "json",
        "formatversion": "2",
    }
    req = urllib.request.Request(
        API + "?" + urllib.parse.urlencode(params), headers={"User-Agent": USER_AGENT}
    )
    with urllib.request.urlopen(req, timeout=60) as res:
        data = json.load(res)
    if "continue" in data:
        raise SystemExit("結果が 1 回に収まらなかった。巻を分けて取る。")
    return data["query"]["pages"]


def main(argv):
    if not argv:
        raise SystemExit(__doc__)
    vol_titles = {sanguozhi_title(a): (a, None) for a in argv if sanguozhi_title(a)}
    out = SANGUOZHI if vol_titles else HOUHANSHU
    if vol_titles and len(vol_titles) != len(argv):
        raise SystemExit("後漢書と三國志は、分けて取る。")
    if not vol_titles:
        for number, part in map(split_juan, argv):
            vol_titles["後漢書 (四庫全書本)/卷%03d%s" % (number, part)] = ("%d%s" % (number, part), common_juan(number, part))
    retrieved = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    manifest_path = out / "manifest.json"
    manifest = (
        json.loads(manifest_path.read_text(encoding="utf-8"))
        if manifest_path.exists()
        else {"volumes": {}, "pages": {}}
    )

    wanted = []
    for page in api(list(vol_titles)):
        j, common = vol_titles[page["title"]]
        if "revisions" not in page:
            raise SystemExit("巻のページが無い: %s" % page["title"])
        rev = page["revisions"][0]
        text = rev["slots"]["main"]["content"]
        m = re.search(
            r"\{\{transclude pages\s*\|([^|]+)\|(\d+)\s*\|(\d+)\s*"
            r"\|fromsection=([^|\s]+)\s*\|tosection=([^|\s]+)",
            text,
        )
        if not m:
            raise SystemExit("巻 %s のページの定義が読めない" % j)
        djvu, first, last, from_leaf, to_leaf = m.groups()
        djvu = djvu.strip().replace("_", " ")
        manifest["volumes"][j] = {
            "juan_skqs": j,
            "juan_common": common,
            "title": page["title"],
            "revid": rev["revid"],
            "rev_timestamp": rev["timestamp"],
            "retrieved_at": retrieved,
            "djvu": djvu,
            "first_page": int(first),
            "last_page": int(last),
            "from_leaf": from_leaf,
            "to_leaf": to_leaf,
        }
        wanted += ["Page:%s/%d" % (djvu, n) for n in range(int(first), int(last) + 1)]

    wanted = [t for t in dict.fromkeys(wanted) if t not in manifest["pages"]]  # 既に取ったページは取り直さない
    fetched = []
    for i in range(0, len(wanted), 50):
        time.sleep(8)
        fetched += api(wanted[i : i + 50], "|proofread")
    for page in fetched:
        if "revisions" not in page:
            raise SystemExit("ページが無い: %s" % page["title"])
        rev = page["revisions"][0]
        text = rev["slots"]["main"]["content"]
        book, number = re.match(r"Page:文淵閣四庫全書 (\d+)冊\.djvu/(\d+)$", page["title"]).groups()
        rel = "%s/%03d.wikitext" % (book, int(number))
        path = out / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        manifest["pages"][page["title"]] = {
            "file": rel,
            "revid": rev["revid"],
            "rev_timestamp": rev["timestamp"],
            "retrieved_at": retrieved,
            "proofread": page.get("proofread", {}).get("quality_text"),
            "sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
        }
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=1, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print("%d 巻、%d ページを %s に置いた" % (len(vol_titles), len(wanted), out.relative_to(ROOT)))


if __name__ == "__main__":
    main(sys.argv[1:])

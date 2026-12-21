#!/usr/bin/env python3
"""維基文庫から、四庫全書本『後漢書』の巻を取ってきて sources/ に置く。

使い方:  python3 tools/fetch_wikisource.py 74 93 1上 6
（四庫全書本の巻で指す。上下に分かれる巻は「1上」のように書く）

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
OUT = ROOT / "sources" / "wikisource-skqs"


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
    juans = [split_juan(a) for a in argv]
    retrieved = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    manifest_path = OUT / "manifest.json"
    manifest = (
        json.loads(manifest_path.read_text(encoding="utf-8"))
        if manifest_path.exists()
        else {"volumes": {}, "pages": {}}
    )

    vol_titles = {"後漢書 (四庫全書本)/卷%03d%s" % j: j for j in juans}
    wanted = []
    for page in api(list(vol_titles)):
        number, part = vol_titles[page["title"]]
        j = "%d%s" % (number, part)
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
            "juan_common": common_juan(number, part),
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
        path = OUT / rel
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
    print("%d 巻、%d ページを %s に置いた" % (len(juans), len(wanted), OUT.relative_to(ROOT)))


if __name__ == "__main__":
    main(sys.argv[1:])

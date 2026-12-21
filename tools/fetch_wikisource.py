#!/usr/bin/env python3
"""維基文庫から、四庫全書本『後漢書』の巻を取ってきて sources/ に置く。

使い方:  python3 tools/fetch_wikisource.py 74 93
（数字は四庫全書本の巻。通行の巻44＝四庫本の巻74、巻63＝巻93）

- 巻のページ（後漢書 (四庫全書本)/卷074）から、影印のどのページ・どの葉かを読む。
- そのページ（Page: 名前空間）のウィキテキストを、版の番号つきで保存する。
- 問い合わせは、巻の定義に 1 回、ページに 1 回。取りすぎると 429 が返る。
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
# 四庫全書本は志を紀の後ろに置くので、列伝の巻の番号が通行の本より 30 多い。
COMMON_JUAN = {74: "44", 93: "63"}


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
    juans = [int(a) for a in argv]
    if not juans:
        raise SystemExit(__doc__)
    retrieved = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    manifest_path = OUT / "manifest.json"
    manifest = (
        json.loads(manifest_path.read_text(encoding="utf-8"))
        if manifest_path.exists()
        else {"volumes": {}, "pages": {}}
    )

    vol_titles = {"後漢書 (四庫全書本)/卷%03d" % j: j for j in juans}
    wanted = []
    for page in api(list(vol_titles)):
        j = vol_titles[page["title"]]
        rev = page["revisions"][0]
        text = rev["slots"]["main"]["content"]
        m = re.search(
            r"\{\{transclude pages\s*\|([^|]+)\|(\d+)\s*\|(\d+)\s*"
            r"\|fromsection=([^|\s]+)\s*\|tosection=([^|\s]+)",
            text,
        )
        if not m:
            raise SystemExit("巻 %d のページの定義が読めない" % j)
        djvu, first, last, from_leaf, to_leaf = m.groups()
        djvu = djvu.strip().replace("_", " ")
        manifest["volumes"][str(j)] = {
            "juan_skqs": str(j),
            "juan_common": COMMON_JUAN.get(j),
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

    time.sleep(5)
    for page in api(wanted, "|proofread"):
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

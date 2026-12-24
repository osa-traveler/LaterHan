"""GitHub Pages に出すページ（site/）を、データベースから書き出す。

書き出すのは三公の在任の一覧（site/sangong.html）。トップページ（site/index.html）は手で書く。
書き出したものは git に入れる。データを直したら `python3 -m laterhan site` で作り直す（試験で古さを確かめる）。
ビューワは大きいので git に入れず、公開のときに GitHub Actions が `pages` で組み立てる。
"""

import json
import shutil
from html import escape
from pathlib import Path

from . import db, export
from .search import fold_table

DEFAULT_OUT = db.ROOT / "site"
PAGES_OUT = db.ROOT / "build" / "pages"
SEATS = (("太尉", "大司馬", "軍事"), ("司徒", "大司徒", "民政"), ("司空", "大司空", "土木など"))
KINDS = {"免罷": ("k-men", "免・罷"), "死": ("k-shi", "死去"), "転任": ("k-ten", "転任"), "廃官": ("k-hai", "廃官")}
# 探すときにだけならす字。検索用の表（search.py）に無く、三公の名に要るもの
MORE = {"弘": "𢎞", "玄": "𤣥", "龐": "龎", "虔": "䖍", "褒": "襃", "褎": "襃", "棱": "稜", "晧": "皓", "溫": "温", "戫": "𢒰", "郁": "𢒰", "演": "縯", "段": "叚", "豓": "豔", "艷": "豔", "艶": "豔", "熙": "熹"}
# 書体に無いことのある字と、通行の字。底本の字は残し、横に添える
COMMON = {"𤣥": "玄", "𢎞": "弘", "䖍": "虔", "𨽻": "隸", "𦵏": "葬"}
FIRST, LAST = 25, 209  # 図の年の範囲
DIGITS = "〇一二三四五六七八九"


def kanji(n: int) -> str:
    if n == 1:
        return "元"
    tens, ones = divmod(n, 10)
    return ("" if tens == 0 else ("" if tens == 1 else DIGITS[tens]) + "十") + (DIGITS[ones] if ones else "")


def month_number(text, before: float) -> float:
    """図の上の位置に使う月。閏月は何月の後か書かれていないので、前の記事と同じ所に置く。"""
    if not text or text.startswith("閏"):
        return before
    return {"正": 1, "十": 10, "十一": 11, "十二": 12}.get(text[:-1]) or DIGITS.index(text[0])


def rows_of(con) -> list:
    out, at = [], {}
    for r in con.execute(
            "SELECT t.*, a.name AS sera, a.start_year + t.start_year - 1 AS swest, b.name AS eera, "
            "b.start_year + t.end_year - 1 AS ewest FROM tenures t JOIN eras a ON a.id = t.start_era "
            "JOIN eras b ON b.id = t.end_era ORDER BY t.seat, t.seq"):
        d = dict(r)
        for s, era, west in (("start", "sera", "swest"), ("end", "eera", "ewest")):
            d[s + "_text"] = "%s%s年%s%s" % (d[era], kanji(d[s + "_year"]), d[s + "_month"] or "", d[s + "_day"] or "")
            year, month = at.get(d["seat"], (0, 0))
            month = month_number(d[s + "_month"], month if year == d[west] else 6)
            at[d["seat"]] = (d[west], month)
            d[s + "_at"] = d[west] + (month - 0.5) / 12
            d[s + "_p"] = con.execute("SELECT * FROM passages WHERE id = ?", (d[s + "_passage"],)).fetchone()
        d["who"] = d["person_id"] or d["name"]
        d["names"] = [d["name"]] + [n[0] for n in con.execute(
            "SELECT name FROM persons WHERE id = ? UNION SELECT name FROM person_names WHERE person_id = ?",
            (d["person_id"], d["person_id"]))]
        out.append(d)
    return out


def chart(rows: list) -> str:
    """三つの席を並べた帯の図。"""
    left, width, lane, top = 52, 1100, 40, 22
    x = lambda y: left + (y - FIRST) / (LAST - FIRST) * (width - left - 8)
    parts = ['<svg viewBox="0 0 %d %d" role="img" aria-label="三公の在任の帯。左が西暦25年、右が208年">' % (width, top + lane * 3 + 4)]
    for y in range(40, LAST, 20):
        parts.append('<line class="grid" x1="{0:.1f}" x2="{0:.1f}" y1="{1}" y2="{2}"/><text class="year" x="{0:.1f}" y="13">{3}</text>'.format(
            x(y), top - 4, top + lane * 3, y))
    for i, (seat, _, _) in enumerate(SEATS):
        y = top + lane * i
        parts.append('<text class="lane" x="0" y="%d">%s</text>' % (y + 22, seat))
        for r in rows:
            if r["seat"] != seat:
                continue
            a, b = x(r["start_at"]), x(r["end_at"])
            parts.append('<a href="#%s" tabindex="-1"><rect class="%s" data-who="%s" x="%.1f" y="%d" width="%.1f" height="28" rx="1.5"><title>%s %d〜%d年</title></rect></a>' % (
                r["id"], KINDS[r["end_kind"]][0], escape(r["who"]), a, y + 3, max(b - a - 1, 1.6), escape(common(r["name"])), r["swest"], r["ewest"]))
    return "".join(parts) + "</svg>"


def common(name: str) -> str:
    return "".join(COMMON.get(c, c) for c in name)


def years(r) -> str:
    if r["swest"] == r["ewest"]:
        return "<b>%d</b>" % r["swest"]
    return "<b>%d</b><span>–</span><b>%d</b>" % (r["swest"], r["ewest"])


def quote(r, side: str, label: str) -> str:
    p = r[side + "_p"]
    leaf = p["leaf_from"] if p["leaf_from"] == p["leaf_to"] else "%s〜%s" % (p["leaf_from"], p["leaf_to"])
    rare = "、".join("%s＝%s" % (c, COMMON[c]) for c in dict.fromkeys(p["quote"]) if c in COMMON)
    rare = ' <span class="tag">%s</span>' % rare if rare else ""
    return '<p><span class="label">%s</span><q lang="lzh">%s</q>%s <a href="%s">巻%s %s</a></p>' % (
        label, escape(p["quote"]), rare, escape(p["url"]), escape(p["juan"]), escape(leaf))


def item(r, times: dict) -> str:
    css, word = KINDS[r["end_kind"]]
    word = "%sへ" % r["end_to"] if r["end_to"] else word
    tags = ""
    if r["title"] != r["seat"] or r["duty"]:
        tags = ' <span class="tag">%s%s</span>' % (r["duty"] or "", escape(r["title"]))
    if common(r["name"]) != r["name"]:
        tags = ' <span class="tag">底本は「%s」</span>' % escape(r["name"]) + tags
    n = times[r["who"]]
    more = ' <button type="button" class="all" data-name="%s">三公に%d回</button>' % (escape(common(r["name"])), n) if n > 1 else ""
    note = '<p class="note">%s</p>' % escape(r["note"]) if r["note"] else ""
    return (
        '<li id="{id}" data-who="{who}" data-names="{names}"><div class="years">{years}</div>'
        '<div class="body"><div class="head"><span class="name" lang="zh-Hant">{name}</span>{tags}{more}<span class="end {css}">{word}</span></div>'
        '<details><summary>{at} 〜 {bt}</summary>{q1}{q2}{note}</details></div></li>'
    ).format(id=r["id"], who=escape(r["who"]), names=escape(" ".join(dict.fromkeys(r["names"]))), years=years(r),
             name=escape(common(r["name"])), tags=tags, more=more, css=css, word=escape(word), at=r["start_text"], bt=r["end_text"],
             q1=quote(r, "start", "就任"), q2=quote(r, "end", "退任"), note=note)


def fold_map(rows: list) -> dict:
    """ページの中の検索で使う、字体をならす表。名に出る字にかかわるものだけにする。"""
    table = {chr(k): v for k, v in fold_table(db.DATA_DIR).items()}
    table.update({k: table.get(v, v) for k, v in MORE.items()})
    used = {table.get(c, c) for r in rows for n in r["names"] for c in n}
    return {k: v for k, v in sorted(table.items()) if v in used}


CSS = """
:root{color-scheme:light dark;--bg:light-dark(#f1f3f1,#161a19);--surface:light-dark(#fff,#1f2422);--ink:light-dark(#1c2220,#e7eae5);--ink2:light-dark(#4d5653,#abb4b0);--line:light-dark(#cdd3d0,#3b4340);--edge:light-dark(#8b9591,#76807c);--accent:light-dark(#1f4e9e,#8db1ee);--men:light-dark(#5f6664,#a0a8a5);--shi:light-dark(#b3261e,#f08a7e);--ten:light-dark(#1f4e9e,#8db1ee);--hai:light-dark(#8a5a00,#ddae4e);
--gothic:"Hiragino Sans","Yu Gothic","Noto Sans CJK JP",sans-serif;--mincho:"Hiragino Mincho ProN","Yu Mincho","Noto Serif CJK JP","Songti TC","Songti SC","PMingLiU-ExtB","MingLiU-ExtB","SimSun-ExtB",serif}
*{box-sizing:border-box}[hidden]{display:none!important}
body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.7 var(--gothic)}
main,footer{max-width:64rem;margin:0 auto;padding:0 16px}
a{color:var(--accent);text-underline-offset:3px}:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
.back{margin:0;padding-top:20px;font-size:13px}
h1{font:600 clamp(28px,5vw,40px)/1.3 var(--mincho);margin:8px 0 8px}
.lead{max-width:42rem;margin:0 0 8px}
.caution{max-width:42rem;margin:0 0 24px;color:var(--ink2);font-size:13px}
.chart{overflow-x:auto;background:var(--surface);border:1px solid var(--line);padding:14px 14px 8px}
.chart svg{display:block;width:100%;min-width:820px;height:auto}
.grid{stroke:var(--line)}.year,.lane{fill:var(--ink2);font:12px var(--gothic)}.year{text-anchor:middle}.lane{fill:var(--ink);font:600 16px var(--mincho)}
rect{stroke:transparent;stroke-width:1}rect.k-men{fill:var(--men)}rect.k-shi{fill:var(--shi)}rect.k-ten{fill:var(--ten)}rect.k-hai{fill:var(--hai)}
a:hover rect{stroke:var(--ink)}rect.off{opacity:.16}
.legend{display:flex;flex-wrap:wrap;gap:2px 18px;margin:8px 0 28px;padding:0;list-style:none;font-size:13px;color:var(--ink2)}
.legend i{display:inline-block;width:10px;height:10px;margin-right:6px}
.k-men i{background:var(--men)}.k-shi i{background:var(--shi)}.k-ten i{background:var(--ten)}.k-hai i{background:var(--hai)}
.bar{position:sticky;top:0;z-index:1;display:flex;flex-wrap:wrap;gap:8px 16px;align-items:center;background:var(--bg);border-bottom:1px solid var(--line);padding:8px 0}
.tabs{display:flex}.tabs button{font:600 17px/1 var(--mincho);color:var(--ink2);background:none;border:0;border-bottom:3px solid transparent;padding:12px 14px;min-height:44px;cursor:pointer}
.tabs button[aria-pressed=true]{color:var(--ink);border-color:var(--ink)}
.find{margin-left:auto;display:flex;gap:8px;align-items:center;font-size:13px}
.find input{font:inherit;font-size:16px;color:inherit;width:11em;padding:7px 10px;border:1px solid var(--edge);border-radius:4px;background:var(--surface)}
input::-webkit-search-cancel-button{display:none}
#status{margin:12px 0 0;font-size:13px;color:var(--ink2);}#status:empty{display:none}
h2{font:600 22px/1.4 var(--mincho);margin:20px 0 4px}h2 small{font:13px var(--gothic);color:var(--ink2);margin-left:10px}
ol{list-style:none;margin:0 0 32px;padding:0}
li[id]{display:grid;grid-template-columns:7.2em minmax(0,1fr);gap:0 12px;padding:10px 0;border-bottom:1px solid var(--line);scroll-margin-top:76px}
li:target{background:var(--surface);box-shadow:-8px 0 var(--surface),8px 0 var(--surface)}
.years{font-variant-numeric:tabular-nums;padding-top:3px;white-space:nowrap}.years b{font-weight:500}.years span{margin:0 4px;color:var(--ink2)}
.head{display:flex;flex-wrap:wrap;gap:2px 10px;align-items:baseline}.name{font:600 20px/1.5 var(--mincho)}
.tag{font-size:12px;color:var(--ink2)}.end{margin-left:auto;font-size:13px}
.end.k-men{color:var(--ink2)}.end.k-shi{color:var(--shi)}.end.k-ten{color:var(--ten)}.end.k-hai{color:var(--hai)}
.all{font:12px var(--gothic);color:var(--accent);background:none;border:0;padding:4px 0;text-decoration:underline;text-underline-offset:3px;cursor:pointer}
summary{cursor:pointer;color:var(--ink2);font-size:13px;width:fit-content;max-width:100%}
details p{margin:6px 0;font-size:14px;overflow-wrap:anywhere}q{font:17px/1.7 var(--mincho);quotes:"「" "」"}.label{color:var(--ink2);font-size:12px;margin-right:8px}.note{color:var(--ink2)}
footer{color:var(--ink2);font-size:13px;padding-bottom:56px}footer p{max-width:46rem;margin:0 0 10px}
@media(max-width:560px){li[id]{grid-template-columns:minmax(0,1fr)}.find{margin-left:0}li[id]{scroll-margin-top:124px}}
"""

JS = """
(() => {
  const fold = FOLD, ease = s => [...s.normalize('NFC')].map(c => fold[c] || c).join('');
  const $ = s => document.querySelector(s), $$ = s => [...document.querySelectorAll(s)];
  const items = $$('li[id]').map(el => ({el, who: el.dataset.who, names: el.dataset.names.split(' ').map(ease)}));
  const sections = $$('section[data-seat]'), tabs = $$('.tabs button'), input = $('#q'), rects = $$('rect[data-who]');
  let seat = '太尉';
  function show() {
    const q = ease(input.value.trim()), hit = new Set();
    let n = 0;
    for (const i of items) {
      const ok = !q || i.names.some(x => x.includes(q));
      i.el.hidden = !ok;
      if (ok && q) { hit.add(i.who); n++; }
    }
    for (const s of sections) s.hidden = q ? !s.querySelector('li[id]:not([hidden])') : s.dataset.seat !== seat;
    for (const c of $$('.count')) c.hidden = !!q;
    for (const t of tabs) t.setAttribute('aria-pressed', String(!q && t.dataset.seat === seat));
    for (const r of rects) r.classList.toggle('off', !!q && !hit.has(r.dataset.who));
    $('#status').textContent = q ? (n ? `三公のすべてから ${hit.size} 人、${n} 件` : '見つかりません。別の字体か、姓だけで試してください。') : '';
    $('#clear').hidden = !input.value;
  }
  function jump() {
    const el = document.getElementById(location.hash.slice(1));
    if (!el || !el.matches('li[id]')) return;
    if (el.hidden) input.value = '';
    seat = el.closest('section').dataset.seat;
    show();
    el.querySelector('details').open = true;
    el.scrollIntoView();
  }
  tabs.forEach(t => t.addEventListener('click', () => { seat = t.dataset.seat; input.value = ''; show(); }));
  input.addEventListener('input', show);
  $('#clear').addEventListener('click', () => { input.value = ''; show(); input.focus(); });
  document.addEventListener('click', e => {
    const b = e.target.closest('.all');
    if (b) { input.value = b.dataset.name; show(); $('.bar').scrollIntoView(); }
    const a = e.target.closest('.chart a');
    if (a && a.getAttribute('href') === location.hash) jump();
  });
  addEventListener('hashchange', jump);
  $('.bar').hidden = false;
  show();
  jump();
})();
"""


def sangong_page(con) -> str:
    rows = rows_of(con)
    times: dict = {}
    for r in rows:
        times[r["who"]] = times.get(r["who"], 0) + 1
    sections = []
    for seat, was, work in SEATS:
        mine = [r for r in rows if r["seat"] == seat]
        sections.append('<section data-seat="%s"><h2>%s<small>%s。51年より前は%s<span class="count">。%d件</span></small></h2><ol>%s</ol></section>' % (
            seat, seat, work, was, len(mine), "\n".join(item(r, times) for r in mine)))
    fold = json.dumps(fold_map(rows), ensure_ascii=False, separators=(",", ":"))
    return """<!doctype html>
<html lang="ja">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>後漢の三公 — LaterHan</title>
<meta name="description" content="『後漢書』の本紀から拾った、太尉・司徒・司空の在任の一覧。">
<style>%s</style>
</head>
<body>
<!-- laterhan/site.py が書き出したもの。じかに直さない -->
<main>
<p class="back"><a href="./">LaterHan</a></p>
<h1>後漢の三公</h1>
<p class="lead">朝廷の最高の官、太尉・司徒・司空に、だれがいつ就いたか。『後漢書』の本紀の任免の記事から拾った、25年から208年までの%d件、%d人。</p>
<p class="caution">記録は AI が入力したもので、人の確かめはまだ。底本の文字起こしも校正前です。</p>
<div class="chart">%s</div>
<ul class="legend"><li>帯の色は退き方</li>%s</ul>
<div class="bar" hidden>
<div class="tabs" role="group" aria-label="官">%s</div>
<div class="find"><label for="q">名で探す</label><input id="q" type="search" placeholder="胡広、楊" autocomplete="off"><button type="button" id="clear" class="all" hidden>消す</button></div>
</div>
<p id="status" role="status"></p>
%s
</main>
<footer>
<p>建武二十七年（51）に、大司馬を太尉に改め、大司徒・大司空から「大」を取った。建安十三年（208）に三公の官を廃した。</p>
<p>西暦は年号の年を直したもので、年の終わりの月は翌年に入ることがある。図の位置は月までのおおよそ。「行」は代行。任じられたが受けなかった袁紹（196年の太尉）と、更始帝の三公は入れていない。列伝に書かれた年とは、まだ突き合わせていない。</p>
<p>底本は文淵閣四庫全書本『後漢書』。本文は<a href="https://zh.wikisource.org/">維基文庫</a>の文字起こし（<a href="https://creativecommons.org/licenses/by-sa/4.0/deed.ja">CC BY-SA 4.0</a>）で、字は底本のまま。一覧の記録は LaterHan（osa-traveler）、<a href="https://creativecommons.org/licenses/by/4.0/deed.ja">CC BY 4.0</a>。<a href="https://github.com/osa-traveler/LaterHan/blob/main/data/sangong.json">元のデータ</a></p>
</footer>
<script>%s</script>
</body>
</html>
""" % (CSS, len(rows), len(times), chart(rows),
       "".join('<li class="%s"><i></i>%s</li>' % v for v in KINDS.values()),
       "".join('<button type="button" data-seat="%s">%s</button>' % (s[0], s[0]) for s in SEATS),
       "\n".join(sections), JS.replace("FOLD", fold, 1))


def write(path: Path, out: Path = DEFAULT_OUT) -> Path:
    con = db.connect(path)
    try:
        page = sangong_page(con)
    finally:
        con.close()
    Path(out).mkdir(parents=True, exist_ok=True)
    target = Path(out) / "sangong.html"
    target.write_text(page, encoding="utf-8")
    return target


def write_pages(path: Path, out: Path = PAGES_OUT) -> Path:
    """公開する一式を out に組み立てる。site/ をそのまま置き、viewer/ にビューワを書き出す。"""
    out = Path(out)
    if out.exists():
        if any(out.iterdir()) and not (out / "viewer" / "data.json").exists():
            raise db.DataError("%s は組み立て先ではないらしい（viewer/data.json が無い）。空の場所を指す。" % out)
        shutil.rmtree(out)
    shutil.copytree(DEFAULT_OUT, out, ignore=shutil.ignore_patterns(".*"))
    export.write_site(path, out / "viewer")
    return out

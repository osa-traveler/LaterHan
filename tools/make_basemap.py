#!/usr/bin/env python3
"""ビュー「出身」の下絵（陸と川）を作り、viewer/geo/base.json に置く。

使い方:  python3 tools/make_basemap.py [取ってきたものを置く場所]
（場所を書けば、そこにあるファイルは取り直さない。書かなければ、終わったら残さない）

- 出どころは Natural Earth（パブリックドメイン）。版を決めて取る。
- 東経 94〜124 度・北緯 22〜42 度だけを切り取り、点を間引く。
- 海岸線と川は、いまのもの。後漢の黄河や海岸とは違う。国境と行政区画は入れない。
- 全土用は 1:50m の陸、寄ったとき用は 1:10m の陸。1:50m の川には渭水と淮水が無いので、川はどちらも 1:10m から作る。
"""

import hashlib
import json
import sys
import tempfile
import urllib.request
from datetime import date
from pathlib import Path

VERSION = "v5.1.2"
URL = "https://raw.githubusercontent.com/nvkelso/natural-earth-vector/%s/geojson/%s.geojson"
OUT = Path(__file__).resolve().parent.parent / "viewer" / "geo" / "base.json"
BOX = (94.0, 22.0, 124.0, 42.0)
MARGIN = 0.5  # 縁が画面に出ないよう、少し外まで取る
# Natural Earth の川の名 → 画面の名。範囲の外にある同じ名の川は、切り取りで落ちる
MAIN = {"Huang": "黄河", "Tongtian": "長江", "Jinsha": "長江", "Chang Jiang": "長江", "Yangtze": "長江",
        "Han": "漢水", "Wei": "渭水", "Huai": "淮水"}
BRANCH = {"Fen": "汾水", "Jing": "涇水", "Ying": "潁水", "Qin": "沁水", "Dan": "丹水", "Xiang": "湘水",
          "Gan": "贛水", "Jialing": "嘉陵江", "Min": "岷江"}


def fetch(name, folder):
    path = Path(folder) / (name + ".geojson")
    if not path.exists():
        req = urllib.request.Request(URL % (VERSION, name), headers={"User-Agent": "LaterHan-research-script/0.1"})
        with urllib.request.urlopen(req, timeout=120) as res:
            path.write_bytes(res.read())
    raw = path.read_bytes()
    return json.loads(raw.decode("utf-8")), hashlib.sha256(raw).hexdigest()


def edges():
    x0, y0, x1, y1 = BOX[0] - MARGIN, BOX[1] - MARGIN, BOX[2] + MARGIN, BOX[3] + MARGIN
    return [(0, x0, 1), (0, x1, -1), (1, y0, 1), (1, y1, -1)]  # (軸, 境, 内側の向き)


def cross(a, b, axis, at):
    t = (at - a[axis]) / (b[axis] - a[axis])
    return [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t]


def clip_ring(ring):
    """多角形を範囲で切る（Sutherland–Hodgman）。"""
    for axis, at, sign in edges():
        out = []
        for i, b in enumerate(ring):
            a = ring[i - 1]
            ina, inb = (a[axis] - at) * sign >= 0, (b[axis] - at) * sign >= 0
            if ina != inb:
                out.append(cross(a, b, axis, at))
            if inb:
                out.append(b)
        ring = out
        if len(ring) < 3:
            return []
    return ring


def clip_line(line):
    """折れ線を範囲で切る。外へ出たら、そこで分ける。"""
    lines = [line]
    for axis, at, sign in edges():
        nexts = []
        for l in lines:
            now = []
            for i, b in enumerate(l):
                inb = (b[axis] - at) * sign >= 0
                if i:
                    a = l[i - 1]
                    if ((a[axis] - at) * sign >= 0) != inb:
                        now.append(cross(a, b, axis, at))
                        if not inb:
                            nexts.append(now)
                            now = []
                if inb:
                    now.append(b)
            if len(now) > 1:
                nexts.append(now)
        lines = nexts
    return [l for l in lines if len(l) > 1]


def thin(points, tol):
    """点を間引く（Douglas–Peucker）。"""
    if len(points) < 3:
        return points
    keep, stack = {0, len(points) - 1}, [(0, len(points) - 1)]
    while stack:
        i, j = stack.pop()
        (ax, ay), (bx, by) = points[i], points[j]
        dx, dy = bx - ax, by - ay
        size = dx * dx + dy * dy
        far, at = 0, None
        for k in range(i + 1, j):
            px, py = points[k][0] - ax, points[k][1] - ay
            t = max(0, min(1, (px * dx + py * dy) / size)) if size else 0
            d = (px - t * dx) ** 2 + (py - t * dy) ** 2
            if d > far:
                far, at = d, k
        if at is not None and far > tol * tol:
            keep.add(at)
            stack += [(i, at), (at, j)]
    return [points[k] for k in sorted(keep)]


def tidy(points):
    out = []
    for x, y in points:
        p = [round(x, 3), round(y, 3)]
        if not out or out[-1] != p:
            out.append(p)
    return out


def area(ring):
    return abs(sum(ring[i - 1][0] * p[1] - p[0] * ring[i - 1][1] for i, p in enumerate(ring))) / 2


def land(data, tol, smallest):
    rings = []
    for f in data["features"]:
        g = f["geometry"]
        for poly in g["coordinates"] if g["type"] == "MultiPolygon" else [g["coordinates"]]:
            for ring in poly:
                cut = clip_ring([p[:2] for p in ring[:-1]])
                if cut and area(cut) >= smallest:
                    half = len(cut) // 2  # 閉じた形は、二つに分けて間引く
                    r = tidy(thin(cut[: half + 1], tol)[:-1] + thin(cut[half:] + cut[:1], tol)[:-1])
                    if len(r) > 2:
                        rings.append(r)
    return rings


def first_lon(geometry):
    c = geometry["coordinates"]
    return c[0][0][0] if geometry["type"] == "MultiLineString" else c[0][0]


def rivers(data, names, tol):
    out = {}
    for f in data["features"]:
        name, g = names.get(f["properties"].get("name")), f["geometry"]
        if not name or not g:
            continue
        if name == "岷江" and first_lon(g) > 110:  # 福建の閩江も、ローマ字では Min
            continue
        for line in g["coordinates"] if g["type"] == "MultiLineString" else [g["coordinates"]]:
            for l in clip_line([p[:2] for p in line]):
                out.setdefault(name, []).append(tidy(thin(l, tol)))
    return [{"name": n, "lines": l} for n, l in out.items()]


def main():
    keep = Path(sys.argv[1]) if len(sys.argv) > 1 else None
    with tempfile.TemporaryDirectory() as tmp:
        got = {n: fetch(n, keep or tmp) for n in ("ne_50m_land", "ne_10m_land", "ne_10m_rivers_lake_centerlines")}
    river = got["ne_10m_rivers_lake_centerlines"][0]
    base = {
        "source": {
            "name": "Natural Earth", "version": VERSION, "license": "パブリックドメイン",
            "url": "https://www.naturalearthdata.com/", "retrieved": date.today().isoformat(),
            "files": {n: {"url": URL % (VERSION, n), "sha256": sha} for n, (_, sha) in got.items()},
            "note": "範囲を切り取り、点を間引いた。海岸線と川はいまのもの。",
        },
        "box": BOX,
        "marks": [
            {"name": "洛陽", "lon": 112.6183, "lat": 34.7195, "source": "ウィキデータ Q11133430（漢魏洛陽故城）"},
            {"name": "長安", "lon": 108.8586, "lat": 34.305, "source": "ウィキデータ Q11133390（漢長安城）"},
        ],
        "wide": {"land": land(got["ne_50m_land"][0], 0.03, 0.02), "rivers": rivers(river, MAIN, 0.03)},
        "near": {"land": land(got["ne_10m_land"][0], 0.008, 0.002), "rivers": rivers(river, dict(MAIN, **BRANCH), 0.008)},
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(base, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    print("%s に %d KB" % (OUT.name, OUT.stat().st_size // 1024))


if __name__ == "__main__":
    main()

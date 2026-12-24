#!/usr/bin/env python3
"""肖像（想像図）を作る道具。手順と決まりは .claude/skills/portrait/SKILL.md と portraits/README.md。

使い方:
  python3 tools/portrait.py todo                      # 伝を調べた人物のうち、肖像の無い人
  python3 tools/portrait.py facts chen-fan            # 姿・歳・官にかかわる記録を拾う
  python3 tools/portrait.py draw chen-fan 指示.txt    # 描く（共通の指示と画風の見本は自動で付く）
  python3 tools/portrait.py draw chen-fan 直し.txt --edit 1   # 1 枚目の案を直す
  python3 tools/portrait.py add chen-fan 記録.json --draft 2  # 選んだ案を縮めて、一覧に登録する
  python3 tools/portrait.py faces                     # 丸に使う小さな顔の絵を、全員分作り直す

draw は、ChatGPT のアプリに入っている Codex を呼ぶ（macOS だけ。ChatGPT の利用枠を使い、指示文と見本を OpenAI に送る）。
案は portraits/originals/drafts/ に、指示文と一緒に番号をつけて置く。前の案は消さない。
"""

import argparse
import json
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DB = ROOT / "build" / "laterhan.sqlite"
PORTRAITS = ROOT / "portraits"
SAMPLE = "hu-guang/ink.jpg"  # 画風の見本。冠の形を直してある
CODEX = ("/Applications/ChatGPT.app/Contents/Resources/codex-cli/bin/codex", "/opt/homebrew/bin/codex")
MADE_WITH = "ChatGPT（画像生成。Codex から。指示文は Claude）"
LIMIT = 220_000  # 公開する絵の大きさの上限（バイト）
FACE_SIZE = 256  # 丸に使う小さな顔の絵の、一辺の画素
FIELDS = ("basis", "imagined", "related_events", "face")

# 姿・体・歳・衣冠にかかわりそうな語。拾いすぎるので、読んで選ぶ
LOOKS = re.compile(
    "[貌肥瘦痩鬚須髯髮髪眉齒瘖躄杖冠幘巾衣袍裘綬貂蟬履劍佩]|華首|白首|面目|美色|身長|長[七八九]尺|姿|容儀|威儀|朝服|服飾|車服"
    "|圖畫|圖象|膂力|壯健|風疾|篤疾|羸|宫刑|腐刑|年[老二三四五六七八九十]|之年|時年|年[^，]{0,2}十餘")


def stop(message):
    raise SystemExit(message)


def connect():
    if not DB.exists():
        stop("データベースが無い。python3 -m laterhan init と load で作る。")
    con = sqlite3.connect("file:%s?mode=ro" % DB, uri=True)
    con.row_factory = sqlite3.Row
    return con


def index(base=None):
    return json.loads(((base or PORTRAITS) / "index.json").read_text(encoding="utf-8"))


def todo():
    done = {p["person"] for p in index()["portraits"]}
    for p in connect().execute(
            "SELECT p.id, p.name, p.note, (SELECT COUNT(*) FROM events e WHERE e.person_id = p.id) AS n FROM persons p"
            " WHERE p.id IN (SELECT person_id FROM surveys) ORDER BY n DESC, p.id"):
        if p["id"] not in done:
            print("%s\t%s\t出来事 %d\t%s" % (p["id"], p["name"], p["n"], (p["note"] or "").split("。")[0]))


def facts(person):
    con = connect()
    p = con.execute("SELECT * FROM persons WHERE id = ?", (person,)).fetchone()
    if not p:
        stop("人物が無い: %s" % person)
    print("# %s（%s）\n%s" % (p["name"], person, p["note"] or ""))
    print("名: " + "、".join("%s（%s）" % tuple(r) for r in con.execute(
        "SELECT name, kind FROM person_names WHERE person_id = ?", (person,))))
    print("\n## 官（伝の順）")
    for e in con.execute("SELECT id, kind, office, date_original FROM events WHERE person_id = ? AND office IS NOT NULL"
                         " ORDER BY seq", (person,)):
        print("%s %s %s %s" % (e["id"], e["kind"], e["office"], e["date_original"] or ""))
    print("\n## 姿・歳・衣冠にかかわりそうな記録（語で拾っただけ。ほかの人のことも混じる）")
    seen = set()
    for r in con.execute(
            "SELECT e.id AS event, e.person_id, e.summary, q.id AS passage, q.layer, q.cited_work, q.quote FROM events e"
            " JOIN event_evidence v ON v.event_id = e.id JOIN passages q ON q.id = v.passage_id"
            " WHERE e.person_id = ? OR e.id IN (SELECT event_id FROM event_participants WHERE person_id = ?)"
            " ORDER BY e.person_id != ?, e.seq", (person,) * 3):
        if (r["event"], r["passage"]) in seen or not LOOKS.search(r["quote"]):
            continue
        seen.add((r["event"], r["passage"]))
        print("%s / %s［%s%s］%s\n    %s" % (r["event"], r["passage"], r["layer"], "・" + r["cited_work"] if r["cited_work"] else "",
                                          r["quote"], r["summary"]))
    print("\n履歴のすべては python3 -m laterhan timeline %s --brief" % p["name"])


def drafts(base, person):
    """{番号: 絵}"""
    found = {}
    for f in (base / "originals" / "drafts").glob(person + "-*.png"):
        m = re.fullmatch(re.escape(person) + r"-(\d+)", f.stem)
        if m:
            found[int(m.group(1))] = f
    return found


def generate(prompt, picture):
    """Codex に 1 枚描かせて、できた絵の場所を返す。"""
    program = shutil.which("codex") or next((c for c in CODEX if Path(c).exists()), None)
    if not program:
        stop("Codex が無い。ChatGPT のアプリを入れてログインする。")
    with tempfile.TemporaryDirectory() as empty:  # リポジトリは見せない
        try:
            run = subprocess.run([program, "exec", "--skip-git-repo-check", "--sandbox", "read-only", "-c", 'approval_policy="never"',
                                  "-C", empty, "-i", str(picture), "--json", "-"],
                                 input=prompt, capture_output=True, text=True, timeout=420)
        except subprocess.TimeoutExpired:
            stop("7 分待っても終わらない。利用枠と通信を確かめる。")
    thread, said = None, []
    for line in run.stdout.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        thread = event.get("thread_id") or thread
        item = event.get("item") or {}
        said.append(item.get("text") or item.get("message") or event.get("message") or "")
    made = sorted((Path.home() / ".codex" / "generated_images" / thread).glob("*.png"),
                  key=lambda f: f.stat().st_mtime) if thread else []
    if not made:
        stop("絵ができなかった（終了 %d）。\n%s\n%s" % (run.returncode, "\n".join(filter(None, said)), run.stderr[-800:]))
    return made[-1]


def draw(person, text, edit=None):
    if not connect().execute("SELECT 1 FROM persons WHERE id = ?", (person,)).fetchone():
        stop("人物が無い: %s" % person)
    own = Path(text).read_text(encoding="utf-8").strip()
    place = PORTRAITS / "originals" / "drafts"
    if edit is None:
        picture = PORTRAITS / SAMPLE
        prompt = (PORTRAITS / "prompt-common.txt").read_text(encoding="utf-8").strip() + "\n" + own
        record = prompt
    else:
        picture = drafts(PORTRAITS, person).get(edit)
        if not picture:
            stop("その案が無い: %s-%d" % (person, edit))
        prompt = ("$imagegen を使って、添付の絵を編集した画像を1枚だけ生成してください。シェルのコマンドやファイルの編集はせず、生成だけしてください。"
                  "\n次に書くところだけを直し、ほかは顔も衣も構図も画風も、すべてそのまま残してください。色、文字、落款、印章、枠は入れないでください。\n" + own)
        record = picture.with_suffix(".txt").read_text(encoding="utf-8").strip() + "\n\n（上の指示でできた絵を添付して、直したときの指示）\n" + prompt
    made = generate(prompt, picture)
    place.mkdir(parents=True, exist_ok=True)
    number = max(drafts(PORTRAITS, person), default=0) + 1
    out = place / ("%s-%d.png" % (person, number))
    shutil.copyfile(made, out)
    out.with_suffix(".txt").write_text(record + "\n", encoding="utf-8")
    print(out)


def shrink(source, out):
    """長い辺 1000px まで、大きさは LIMIT まで。"""
    for quality in (82, 74, 66, 58):
        subprocess.run(["sips", "-Z", "1000", "-s", "format", "jpeg", "-s", "formatOptions", str(quality), str(source), "--out", str(out)],
                       check=True, capture_output=True)
        if out.stat().st_size <= LIMIT:
            return


def crop(picture, face, out):
    """関係図で丸く切り抜く範囲を、四角で切り出す（見て確かめるため）。"""
    size = subprocess.run(["sips", "-g", "pixelWidth", "-g", "pixelHeight", str(picture)], check=True, capture_output=True, text=True).stdout
    width, height = (int(n) for n in re.findall(r"pixel(?:Width|Height): (\d+)", size))
    x, y, r = face[0] * width, face[1] * height, face[2] * width
    if min(x - r, y - r) < 0 or x + r > width or y + r > height:
        print("注意：切り抜く丸が絵からはみ出す")
    side = str(int(2 * r))
    subprocess.run(["sips", "-c", side, side, "--cropOffset", str(max(1, int(y - r))), str(max(1, int(x - r))), str(picture), "--out", str(out)],
                   check=True, capture_output=True)


def make_face(picture, face):
    """丸に使う小さな顔の絵を、絵の隣に作る（ink.jpg なら ink-face.jpg）。大きな絵を何十枚も読ませないため。"""
    out = picture.with_name(picture.stem + "-face.jpg")
    with tempfile.TemporaryDirectory() as tmp:
        cut = Path(tmp) / "cut.jpg"
        crop(picture, face, cut)
        subprocess.run(["sips", "-z", str(FACE_SIZE), str(FACE_SIZE), "-s", "format", "jpeg", "-s", "formatOptions", "60",
                        str(cut), "--out", str(out)], check=True, capture_output=True)
    return out


def faces(base=None):
    base = base or PORTRAITS
    with ThreadPoolExecutor(6) as pool:
        made = list(pool.map(lambda p: make_face(base / p["file"], p["face"]), index(base)["portraits"]))
    print("作った: %d 枚、%d バイト" % (len(made), sum(f.stat().st_size for f in made)))


def add(person, record, draft, replace=False, base=None):
    base = base or PORTRAITS
    given = json.loads(Path(record).read_text(encoding="utf-8"))
    if set(given) != set(FIELDS) or not all(given.values()):
        stop("記録には %s を書く（ほかは道具が入れる）。" % "・".join(FIELDS))
    if len(given["face"]) != 3:
        stop("face は [横の中心, 縦の中心, 半径]")
    source = drafts(base, person).get(draft)
    if not source:
        stop("その案が無い: %s-%d" % (person, draft))
    prompt = source.with_suffix(".txt").read_text(encoding="utf-8").strip()
    for text in (prompt, json.dumps(given, ensure_ascii=False)):
        if re.search(r"/Users/|/home/|[\w.+-]+@[\w-]+\.\w", text):
            stop("公開する文に、ホームのパスかアドレスが入っている。")
    data = index(base)
    at = next((i for i, p in enumerate(data["portraits"]) if p["person"] == person), None)
    if at is not None and not replace:
        stop("もう登録してある。差し替えるなら --replace")
    today = date.today().isoformat()
    key = "%s-%s-%d" % (today, person, draft)
    data["prompts"][key] = prompt
    entry = {"person": person, "file": person + "/ink.jpg", "style": "水墨", "made_with": MADE_WITH, "received_on": today,
             "prompt": key, **{k: given[k] for k in FIELDS}}
    if at is None:
        data["portraits"].append(entry)
    else:
        old = data["portraits"][at].get("prompt")
        data["portraits"][at] = entry
        if old and old != key and all(p.get("prompt") != old for p in data["portraits"]):
            data["prompts"].pop(old, None)
    original = base / "originals" / (person + "-ink.png")
    if original.exists() and original.read_bytes() != source.read_bytes():  # 前の元の画像も残す
        number = 1
        while original.with_name("%s-ink-%d.png" % (person, number)).exists():
            number += 1
        original.rename(original.with_name("%s-ink-%d.png" % (person, number)))
    shutil.copyfile(source, original)
    picture = base / person / "ink.jpg"
    picture.parent.mkdir(exist_ok=True)
    shrink(original, picture)
    face = source.with_name(person + "-face.jpg")
    crop(picture, given["face"], face)
    make_face(picture, given["face"])
    (base / "index.json").write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print("登録した: %s（%d バイト）\n丸の範囲: %s" % (picture, picture.stat().st_size, face))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("todo")
    sub.add_parser("faces")
    sub.add_parser("facts").add_argument("person")
    p = sub.add_parser("draw")
    p.add_argument("person")
    p.add_argument("text")
    p.add_argument("--edit", type=int)
    p = sub.add_parser("add")
    p.add_argument("person")
    p.add_argument("record")
    p.add_argument("--draft", type=int, required=True)
    p.add_argument("--replace", action="store_true")
    a = parser.parse_args()
    if a.command == "todo":
        todo()
    elif a.command == "faces":
        faces()
    elif a.command == "facts":
        facts(a.person)
    elif a.command == "draw":
        draw(a.person, a.text, a.edit)
    else:
        add(a.person, a.record, a.draft, a.replace)


if __name__ == "__main__":
    sys.exit(main())

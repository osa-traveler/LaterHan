# LaterHan

日本語 | [English](README.en.md) | [中文](README.cn.md)

> **English** — A personal research database built from the *Hou Hanshu* (Book of the Later Han). It traces how people of the Later Han were noticed, recommended, and appointed to office, with every record linked back to its source passage. → [README.en.md](README.en.md)
>
> **中文** — 以《后汉书》为材料的个人研究用数据库，考察东汉人物如何被发现、被举荐而任官，每条记录都能回到所依据的原文。→ [README.cn.md](README.cn.md)

『後漢書』から、人がどんな家に育ち、だれに見いだされ、どの推薦を受けたり断ったりして官に就いたかをたどる、個人研究用のデータベースをつくるプロジェクト。

『後漢書』は、後漢（25〜220 年）の歴史を記した紀伝体の史書。本紀 10 巻と列伝 80 巻は南朝宋の范曄の撰。志 30 巻は西晋の司馬彪『続漢書』のものが後から合わせられた。あわせて 120 巻。

**いまの状態**：第一段階。胡廣（巻44）と李固（巻63）の二人について、履歴を並べ、孝廉の推薦と実際の就任を分けて数え、根拠の原文に戻れる。ほかの人物は、まだ調べていない（[Docs/PLAN.md](Docs/PLAN.md)）。

## 使い方

Python 3.9 以上があれば動く（標準ライブラリだけ。SQLite を使う）。リポジトリの一番上で実行する。

```
python3 -m laterhan init            # build/laterhan.sqlite を作る（作り直すときは --force）
python3 -m laterhan load            # sources/ と data/ から投入する。何度実行しても増えない
python3 -m laterhan people          # 人物の一覧
python3 -m laterhan timeline 胡廣   # 履歴と、出来事ごとの根拠の原文（--brief で原文を省く）
python3 -m laterhan evidence lg-e05 # 出来事ひとつの根拠
python3 -m laterhan stats 孝廉      # 推薦を受けた人の数と、推薦の記録の数を分けて出す
python3 -m unittest discover -s tests -t .
```

- 記録は `data/*.json` に書く。データベースはそこから作り直せる。
- 根拠の引用は、投入のときに底本の文字列と突き合わせる。底本に無い引用、根拠の無い出来事は入らない。
- 記録には確認状態がある（機械抽出 < AI入力 < 人手確認済）。高いものを、低い記録で上書きしない。人が確かめた記録は、`data/` の `review` を「人手確認済」にする。いまの記録はすべて「AI入力」。

## 本文の出どころ

| | |
|---|---|
| 底本 | 欽定四庫全書本『後漢書』（文淵閣。景印文淵閣四庫全書 第253冊の影印） |
| 取ってきた場所 | 維基文庫「後漢書 (四庫全書本)」の巻74・巻93（2026-12-21 取得。版の番号は `sources/wikisource-skqs/manifest.json`） |
| 権利 | 本文と注は著作権が切れている。維基文庫の文字起こしは CC BY-SA 4.0 の条件で使う |
| 注意 | 文字起こしは機械によるもので、維基文庫での段階は「未校对」。句読は無い。字は直していない。巻の番号が通行の本と違う（列伝は 30 多い。通行の巻44＝巻74、巻63＝巻93） |

取り直すときは `python3 tools/fetch_wikisource.py 74 93`（ネットが要る）。

## ドキュメント

| ファイル | 内容 |
|---|---|
| [Docs/PLAN.md](Docs/PLAN.md) | 計画（ねらい、決まったこと、これから決めること） |
| [devlog/](devlog/) | 作業の記録（日ごと） |
| [CLAUDE.md](CLAUDE.md) | 開発の決まりごと（Claude Code が読む） |
| [README.en.md](README.en.md)・[README.cn.md](README.cn.md) | この README のおもな部分の英語訳・中国語訳。日本語が元。直すときは一緒に直す |

## 構成

```
Docs/      計画（Docs/concepts/ は構想の元の文書。手元だけで、git に入れない）
devlog/    作業の記録
sources/   取ってきた底本の文字起こし（直さない）と、その出どころ
data/      人物・根拠・出来事の記録（手で書く。出どころは sources/ の引用）
laterhan/  スキーマ、投入、照会のプログラム
tools/     底本を取ってくる道具
tests/     試験
build/     データベース（作り直せる。git に入れない）
```

## ライセンス

| 対象 | ライセンス |
|---|---|
| プログラム（`laterhan/`・`tools/`・`tests/`） | MIT（[LICENSE](LICENSE)） |
| 記録と文書（`data/`・`Docs/`・`devlog/`・各 README） | CC BY 4.0（[data/LICENSE](data/LICENSE)）。使うときは「LaterHan（osa-traveler）」とこのリポジトリの場所を示す |
| 取ってきた底本（`sources/`） | 対象外。出どころの条件に従う（[sources/README.md](sources/README.md)） |

『後漢書』の本文そのものは著作権が切れているが、現代の校訂・句読・訳注には権利があることがある。収めるものの出どころは、入れる前に確かめる。

## 一時ファイル（容量を空けるとき）

| 場所 | 中身 | 大きさの目安 | 消したあと |
|---|---|---|---|
| `build/` | `sources/` と `data/` から作ったデータベース | 1MB 未満 | `python3 -m laterhan init` と `load` で作り直せる。ネットは要らない |

消し方：`rm -rf build`

### 消さないもの

- 表にないもの全部（`Docs/`・`devlog/`・`sources/`・`data/` など）
- `sources/` は取ってきた底本。git に入っているが、消すと取り直しにネットが要り、維基文庫の側が書き換わっていれば同じ版にならない

## バックアップ（手元にしかないもの）

Mac を移すときやバックアップを取るときに、どれを残し、どれを取り直せばよいか。

### 保存しておくもの（この Mac にしかない）

| 場所 | 中身 | なくしたとき |
|---|---|---|
| まだプッシュしていないコミット、`git stash`、コミットしていない変更 | 作業の途中のもの | 戻らない。バックアップの前にプッシュするか、利用者に確かめる |
| `Docs/concepts/` | 構想の元の文書。git で除外していて、GitHub には無い | 戻らない。`Docs/PLAN.md` に要点はあるが、元の文は残らない |

### リポジトリの外で、あわせて残すもの

| 場所 | 中身 | 備考 |
|---|---|---|
| `~/.claude/projects/<このリポジトリの場所の / を - にした名前>/memory/` | Claude Code のメモ | Mac ごとに別。新しい Mac では CLAUDE.md と `Docs/PLAN.md` を読ませれば作業は続けられる |

### GitHub から取り直せるもの

上の表にないもの全部。`git clone` で戻る。

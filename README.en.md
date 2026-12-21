# LaterHan

[日本語](README.md) | English | [中文](README.cn.md)

A personal research database built from the *Hou Hanshu* (後漢書, Book of the Later Han). It traces what kind of family a person grew up in, who noticed them, which recommendations they received or declined, and how they came to hold office.

The *Hou Hanshu* is the standard history of the Later (Eastern) Han dynasty (25–220 CE), written in annals-and-biographies form. The 10 chapters of annals and 80 chapters of biographies are by Fan Ye (范曄) of the Liu Song dynasty. The 30 chapters of treatises come from the *Xu Hanshu* (續漢書) by Sima Biao (司馬彪) of the Western Jin and were added later. There are 120 chapters in all.

**Current state**: stage one. For Hu Guang (胡廣, chapter 44) and Li Gu (李固, chapter 63, with the attached biography of his son Li Xie 李爕), the database lists their careers to the end of each biography, counts recommendations as *xiaolian* (孝廉) separately from actual appointments, and leads from every record back to the passage it rests on. Points the sources leave undecided, interpretations, and things to look up later are kept as notes, apart from the records taken from the sources. No other person has been surveyed yet. The plan is in [Docs/PLAN.md](Docs/PLAN.md) (Japanese).

The Japanese [README.md](README.md) is the primary version. This page is a translation of its main parts; the notes on temporary files and backups are only in the Japanese version. Program output, records, and the other documents are in Japanese.

## Usage

Python 3.9 or later is enough (standard library only; it uses SQLite). Run the commands from the top of the repository.

```
python3 -m laterhan init            # create build/laterhan.sqlite (--force to recreate)
python3 -m laterhan load            # load from sources/ and data/; running it again adds nothing
python3 -m laterhan people          # list people
python3 -m laterhan timeline 胡廣   # career, with the source passage for each event (--brief omits the passages)
python3 -m laterhan evidence lg-e05 # source passages for one event
python3 -m laterhan mentions 胡廣   # where a person appears, under what name, and why it is taken to be that person
python3 -m laterhan notes 李固      # notes: open questions, interpretations, things to look up (omit the name for all)
python3 -m laterhan notes --kind 調べたいこと --status 未着手
python3 -m laterhan stats 孝廉      # people recommended and recommendation records, counted separately
python3 -m unittest discover -s tests -t .
```

- Records are written in `data/*.json`. The database can be rebuilt from them. Each person's file holds quoted passages (`passages`), events (`events`), relations (`relations`) and notes (`notes`). Notes that span several people are in `data/themes.json`.
- A person who appears in someone else's biography is linked by the same person id. The name as written in the source (「司徒胡廣」, 「廣」) is kept apart from the decision about who it is (certainty and reason). A name is accepted only if it occurs in the quoted passage. An identification can be withdrawn later without rewriting events or quotations.
- A note has a kind (未解決点 open question, 考察 interpretation, 調べたいこと to look up), the question that prompted it, whose view it is, how certain it is, and a status. Notes only point at events and relations; they are never part of the source records or the counts.
- Every quotation is checked against the source text when it is loaded. A quotation that is not in the source, or an event with no source passage, is rejected.
- Each record has a review status: 機械抽出 (machine-extracted) < AI入力 (entered by AI) < 人手確認済 (checked by a person). A record with a higher status is never overwritten by one with a lower status. All records are currently 「AI入力」.

## Source of the text

| | |
|---|---|
| Base text | *Hou Hanshu*, Siku Quanshu edition (文淵閣四庫全書; facsimile, vol. 253) |
| Retrieved from | Chinese Wikisource, 「後漢書 (四庫全書本)」, chapters 74 and 93 (retrieved 2026-12-21; revision ids are in `sources/wikisource-skqs/manifest.json`) |
| Rights | The text and commentary are in the public domain. The Wikisource transcription is used under CC BY-SA 4.0 |
| Caveats | The transcription was made by a bot and is marked "not proofread" on Wikisource. It has no punctuation. No characters have been corrected. Chapter numbers differ from the common edition: biographies are numbered 30 higher, so common chapter 44 is chapter 74 and chapter 63 is chapter 93 |

To fetch the text again: `python3 tools/fetch_wikisource.py 74 93` (needs network access).

## Documents

| File | Contents |
|---|---|
| [Docs/PLAN.md](Docs/PLAN.md) | Plan: aims, decisions made, decisions still open |
| [devlog/](devlog/) | Work log, by day |
| [CLAUDE.md](CLAUDE.md) | Development rules (read by Claude Code) |

## Layout

```
Docs/      plan
devlog/    work log
sources/   transcriptions of the base text as retrieved (never edited), with their provenance
data/      records of people, passages and events (written by hand; quotations come from sources/)
laterhan/  schema, loader and query commands
tools/     script that fetches the base text
tests/     tests
build/     database (rebuildable; not in git)
```

## License

| Covers | License |
|---|---|
| Programs (`laterhan/`, `tools/`, `tests/`) | MIT ([LICENSE](LICENSE)) |
| Records and documents (`data/`, `Docs/`, `devlog/`, READMEs) | CC BY 4.0 ([data/LICENSE](data/LICENSE)). Credit "LaterHan (osa-traveler)" and give the location of this repository |
| Retrieved base text (`sources/`) | Not covered. It follows the terms of its origin ([sources/README.md](sources/README.md)) |

The text of the *Hou Hanshu* itself is in the public domain, but modern collations, punctuation and annotated translations may carry rights. The provenance of anything added here is checked before it goes in.

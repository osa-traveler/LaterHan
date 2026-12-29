# LaterHan

[日本語](README.md) | English | [中文](README.cn.md)

![The viewer's "relations" view, centred on Chen Fan: ties grouped by kind, with the source passage and records on the right](Docs/images/viewer.png)

*The viewer's "relations" view (Chen Fan 陳蕃). The faces are imagined, AI-generated portraits. To open it, see `view` under Usage. The interface is in Japanese.*

A personal research database built from the *Hou Hanshu* (後漢書, Book of the Later Han). It traces what kind of family a person grew up in, who noticed them, which recommendations they received or declined, and how they came to hold office.

The *Hou Hanshu* is the standard history of the Later (Eastern) Han dynasty (25–220 CE), written in annals-and-biographies form. The 10 chapters of annals and 80 chapters of biographies are by Fan Ye (范曄) of the Liu Song dynasty. The 30 chapters of treatises come from the *Xu Hanshu* (續漢書) by Sima Biao (司馬彪) of the Western Jin and were added later. There are 120 chapters in all.

**Current state**: stage two. The biographies of 615 people have been surveyed and their careers entered (606 from the *Hou Hanshu*; Cao Cao, Liu Bei, Sun Quan, Sun Ce, Zhou Yu, Lu Su, Zhuge Liang, Guan Yu and Chen Qun, who have no biography there, from the *Sanguozhi*, all but Cao Cao up to the year 220). This covers, in outline, everyone with a biography in the biographical chapters (11–84 in the common numbering), including the main people of the appended biographies. The emperors of the annals (chapters 1–9) are entered from Guangwu to Xian. The chapters on foreign peoples (85–90) are entered with 40 states and peoples as their subjects (the Xiongnu, the Western Qiang, the states of the Western Regions, Wa and others), and 15 individuals from them, such as Tanshihuai, Himiko and Wang Zhaojun, as people. Not entered: seven princes of whom little more is recorded than their enfeoffment and early death. `people` lists everyone. From the annals (chapters 2–9), the edicts ordering recommendations and the entries on rules of selection have been collected into a chronological list, to which entries from the biographies of Ding Hong (丁鴻, 37) and Huang Qiong (黄瓊, 61) and from the commentary to the Treatise on Officials (百官志, treatise 24) have been added. For the people surveyed, the database lists their careers to the end of each biography, counts recommendations as *xiaolian* (孝廉) separately from actual appointments, and leads from every record back to the passage it rests on. Points the sources leave undecided, interpretations, and things to look up later are kept as notes, apart from the records taken from the sources. A list of era names with Western years lets the career listing show a Western year beside each date, without changing the date as written. For some long biographies only the part on the person himself was read; how far each was read is recorded per person and shown by `stats`. A narrative that follows the people from Emperor Huan to Emperor Xian is in [Docs/road-to-sanguo.md](Docs/road-to-sanguo.md) (Japanese). The plan is in [Docs/PLAN.md](Docs/PLAN.md) (Japanese).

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
python3 -m laterhan stats 孝廉      # people recommended and recommendation records, counted separately; eunuchs, women, emperors and the unnamed old men are listed apart and left out of the denominator; recluses are also counted separately
python3 -m laterhan eras            # era names and Western years (eras 延熹 also shows the passage in the annals)
python3 -m laterhan kinds           # kinds of events, their groups and counts (kinds 謝絶 lists the events of that kind)
python3 -m laterhan edicts          # edicts ordering recommendations and entries on rules of selection, in order of year (edicts 孝廉 filters; --full adds remarks and source passages)
python3 -m laterhan edicts --for 李膺  # set a person's recruitment events beside the edicts of nearby years and the rules then in force
python3 -m laterhan patrons         # who recommended, summoned or put forward whom, listed by the recommending side (patrons 胡廣 for one person)
python3 -m laterhan offices 太尉    # who held an office, in order of year (omit the name for the list of offices)
python3 -m laterhan sangong 太尉    # tenures of the Three Excellencies in order of year (omit the name for all three seats; a person also works; --full adds the passages)
python3 -m laterhan compare 曹操    # the same events as told by the Sanguozhi and the Hou Hanshu, side by side
python3 -m laterhan text 黨錮       # search the full source text and commentary for a word; character variants are matched, and places not yet entered as records are marked 記録：無し
python3 -m laterhan check 曹騰      # checklist for comparing quotations with the facsimile, page by page (a chapter number also works; --done lists those already compared)
python3 -m laterhan view            # open the viewer locally (http://127.0.0.1:8025/; Ctrl+C to stop)
python3 -m laterhan export          # write the viewer to build/site/ as static files
python3 -m unittest discover -s tests -t .
```

- Records are written in `data/*.json`. The database can be rebuilt from them. Each person's file holds quoted passages (`passages`), events (`events`), relations (`relations`) and notes (`notes`). Notes that span several people are in `data/themes.json`.
- A person who appears in someone else's biography is linked by the same person id. The name as written in the source (「司徒胡廣」, 「廣」) is kept apart from the decision about who it is (certainty and reason). A name is accepted only if it occurs in the quoted passage. An identification can be withdrawn later without rewriting events or quotations.
- A note has a kind (未解決点 open question, 考察 interpretation, 調べたいこと to look up), the question that prompted it, whose view it is, how certain it is, and a status. Notes only point at events and relations; they are never part of the source records or the counts.
- Era names and their Western years are in `data/eras.json`. An event keeps its date as written (「延熹二年」, 「九年」, 「質帝崩」); the Western year is looked up from the list when the event is shown, and added in brackets. Where the text omits the era name, a Western year appears only if a reading (era, certainty, reason) has been recorded after checking the annals. Western years are not in the text; their origin is stated in the list. The last months of a year may fall in the following Western year.
- Every quotation is checked against the source text when it is loaded. A quotation that is not in the source, or an event with no source passage, is rejected.
- Each record has a review status: 機械抽出 (machine-extracted) < AI入力 (entered by AI) < 人手確認済 (checked by a person). A record with a higher status is never overwritten by one with a lower status. All records are currently 「AI入力」.

## Source of the text

| | |
|---|---|
| Base text | *Hou Hanshu*, Siku Quanshu edition (文淵閣四庫全書; facsimile, vols. 252–253) |
| Retrieved from | Chinese Wikisource, 「後漢書 (四庫全書本)」, the annals (chapters 1上 to 9), the annals of the empresses (10上, 10下) and chapters 29–33 (treatise on commanderies and kingdoms), 34 (treatise on officials), 39 and 40 (treatise on carriages and dress), and biography chapters 41–114 (all of them; retrieved 2026-12-21 to 23; revision ids are in `sources/wikisource-skqs/manifest.json`) |
| Rights | The text and commentary are in the public domain. The Wikisource transcription is used under CC BY-SA 4.0 |
| Caveats | The transcription was made by a bot and is marked "not proofread" on Wikisource. It has no punctuation. No characters have been corrected. Chapter numbers differ from the common edition: the annals are the same, but biographies are numbered 30 higher, so common chapter 44 is chapter 74, 63 is 93, and so on |

The *Sanguozhi* (Siku Quanshu edition, facsimile vol. 254, with Pei Songzhi's commentary) is used for people without a biography in the *Hou Hanshu*, and to compare the two books where both have one. So far chapter 1 of the Wei section (annals of Cao Cao, retrieved 2026-12-23), chapters 6, 7 and 10 of the same section, chapters 2, 5 and 6 of the Shu section and chapters 1, 2 and 9 of the Wu section (retrieved 2026-12-26; only the biographies of Dong Zhuo, Yuan Shao, Lü Bu and Xun Yu, and those of Liu Bei, Zhuge Liang, Guan Yu, Sun Ce, Sun Quan, Zhou Yu and Lu Su up to 220, are entered) have been taken from Chinese Wikisource 「三國志 (四庫全書本)」, under the same terms and with the same caveats. Revision ids are in `sources/wikisource-skqs-sgz/manifest.json`. To fetch it again: `python3 tools/fetch_wikisource.py 魏1 魏6 魏7 魏10 蜀2 蜀5 蜀6 吳1 吳2 吳9`.

To fetch the *Hou Hanshu* again: `python3 tools/fetch_wikisource.py 1上 1下 2 3 4 5 6 7 8 9 10上 10下 29 30 31 32 33 34 39 40 41 42 43 44 45 46 47 48 49 50 51 52 53 54 55 56 57 58上 58下 59 60上 60下 61 62 63 64 65 66 67 68 69 70上 70下 71 72 73 74 75 76 77 78 79 80 81 82 83 84 85 86 87 88 89 90上 90下 91 92 93 94 95 96 97 98 99 100 101 102 103 104上 104下 105 106 107 108 109上 109下 110上 110下 111 112上 112下 113 114 115 116 117 118 119 120` (needs network access; pages already fetched are not fetched again).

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
portraits/ imagined portraits of people (AI-generated, not historical sources) and how each was made
viewer/    viewer in plain JavaScript, no build step (relations between people; timeline of people; places of origin on a map)
tools/     scripts that fetch the base text and make the imagined portraits and the base map
tests/     tests
build/     database and exported viewer (rebuildable; not in git)
```

## License

| Covers | License |
|---|---|
| Programs (`laterhan/`, `viewer/`, `tools/`, `tests/`) | MIT ([LICENSE](LICENSE)) |
| Records and documents (`data/`, `Docs/`, `devlog/`, READMEs) | CC BY 4.0 ([data/LICENSE](data/LICENSE)). Credit "LaterHan (osa-traveler)" and give the location of this repository. Coordinates in `data/places.json` come from Wikidata (CC0) |
| Base map (`viewer/geo/`) | Natural Earth v5.1.2 (public domain). Coastlines and rivers are modern |
| Portraits (images in `portraits/`, and the faces shown in the screenshot in `Docs/images/`) | AI-generated imagined portraits, not historical sources. CC BY 4.0, to the extent that copyright subsists in them. Say that they are AI-generated and imagined, for example "Imagined portrait (AI-generated): LaterHan (osa-traveler), CC BY 4.0" |
| Retrieved base text (`sources/`) | Not covered. It follows the terms of its origin ([sources/README.md](sources/README.md)) |

The text of the *Hou Hanshu* itself is in the public domain, but modern collations, punctuation and annotated translations may carry rights. The provenance of anything added here is checked before it goes in.

# LaterHan

[日本語](README.md) | [English](README.en.md) | 中文

以《后汉书》为材料的个人研究用数据库：考察一个人出身于怎样的家庭，被谁发现，接受或辞却了哪些察举与征辟，又是经由什么途径任官的。

《后汉书》是记载东汉（25–220 年）历史的纪传体史书。本纪 10 卷、列传 80 卷为南朝宋范晔所撰；志 30 卷出自西晋司马彪的《续汉书》，后来才合入。共 120 卷。

**现状**：第一阶段。目前收录胡广（卷44）与李固（卷63，含附传其子李燮）：列出至传末为止的履历，把被举孝廉与实际就任分开统计，并且每一条记录都能回到所依据的原文。史料上无法确定之处、阅读中的推想、留待以后查证的问题，都作为“笔记”与史料记录分开保存。其他人物尚未调查。计划见 [Docs/PLAN.md](Docs/PLAN.md)（日文）。

日文的 [README.md](README.md) 为正本。本页是其主要部分的译文，关于临时文件与备份的说明只见于日文版。程序的输出、数据记录和其他文档均为日文。

## 用法

只需 Python 3.9 以上（仅用标准库，使用 SQLite）。请在仓库的根目录下执行。

```
python3 -m laterhan init            # 建立 build/laterhan.sqlite（重建时加 --force）
python3 -m laterhan load            # 从 sources/ 和 data/ 导入；重复执行不会产生重复记录
python3 -m laterhan people          # 人物列表
python3 -m laterhan timeline 胡廣   # 履历及各事件所依据的原文（--brief 省略原文）
python3 -m laterhan evidence lg-e05 # 单个事件的依据
python3 -m laterhan mentions 胡廣   # 某人出现在哪些记录、以何称呼出现、为何认定为此人
python3 -m laterhan notes 李固      # 笔记：未解决点、考察、待查事项（不写人名则列出全部）
python3 -m laterhan notes --kind 調べたいこと --status 未着手
python3 -m laterhan stats 孝廉      # 分别统计被举荐的人数与举荐记录的条数
python3 -m unittest discover -s tests -t .
```

- 记录写在 `data/*.json` 中，数据库可以由此重建。每个人物的文件包含引文（`passages`）、事件（`events`）、关系（`relations`）和笔记（`notes`）。涉及多个人物的笔记放在 `data/themes.json`。
- 在他人传中出现的人物，用同一个人物编号关联。史料中的称呼（「司徒胡廣」「廣」）与“认定为谁”（确定程度、理由）分开保存。称呼必须见于所引原文才能导入。认定有误时可以撤销，无需改写事件或引文。
- 笔记有种类（未解決点＝未解决点、考察＝推想、調べたいこと＝待查事项）、引发它的问题、是谁的看法、确定程度和状态。笔记只指向事件与关系，不进入史料记录，也不计入统计。
- 每条引文在导入时都与底本的文字核对。底本中没有的引文、没有依据的事件，都不会导入。
- 每条记录有确认状态：機械抽出（机器抽取）< AI入力（AI 录入）< 人手確認済（人工核对）。状态高的记录不会被状态低的记录覆盖。目前所有记录均为「AI入力」。

## 文本来源

| | |
|---|---|
| 底本 | 钦定四库全书本《后汉书》（文渊阁，景印文渊阁四库全书第253册） |
| 取得处 | 维基文库「後漢書 (四庫全書本)」卷74、卷93（2026-12-21 取得，修订版本号见 `sources/wikisource-skqs/manifest.json`） |
| 权利 | 正文与注已进入公有领域。维基文库的录文按 CC BY-SA 4.0 使用 |
| 注意 | 录文由机器人完成，在维基文库标为「未校对」。没有标点。文字未作任何改动。卷次与通行本不同：列传的卷次多 30，通行本卷44即卷74，卷63即卷93 |

重新取得：`python3 tools/fetch_wikisource.py 74 93`（需要联网）。

## 文档

| 文件 | 内容 |
|---|---|
| [Docs/PLAN.md](Docs/PLAN.md) | 计划（目标、已决定的事项、尚待决定的事项） |
| [devlog/](devlog/) | 工作记录（按日） |
| [CLAUDE.md](CLAUDE.md) | 开发规则（供 Claude Code 阅读） |

## 目录结构

```
Docs/      计划
devlog/    工作记录
sources/   取得的底本录文（不作改动）及其来源
data/      人物、依据、事件的记录（手工编写，引文出自 sources/）
laterhan/  数据库结构、导入与查询程序
tools/     取得底本的脚本
tests/     测试
build/     数据库（可重建，不纳入 git）
```

## 许可

| 对象 | 许可 |
|---|---|
| 程序（`laterhan/`、`tools/`、`tests/`） | MIT（[LICENSE](LICENSE)） |
| 记录与文档（`data/`、`Docs/`、`devlog/`、各 README） | CC BY 4.0（[data/LICENSE](data/LICENSE)）。使用时请注明「LaterHan（osa-traveler）」及本仓库的地址 |
| 取得的底本（`sources/`） | 不在上述许可之内，依其来源的条件（[sources/README.md](sources/README.md)） |

《后汉书》的正文本身已进入公有领域，但现代的校勘、标点、译注可能仍有权利。收入本仓库的材料，都先确认来源。

-- 後漢社会データベースの最小のスキーマ（第一段階）。
-- 人物、出典、根拠、出来事、参加者、関係、官職（出来事の office）を持つ。
-- 記録の確認状態（review）：機械抽出 < AI入力 < 人手確認済。

CREATE TABLE IF NOT EXISTS sources (
    id       TEXT PRIMARY KEY,
    title    TEXT NOT NULL,   -- 書名
    edition  TEXT NOT NULL,   -- 版
    base     TEXT NOT NULL,   -- 底本
    site     TEXT NOT NULL,   -- 取ってきた場所
    url      TEXT NOT NULL,
    license  TEXT NOT NULL,   -- 権利と利用の条件
    note     TEXT
);

-- 取ってきたページと、その版。
CREATE TABLE IF NOT EXISTS source_pages (
    page_title    TEXT PRIMARY KEY,
    source_id     TEXT NOT NULL REFERENCES sources(id),
    revid         INTEGER NOT NULL,
    rev_timestamp TEXT NOT NULL,
    retrieved_at  TEXT NOT NULL,
    proofread     TEXT,          -- 維基文庫での校正の段階
    sha256        TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS persons (
    id     TEXT PRIMARY KEY,     -- 王朝をまたいで変えない番号
    name   TEXT NOT NULL,        -- 底本の表記
    sort   TEXT NOT NULL DEFAULT '人物' CHECK (sort IN ('人物', '国・部族')), -- 国・部族は、伝の主になるので同じ表に置く。人の数には入れない
    note   TEXT,
    review TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS person_names (
    person_id TEXT NOT NULL REFERENCES persons(id) ON DELETE CASCADE,
    name      TEXT NOT NULL,
    kind      TEXT NOT NULL,     -- 字、検索用（新字体）など
    PRIMARY KEY (person_id, name, kind)
);

-- 根拠の一節。quote は底本の文字列そのまま（投入のとき、底本にあることを確かめる）。
CREATE TABLE IF NOT EXISTS passages (
    id           TEXT PRIMARY KEY,
    source_id    TEXT NOT NULL REFERENCES sources(id),
    juan         TEXT NOT NULL,  -- 底本の巻
    juan_common  TEXT,           -- 通行の巻
    biography    TEXT,           -- 伝の見出し
    layer        TEXT NOT NULL CHECK (layer IN ('本文', '注')),
    cited_work   TEXT,           -- 注が引く書（謝承書 など）
    quote        TEXT NOT NULL,
    leaf_from    TEXT NOT NULL,
    leaf_to      TEXT NOT NULL,
    char_offset  INTEGER NOT NULL, -- 巻の本文の何字目か（注は、付く場所）
    page_title   TEXT NOT NULL REFERENCES source_pages(page_title),
    url          TEXT NOT NULL,
    scan_checked INTEGER NOT NULL DEFAULT 0, -- 影印の画像と見比べたか
    review       TEXT NOT NULL
);

-- 出来事。一人に何回でも。推薦・辞退・任命などを別々の行にする。
CREATE TABLE IF NOT EXISTS events (
    id             TEXT PRIMARY KEY,
    person_id      TEXT NOT NULL REFERENCES persons(id),
    seq            INTEGER NOT NULL,  -- 伝の中での順（年代ではない）
    kind           TEXT NOT NULL,     -- 発見、推薦、試験、評価、辞退、任命 など
    category       TEXT,              -- 科目（孝廉、茂才 など）
    office         TEXT,              -- 官名（底本の表記）
    institution    TEXT,
    date_original  TEXT,              -- 原文の時の書き方。西暦に置き換えない
    era_id         TEXT REFERENCES eras(id), -- 時の読み：どの年号か（原文に年号が無ければ、読んだ結果）
    era_year       INTEGER,           -- 時の読み：その年号の何年か。「永和中」のように年が無ければ空
    date_certainty TEXT CHECK (date_certainty IN ('明記', '文脈', '推定')),
    date_reason    TEXT,              -- 原文に年号が無いとき、そう読んだ理由
    layer          TEXT NOT NULL CHECK (layer IN ('本文', '注')),
    count_original TEXT,              -- 原文の回数の書き方（五、再 など）
    count_status   TEXT,              -- 1件 / 件数不定
    certainty      TEXT NOT NULL CHECK (certainty IN ('明記', '文脈', '推定')),
    summary        TEXT NOT NULL,     -- 日本語の要約（原文ではない）
    note           TEXT,
    review         TEXT NOT NULL
);

-- 出来事に関わった人・機関・集団と、その役割。
CREATE TABLE IF NOT EXISTS event_participants (
    event_id   TEXT NOT NULL REFERENCES events(id) ON DELETE CASCADE,
    role       TEXT NOT NULL,         -- 発見者、推薦者、評価者 など
    name       TEXT NOT NULL,         -- 底本の表記
    person_id  TEXT REFERENCES persons(id), -- 機関・集団や、まだ登録していない人のときは空
    party_kind TEXT NOT NULL CHECK (party_kind IN ('人物', '未登録')),
    mention_id TEXT REFERENCES mentions(id), -- この者が、根拠のどこに、どう書かれているか
    PRIMARY KEY (event_id, role, name)
);

-- 登場。根拠の一節に、人がどんな呼び方で出たか（「司徒胡廣」「廣」など）。
-- 呼び方は、その一節の引用の中にあることを投入のときに確かめる。
CREATE TABLE IF NOT EXISTS mentions (
    id         TEXT PRIMARY KEY,     -- 根拠の番号:呼び方
    passage_id TEXT NOT NULL REFERENCES passages(id),
    name       TEXT NOT NULL
);

-- 同定。登場を、どの人物と見なしたか。名前の一致だけで決めない。
-- 誤りと分かったら status を「取り消し」にする。登場・出来事・引用は書き直さない。
CREATE TABLE IF NOT EXISTS identifications (
    mention_id TEXT NOT NULL REFERENCES mentions(id) ON DELETE CASCADE,
    person_id  TEXT NOT NULL REFERENCES persons(id),
    certainty  TEXT NOT NULL CHECK (certainty IN ('明記', '文脈', '推定')),
    reason     TEXT NOT NULL,        -- そう見なした理由
    author     TEXT NOT NULL CHECK (author IN ('利用者', 'AI', '先行研究')),
    status     TEXT NOT NULL CHECK (status IN ('有効', '取り消し')),
    PRIMARY KEY (mention_id, person_id)
);

CREATE TABLE IF NOT EXISTS event_evidence (
    event_id   TEXT NOT NULL REFERENCES events(id) ON DELETE CASCADE,
    passage_id TEXT NOT NULL REFERENCES passages(id),
    PRIMARY KEY (event_id, passage_id)
);

-- 出来事のつながり。分かるときだけ付ける。
--   経路：from が to に進んだ（推薦→試験→任命）
--   応答：from は to への応答（辞退→推薦）
--   異説：from は to の別の伝え（注→本文）
--   同事：from と to は、別の伝が書いた同じ出来事。三國志→後漢書、または三國志のある巻→別の巻。
--         食い違っていてもよい
--   作用：from が to に働いた（妨害・救済→任命）
CREATE TABLE IF NOT EXISTS event_links (
    from_event TEXT NOT NULL REFERENCES events(id) ON DELETE CASCADE,
    to_event   TEXT NOT NULL REFERENCES events(id),
    kind       TEXT NOT NULL CHECK (kind IN ('経路', '応答', '異説', '作用', '同事')),
    certainty  TEXT NOT NULL CHECK (certainty IN ('明記', '文脈', '推定')),
    note       TEXT,
    PRIMARY KEY (from_event, to_event, kind)
);

CREATE TABLE IF NOT EXISTS relations (
    id        TEXT PRIMARY KEY,
    person_id TEXT NOT NULL REFERENCES persons(id),
    kind      TEXT NOT NULL,          -- person から見た other の続柄（父 など）
    other_id  TEXT NOT NULL REFERENCES persons(id),
    layer     TEXT NOT NULL CHECK (layer IN ('本文', '注')),
    note      TEXT,
    review    TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS relation_evidence (
    relation_id TEXT NOT NULL REFERENCES relations(id) ON DELETE CASCADE,
    passage_id  TEXT NOT NULL REFERENCES passages(id),
    PRIMARY KEY (relation_id, passage_id)
);

-- メモ。史料の記録（出来事・関係）とは別に持ち、集計には入れない。
--   未解決点：史料の上で決められないこと
--   考察：読んで考えたこと、質問から分かったこと
--   調べたいこと：あとで読む・確かめる予定
CREATE TABLE IF NOT EXISTS notes (
    id         TEXT PRIMARY KEY,
    seq        INTEGER NOT NULL,
    kind       TEXT NOT NULL CHECK (kind IN ('未解決点', '考察', '調べたいこと')),
    question   TEXT,                  -- きっかけの問い（元の質問のまま）
    title      TEXT NOT NULL,
    detail     TEXT NOT NULL,
    author     TEXT NOT NULL CHECK (author IN ('利用者', 'AI', '先行研究')), -- だれの考えか
    certainty  TEXT CHECK (certainty IN ('明記', '文脈', '推測')),
    status     TEXT NOT NULL CHECK (status IN ('未着手', '調べ中', '済み')),
    next_step  TEXT,                  -- 次に見るもの
    resolution TEXT,                  -- 済みのとき、何で分かったか
    noted_on   TEXT NOT NULL,         -- 書いた日
    review     TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS note_persons (
    note_id   TEXT NOT NULL REFERENCES notes(id) ON DELETE CASCADE,
    person_id TEXT NOT NULL REFERENCES persons(id),
    PRIMARY KEY (note_id, person_id)
);

-- メモが指す出来事・関係・根拠。メモの側から指すだけで、記録の側は変えない。
CREATE TABLE IF NOT EXISTS note_refs (
    note_id  TEXT NOT NULL REFERENCES notes(id) ON DELETE CASCADE,
    ref_kind TEXT NOT NULL CHECK (ref_kind IN ('出来事', '関係', '根拠')),
    ref_id   TEXT NOT NULL,
    PRIMARY KEY (note_id, ref_kind, ref_id)
);

-- 官の一覧（data/offices.json）。標準の官名と分類
CREATE TABLE IF NOT EXISTS offices (
    title TEXT PRIMARY KEY,
    grp   TEXT NOT NULL,
    seq   INTEGER NOT NULL
);

-- 出来事に書かれた官を、一つずつに割ったもの。events.office から作り直す
CREATE TABLE IF NOT EXISTS event_offices (
    event_id TEXT NOT NULL REFERENCES events(id) ON DELETE CASCADE,
    seq      INTEGER NOT NULL,       -- 出来事の中で書かれた順
    written  TEXT NOT NULL,          -- 記録の書き方
    title    TEXT NOT NULL REFERENCES offices(title),
    place    TEXT,                   -- 任地や官の頭の名（潁川、度遼 など）。字体はならしてある
    duty     TEXT,                   -- 守・行・領・參・給事・自称・贈。ふつうの任命なら空
    PRIMARY KEY (event_id, seq)
);

-- 出来事の種類の一覧と分類。events.kind はここに登録した名だけを使う（投入のときに確かめる）。
-- 分類（grp）は見るためのまとまり。集計が頼る名（推薦・辞退・任命）は、種類のほうで持つ。
CREATE TABLE IF NOT EXISTS event_kinds (
    kind TEXT PRIMARY KEY,
    grp  TEXT NOT NULL,     -- 分類（人となり、登用の入口、官歴 など）
    seq  INTEGER NOT NULL,  -- 一覧での順
    note TEXT               -- どういう記事に付けるか
);

-- 人のつながりの分類。関わった者の役割（event_participants.role）と、関係の続柄（relations.kind）を、
-- 見るためのまとまりに分ける。一覧は data/ties.json。役割と続柄の書き方そのものは変えない。
CREATE TABLE IF NOT EXISTS tie_kinds (
    source TEXT NOT NULL CHECK (source IN ('役割', '続柄')),
    name   TEXT NOT NULL,
    grp    TEXT NOT NULL,              -- 分類（血縁・婚姻、登用 など）
    seq    INTEGER NOT NULL,           -- 分類の順
    living INTEGER NOT NULL DEFAULT 1, -- 0：その記録の時に生きていたとは限らない役割（前任、編者 など）
    death  INTEGER NOT NULL DEFAULT 0, -- 1：その記録で死んだと書かれる役割（殺された者 など）
    PRIMARY KEY (source, name)
);

-- 年号の一覧。出来事の「時」を西暦に引き当てるための別表。出来事の原文の書き方は変えない。
-- 西暦は本文からは出ない。start_year・end_year は basis に書いた出どころによる。
-- 根拠（era_evidence）は、本紀の改元・元年の記事。年号があったことと、改元の月日までを支える。
CREATE TABLE IF NOT EXISTS eras (
    id         TEXT PRIMARY KEY,
    seq        INTEGER NOT NULL,      -- 年号の順
    name       TEXT NOT NULL,         -- 底本の表記
    start_year INTEGER NOT NULL,      -- 元年に当たる西暦の年
    end_year   INTEGER NOT NULL,      -- 最後の年に当たる西暦の年
    juan       TEXT,                  -- 改元・元年の記事のある本紀の巻（底本）
    basis      TEXT NOT NULL,         -- 西暦の出どころ
    note       TEXT,
    review     TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS era_names (
    era_id TEXT NOT NULL REFERENCES eras(id) ON DELETE CASCADE,
    name   TEXT NOT NULL,
    kind   TEXT NOT NULL,             -- 通行の表記、底本の別の表記 など
    PRIMARY KEY (era_id, name)
);

CREATE TABLE IF NOT EXISTS era_evidence (
    era_id     TEXT NOT NULL REFERENCES eras(id) ON DELETE CASCADE,
    passage_id TEXT NOT NULL REFERENCES passages(id),
    PRIMARY KEY (era_id, passage_id)
);

-- 三公の在任。本紀の任免の記事から、就任と退任を一組にしたもの（data/sangong.json）。
-- 出来事（events）とは別に持つ。人物として登録していない人もいるので、person_id は空でもよい。
CREATE TABLE IF NOT EXISTS tenures (
    id            TEXT PRIMARY KEY,
    seat          TEXT NOT NULL CHECK (seat IN ('太尉', '司徒', '司空')), -- 三公のどの席か。改称の前もここに寄せる
    seq           INTEGER NOT NULL,   -- 席の中での順（年代の順）
    title         TEXT NOT NULL,      -- そのときの官名（大司馬、大司徒、大司空 など）
    duty          TEXT CHECK (duty IN ('行')), -- 行（代行）。ふつうの任命なら空
    name          TEXT NOT NULL,      -- 底本の表記
    person_id     TEXT REFERENCES persons(id),
    start_era     TEXT NOT NULL REFERENCES eras(id),
    start_year    INTEGER NOT NULL,   -- その年号の何年か
    start_month   TEXT,               -- 原文の書き方（七月、閏月）
    start_day     TEXT,               -- 干支。その記事に付いていると読めるものだけ
    start_passage TEXT NOT NULL REFERENCES passages(id),
    end_era       TEXT NOT NULL REFERENCES eras(id),
    end_year      INTEGER NOT NULL,
    end_month     TEXT,
    end_day       TEXT,
    end_passage   TEXT NOT NULL REFERENCES passages(id),
    end_kind      TEXT NOT NULL CHECK (end_kind IN ('免罷', '死', '転任', '廃官')),
    end_to        TEXT,               -- 転任の先
    note          TEXT,
    review        TEXT NOT NULL,
    CHECK ((end_kind = '転任') = (end_to IS NOT NULL))
);

-- 人物ごと・問いごとの調べの状態。無い行は「未調査」。
CREATE TABLE IF NOT EXISTS surveys (
    person_id TEXT NOT NULL REFERENCES persons(id) ON DELETE CASCADE,
    topic     TEXT NOT NULL,
    status    TEXT NOT NULL CHECK (status IN ('記載あり', '記載なし', '明示的な否定', '該当なし')),
    grp       TEXT,                   -- 集計で分けて出す組（逸民列傳 など）。無ければ「そのほか」
    note      TEXT,
    PRIMARY KEY (person_id, topic)
);

-- 場所（州・郡・県）。字は底本のもの。座標は出どころを決めてから入れる。
CREATE TABLE IF NOT EXISTS places (
    id             TEXT PRIMARY KEY,
    province       TEXT,
    commandery     TEXT NOT NULL,     -- 郡・国。引用に書かれていなければ空の文字列
    county         TEXT NOT NULL,     -- 県。分からなければ空の文字列。推測で埋めない
    province_basis TEXT NOT NULL,     -- 州の分け方の根拠
    lat            REAL,
    lon            REAL,
    coord_source   TEXT,
    coord_date     TEXT,
    coord_basis    TEXT,              -- どの今の場所に当てたかと、その根拠
    precision      TEXT CHECK (precision IN ('県城の跡', '今の県のあたり', '郡のどこか')),
    review         TEXT NOT NULL,
    CHECK (commandery <> '' OR county <> ''),
    CHECK ((lat IS NULL) = (lon IS NULL)),
    CHECK (lat IS NULL OR (coord_source IS NOT NULL AND coord_date IS NOT NULL AND coord_basis IS NOT NULL))
);

-- 本貫（「〜の人」と書かれた籍の土地）。生まれた場所とは限らない。一人に一つ。
CREATE TABLE IF NOT EXISTS origins (
    person_id  TEXT PRIMARY KEY REFERENCES persons(id),
    place_id   TEXT NOT NULL REFERENCES places(id),
    passage_id TEXT NOT NULL REFERENCES passages(id),  -- 地名の書かれている引用
    certainty  TEXT NOT NULL CHECK (certainty IN ('明記', '文脈', '推定')),
    variant    INTEGER NOT NULL DEFAULT 0,  -- 引用と場所の表で字体が違う（note に書く）
    note       TEXT,
    review     TEXT NOT NULL
);

-- 父祖の記事によるとき、たどった人。seq の順。本人の記事によるなら行は無い。
CREATE TABLE IF NOT EXISTS origin_via (
    person_id     TEXT NOT NULL REFERENCES origins(person_id) ON DELETE CASCADE,
    seq           INTEGER NOT NULL,
    via_person_id TEXT NOT NULL REFERENCES persons(id),
    passage_id    TEXT NOT NULL REFERENCES passages(id),  -- 一つ手前の人とのつながりの根拠
    PRIMARY KEY (person_id, seq)
);

-- 調べたが、本貫を置けない人と、そのわけ。
CREATE TABLE IF NOT EXISTS origin_gaps (
    person_id TEXT PRIMARY KEY REFERENCES persons(id),
    reason    TEXT NOT NULL
);

-- 参照する側の索引。無いと、二度目の投入で、行を書き換えるたびに表を端から読む。
CREATE INDEX IF NOT EXISTS ix_source_pages_source ON source_pages (source_id);
CREATE INDEX IF NOT EXISTS ix_passages_page ON passages (page_title);
CREATE INDEX IF NOT EXISTS ix_passages_source ON passages (source_id);
CREATE INDEX IF NOT EXISTS ix_events_era ON events (era_id);
CREATE INDEX IF NOT EXISTS ix_events_person ON events (person_id);
CREATE INDEX IF NOT EXISTS ix_participants_mention ON event_participants (mention_id);
CREATE INDEX IF NOT EXISTS ix_participants_person ON event_participants (person_id);
CREATE INDEX IF NOT EXISTS ix_mentions_passage ON mentions (passage_id);
CREATE INDEX IF NOT EXISTS ix_identifications_person ON identifications (person_id);
CREATE INDEX IF NOT EXISTS ix_event_evidence_passage ON event_evidence (passage_id);
CREATE INDEX IF NOT EXISTS ix_event_links_to ON event_links (to_event);
CREATE INDEX IF NOT EXISTS ix_relations_person ON relations (person_id);
CREATE INDEX IF NOT EXISTS ix_relations_other ON relations (other_id);
CREATE INDEX IF NOT EXISTS ix_relation_evidence_passage ON relation_evidence (passage_id);
CREATE INDEX IF NOT EXISTS ix_note_persons_person ON note_persons (person_id);
CREATE INDEX IF NOT EXISTS ix_era_evidence_passage ON era_evidence (passage_id);
CREATE INDEX IF NOT EXISTS ix_tenures_person ON tenures (person_id);
CREATE INDEX IF NOT EXISTS ix_tenures_start ON tenures (start_passage);
CREATE INDEX IF NOT EXISTS ix_tenures_end ON tenures (end_passage);
CREATE INDEX IF NOT EXISTS ix_origins_passage ON origins (passage_id);
CREATE INDEX IF NOT EXISTS ix_origins_place ON origins (place_id);
CREATE INDEX IF NOT EXISTS ix_origin_via_passage ON origin_via (passage_id);
CREATE INDEX IF NOT EXISTS ix_origin_via_person ON origin_via (via_person_id);

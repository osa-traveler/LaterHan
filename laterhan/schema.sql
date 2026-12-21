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
    person_id  TEXT REFERENCES persons(id), -- 機関・集団や、人物として登録していないときは空
    party_kind TEXT NOT NULL CHECK (party_kind IN ('人物', '人物以外')),
    PRIMARY KEY (event_id, role, name)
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
--   作用：from が to に働いた（妨害・救済→任命）
CREATE TABLE IF NOT EXISTS event_links (
    from_event TEXT NOT NULL REFERENCES events(id) ON DELETE CASCADE,
    to_event   TEXT NOT NULL REFERENCES events(id),
    kind       TEXT NOT NULL CHECK (kind IN ('経路', '応答', '異説', '作用')),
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

-- 人物ごと・問いごとの調べの状態。無い行は「未調査」。
CREATE TABLE IF NOT EXISTS surveys (
    person_id TEXT NOT NULL REFERENCES persons(id) ON DELETE CASCADE,
    topic     TEXT NOT NULL,
    status    TEXT NOT NULL CHECK (status IN ('記載あり', '記載なし', '明示的な否定', '該当なし')),
    note      TEXT,
    PRIMARY KEY (person_id, topic)
);

"""底本の本文と注を、語で通しに探す。

記録（data/）に拾っていない記事も見つけるためのもの。字体の違いは探すときだけならし、
出すのは底本の字のまま。ならしても 1 字は 1 字なので、位置は変わらない。
"""

import json
from pathlib import Path
from typing import Dict, List, Optional

from .wikitext import Volume

# 官名の字体の表（data/offices.json の office_chars）に足す分。左を右にならす。
# 別の字と混ざるもの（后と後、余と餘 など）は入れない。
VARIANTS = (
    "亷廉 窦竇 楽樂 学學 国國 伝傳 竜龍 挙舉 辞辭 実實 寳寶 宝寶 寜寧 帰歸 権權 覇霸 関關 観觀 広廣 栄榮 献獻 斉齊 斎齋 済濟 蔵藏 処處 声聲 変變 "
    "応應 恵惠 戦戰 択擇 拝拜 数數 断斷 旧舊 昼晝 暁曉 来來 検檢 歩步 歴歷 歳歲 残殘 気氣 沢澤 浄淨 渉涉 満滿 潜潛 焼燒 為爲 独獨 発發 県縣 礼禮 "
    "称稱 穏穩 粛肅 経經 続續 総總 縁緣 聴聽 腊臘 芸藝 薬藥 蛮蠻 覚覺 覧覽 訳譯 証證 誉譽 諡謚 豊豐 売賣 賛贊 践踐 転轉 軽輕 辺邊 遅遲 遥遙 郷鄉 "
    "鄕鄉 鉄鐵 銭錢 陥陷 険險 雑雜 霊靈 静靜 頼賴 顔顏 顕顯 飲飮 駅驛 騒騷 験驗 髄髓 黒黑 黙默 亀龜 両兩 乗乘 争爭 仮假 会會 体體 価價 倹儉 児兒 "
    "党黨 剣劍 労勞 効效 励勵 勧勸 区區 参參 叙敘 台臺 号號 呉吳 吴吳 囲圍 図圖 団團 圧壓 塩鹽 壊壞 壮壯 寿壽 奨奬 妬妒 姉姊 嬢孃 宻密 寛寬 寝寢 "
    "対對 専專 将將 尽盡 属屬 岳嶽 嵗歲 巣巢 帯帶 庁廳 廃廢 弁辯 弐貳 弾彈 当當 径徑 悪惡 悩惱 恊協 懐懷 戸戶 戯戲 托託 抜拔 掲揭 揺搖 撃擊 収收 "
    "敎教 斈學 暦曆 枢樞 様樣 横橫 欧歐 殁歿 毎每 渇渴 湿濕 滞滯 瀬瀨 犠犧 状狀 狭狹 猟獵 畳疊 痩瘦 盗盜 研硏 祢禰 禅禪 秘祕 稲稻 窃竊 粋粹 絶絕 "
    "継繼 絵繪 緑綠 縦縱 繊纖 缶罐 聨聯 胆膽 脳腦 臓臟 荘莊 虚虛 虫蟲 装裝 謡謠 譲讓 輙輒 逓遞 醸釀 釈釋 鎮鎭 隠隱 隣鄰 髪髮 鬪鬭 闘鬭 麦麥 黄黃 "
    "歯齒 齢齡 宼寇 冦寇 啓啟 弃棄 凢凡 兾冀 畧略 羣群 峯峰 髠髡 踈疏 疎疏 栁柳 卭邛 乆久 旣既 即卽 産產 揔總 説說 税稅 悦悅 閲閱 鋭銳 脱脫 尚尙 "
    "靑青 淸清 寃冤 遶繞"
)


def fold_table(data_dir: Path) -> dict:
    records = json.loads((Path(data_dir) / "offices.json").read_text(encoding="utf-8"))
    table = dict(records.get("office_chars", {}))
    table.update({p[0]: p[1] for p in VARIANTS.split()})
    for key in table:  # 二つの表をつないだところを、行き着く字までたどる
        seen, char = {key}, table[key]
        while char in table and table[char] not in seen:
            seen.add(char)
            char = table[char]
        table[key] = char
    return str.maketrans(table)


def find_all(text: str, word: str) -> List[int]:
    out, at = [], text.find(word)
    while at != -1:
        out.append(at)
        at = text.find(word, at + 1)
    return out


def search(volumes: Dict[str, Volume], word: str, table: dict, juan: Optional[str] = None) -> List[dict]:
    """語の出るところを、底本の巻の順に返す。注は、本文の付く場所も持つ。"""
    word = word.translate(table)
    hits = []
    for name in sorted(volumes, key=lambda j: (not j[0].isdigit(), len(j.rstrip("上中下")), j)):
        if juan and name != juan:
            continue
        vol = volumes[name]
        for at in find_all(vol.text.translate(table), word):
            leaf, page = vol.leaf_at(at)
            hits.append({"juan": name, "source_id": vol.source_id, "layer": "本文", "text": vol.text, "at": at,
                         "offset": at, "leaf": leaf, "page": page, "biography": vol.heading_at(at)})
        for note in vol.notes:
            for at in find_all(note.text.translate(table), word):
                hits.append({"juan": name, "source_id": vol.source_id, "layer": "注", "text": note.text, "at": at,
                             "offset": note.anchor, "leaf": note.leaf, "page": note.page,
                             "biography": vol.heading_at(max(note.anchor - 1, 0))})
    return hits

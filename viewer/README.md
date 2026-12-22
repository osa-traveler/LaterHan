# ビューワ

データベースを、いろいろな見方で見るための画面。ビルドは要らない（素の JavaScript。外のライブラリも、ネットも使わない）。

```
python3 -m laterhan view      # http://127.0.0.1:8025/ で開く。load し直したら、再読み込みで新しくなる
python3 -m laterhan export    # build/site/ に書き出す
```

`index.html` をじかに開いても動かない（ブラウザが data.json を読ませないため）。

## つくり

| ファイル | 役割 |
|---|---|
| `js/store.js` | 全部のビューが共有する状態（ビュー・人物・相手・年・横の欄の見出し）。URL の `#` にも残る |
| `js/data.js` | `data.json` を番号から引ける表にする |
| `js/yearbar.js` | 下の年の目盛り |
| `js/panel.js` | 横の欄（記録・つながり・この年と、根拠の原文） |
| `js/portrait.js` | 肖像（想像図）。置き方は `portraits/README.md` |
| `js/views/` | ビュー。`index.js` に並べた順に、上の切り替えに出る |

`data.json` は `laterhan/export.py` がデータベースから作る。

## ビューを足す

`js/views/` にファイルを 1 つ書き、`js/views/index.js` に並べる。ほかは触らなくてよい。

```js
export default {
  id: "map",            // URL に出る名
  title: "地図",        // 切り替えに出る名
  create(el, { data, store }) {
    // el の中に画面を作る
    return {
      update(state) {}, // 人物・年などが変わるたびに呼ばれる。state から描く
      destroy() {},     // 省ける。ほかのビューに替わるときに呼ばれる
    };
  },
};
```

- 選んだら `store.set({ person })` や `store.set({ year })` を呼ぶ。ほかの部分は自分で変わる。
- 根拠は横の欄が出す。ビューの中で作らない。
- データに無いことは描かない。年の分からないもの、決められないものは、件数を画面に書く。

// 「この画面について」。出どころと、使うときの条件を出す。肖像の条件は portrait.js も使う。

import { h } from "./dom.js";

export const HOME = "https://osa-traveler.github.io/LaterHan/";
export const REPOSITORY = "https://github.com/osa-traveler/LaterHan";
const CC_BY = "https://creativecommons.org/licenses/by/4.0/deed.ja";
const CC_BY_SA = "https://creativecommons.org/licenses/by-sa/4.0/deed.ja";

const link = (href, text) => h("a", { href }, text);

// 肖像を使うときの条件。著作権があると言い切らない（AI の生成物に認められるかは、国や作り方による）
export const portraitTerms = () => [
  h("p", null, "著作権が認められる範囲で、", link(CC_BY, "CC BY 4.0"), " とする。使うときは、AI が描いた想像図であることと、出どころを添える。"),
  h("p", null, "表示の例：「想像図（AI生成）：LaterHan（osa-traveler）、CC BY 4.0」"),
];

export function openAbout(data) {
  const close = () => dialog.close();
  const dialog = h("dialog", { class: "about-dialog", "aria-label": "この画面について", onclose: () => dialog.remove(),
      onclick: (ev) => { if (ev.target === dialog) close(); } },
    h("div", { class: "sheet" },
      h("h2", null, "この画面について"),
      h("p", null, "『後漢書』に出る人と出来事を、原文の根拠と一緒に見るための画面。"),
      h("h3", null, "記録"),
      h("p", null, "原文から AI が作ったもので、人はまだ確かめていない。誤りがありうるので、根拠の原文に当たって使う。"),
      h("p", null, "条件は ", link(CC_BY, "CC BY 4.0"), "。「LaterHan（osa-traveler）」と、", link(REPOSITORY, "GitHub のリポジトリ"), "の場所を示す。"),
      h("h3", null, "肖像"),
      h("p", null, h("strong", null, "すべて AI が描いた想像図。"), "史料ではなく、当時の肖像でもない。"),
      portraitTerms(),
      h("h3", null, "本文"),
      data.sources.map((s) => h("p", null, `『${s.title}』${s.edition}。`, link(s.url, "維基文庫"), " の文字起こしによる。")),
      h("p", null, "本文と注は著作権が切れている。文字起こしは ", link(CC_BY_SA, "CC BY-SA 4.0"), "。機械による文字起こしで、字は直していない。"),
      h("h3", null, "地図"),
      h("p", null, "海岸線と川は Natural Earth（パブリックドメイン）。今の地形で、後漢のときのものではない。座標はウィキデータ（CC0）。"),
      h("p", { class: "links" }, link(HOME, "LaterHan のトップページ")),
      h("button", { class: "chip toggle", type: "button", onclick: close }, "閉じる")));
  document.body.append(dialog);
  dialog.showModal();
}

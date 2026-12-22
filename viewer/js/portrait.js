// 肖像（想像図）。AI が描いた絵で、史料ではない。どこに出すときも、そう分かるようにする。

import { h, s } from "./dom.js";

export const PORTRAIT_LABEL = "想像図（AI生成）";

// 横の欄に置く絵。押すと、大きな絵と作り方を出す。
export function portraitFigure(data, id) {
  const p = data.portrait(id);
  if (!p) return null;
  const name = data.name(id);
  return h("figure", { class: "portrait" },
    h("button", { type: "button", "aria-label": `${name}の想像図を大きく見る`, onclick: () => openPortrait(data, id) },
      h("img", { src: p.src, alt: `${name}の想像図（${p.style}）` })),
    h("figcaption", null, PORTRAIT_LABEL));
}

export function openPortrait(data, id) {
  const p = data.portrait(id);
  const events = p.relatedEvents.map((e) => data.event(e));
  const close = () => dialog.close();
  const dialog = h("dialog", { class: "portrait-dialog", "aria-label": `${data.name(id)}の想像図`, onclose: () => dialog.remove(),
      onclick: (ev) => { if (ev.target === dialog) close(); } },
    h("div", { class: "sheet" },
      h("img", { src: p.src, alt: `${data.name(id)}の想像図（${p.style}）` }),
      h("div", null,
        h("h2", null, data.name(id)),
        h("p", null, h("strong", null, PORTRAIT_LABEL), "。史料に基づく肖像ではない。"),
        h("h3", null, "想像で補ったところ"), h("p", null, p.imagined),
        h("h3", null, "もとにしたもの"), h("p", null, p.basis),
        events.length > 0 && [
          h("h3", null, "史料にある、姿にかかわる記事"),
          events.map((e) => [h("p", null, `${e.summary}（${e.id}）`),
            e.evidence.map((q) => h("blockquote", { lang: "zh-Hant" }, data.passage(q).quote))]),
          h("p", { class: "meta" }, "この絵が、これらの記事のとおりに描かれているとは限らない。"),
        ],
        h("h3", null, "作り方"), h("p", null, `${p.madeWith}　${p.style}　${p.receivedOn ?? ""}`),
        p.prompt && h("details", null, h("summary", null, "指示文"), h("p", { class: "prompt" }, p.prompt)),
        h("button", { class: "chip", type: "button", onclick: close }, "閉じる"))));
  document.body.append(dialog);
  dialog.showModal();
}

// 吹き出しに添える小さな絵
export const portraitThumb = (data, id) => {
  const p = data.portrait(id);
  return p ? h("div", { class: "thumb" }, h("img", { src: p.src, alt: "" }), h("span", null, PORTRAIT_LABEL)) : null;
};

// 関係図の丸の中に入れる顔。face は [横の中心, 縦の中心, 半径]（README を参照）
let count = 0;
export function portraitCircle(data, id, r) {
  const p = data.portrait(id);
  if (!p) return null;
  const [cx, cy, radius] = p.face;
  const width = r / radius;
  const clip = `face-${count++}`;
  const image = s("image", { href: p.src, width, "clip-path": `url(#${clip})`, preserveAspectRatio: "none", "aria-hidden": "true" });
  const size = new Image();   // 縦横の比は、絵を読んでから決まる
  size.onload = () => {
    const height = (width * size.naturalHeight) / size.naturalWidth;
    image.setAttribute("height", height);
    image.setAttribute("x", -cx * width);
    image.setAttribute("y", -cy * height);
  };
  size.src = p.src;
  return [s("clipPath", { id: clip }, s("circle", { r })), image];
}

// 記録のカードと、根拠の引用。横の欄のほか、記録を並べるビューでも使い回す。

import { h } from "./dom.js";
import { avatar } from "./portrait.js";

export function createRecords({ data, store }) {
  const personButton = (id, text) =>
    h("button", { class: "person", type: "button", onclick: () => store.set({ person: id, tab: "events" }) }, text ?? data.name(id));

  const quote = (id) => {
    const p = data.passage(id);
    const where = `${p.book} ${p.juan.replace(/^([魏蜀吳])/, "$1志 巻").replace(/^(?=\d)/, "巻")}` + (p.common ? `（通行の巻${p.common}）` : "") + (p.leaf ?? "");
    return h("figure", { class: "quote" },
      h("blockquote", { lang: "zh-Hant" }, p.quote),
      h("figcaption", null,
        h("a", { href: p.url, target: "_blank", rel: "noopener", title: "底本のページを開く" }, where),
        p.biography && h("span", { class: "source", lang: "zh-Hant" }, p.biography),
        h("span", { class: "tag" }, p.layer + (p.work ? `・${p.work}` : "")),
        h("span", { class: "tag" + (p.checked ? "" : " unchecked") }, p.checked ? "影印と照合済" : "影印と未照合")));
  };

  const facts = (e) => {
    const rows = [
      ...e.participants.map((p) => [p.role, p.person ? personButton(p.person, p.name) : p.name]),
      e.date && ["原文の時", e.date],
      e.era && ["年の読み", `${e.era}（西暦${e.year === null ? "は決まらない" : e.year + "年"}・${e.dateCertainty}）`],
      e.dateReason && ["そう読むわけ", e.dateReason],
      e.note && ["注記", e.note],
      ["読みの確かさ", e.certainty],
      ["確認", e.review],
      ["記録の番号", e.id],
    ];
    return h("dl", null, rows.filter(Boolean).map(([k, v]) => h("div", null, h("dt", null, k), h("dd", null, v))));
  };

  // 別の書や別の伝が書いた、同じ出来事。書き方の違いを読むために、要約と引用を並べる
  const parallels = (e) => (e.same ?? []).map((id) => {
    const o = data.event(id);
    return h("section", { class: "parallel" },
      h("h4", null, `『${data.passage(o.evidence[0]).book}』${data.passage(o.evidence[0]).biography ?? ""}はこう書く`),
      h("div", null, personButton(o.person), `　${o.kind}　${o.summary}`),
      ...o.evidence.map(quote));
  });

  const eventCard = (e, { showPerson = false, now = false, open = false } = {}) => {
    const body = h("div", { class: "body" });
    const build = () => { if (!body.childNodes.length) body.append(...e.evidence.map(quote), ...parallels(e), facts(e)); };
    const card = h("details", { class: "event" + (now ? " now" : "") + (showPerson ? " with-face" : ""), ontoggle: () => card.open && build() },
      h("summary", null,
        h("span", { class: "when" }, showPerson && avatar(data, e.person, 40), h("span", null, e.year === null ? (e.era ?? "年不明") : `${e.year}年`)),
        h("div", null,
          h("div", { class: "head" },
            showPerson && h("span", { class: "who" }, data.name(e.person)),
            h("b", null, e.kind), e.category && h("span", null, e.category), e.office && h("span", null, e.office),
            e.same && h("span", { class: "tag" }, "ほかの伝にも見える"),
            e.layer === "注" && h("span", { class: "tag" }, "注の伝え")),
          h("div", null, e.summary))),
      body);
    if (open) { build(); card.open = true; }
    return card;
  };

  return { eventCard, quote, personButton };
}

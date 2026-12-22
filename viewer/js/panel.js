// 横の欄。選んでいる人物・つながり・年の記録と、その根拠を出す。どのビューでも同じ。

import { h } from "./dom.js";
import { tieLine } from "./data.js";
import { portraitFigure } from "./portrait.js";

const TABS = [["events", "記録"], ["ties", "つながり"], ["year", "この年"]];

export function createPanel(el, { data, store }) {
  const personButton = (id, text) =>
    h("button", { class: "person", type: "button", onclick: () => store.set({ person: id, tab: "events" }) }, text ?? data.name(id));

  const quote = (id) => {
    const p = data.passage(id);
    const where = [`巻${p.juan}`, p.common && `（通行の巻${p.common}）`, p.biography, p.leaf, p.layer + (p.work ? `・${p.work}` : "")];
    return h("blockquote", { lang: "zh-Hant" }, p.quote,
      h("footer", { lang: "ja" }, where.filter(Boolean).join(" "), "　",
        h("a", { href: p.url, target: "_blank", rel: "noopener" }, "底本のページ"),
        p.checked ? "　影印と照合済" : "　影印と未照合"));
  };

  const eventCard = (e, { showPerson = false, now = false, open = false } = {}) => {
    const body = h("div");
    const build = () => {
      if (body.childNodes.length) return;
      const date = [e.date && `原文の時：${e.date}`, e.era && `${e.era}（西暦${e.year === null ? "は決まらない" : e.year + "年"}・${e.dateCertainty}）`, e.dateReason];
      const parts = e.participants.map((p, i) => [i ? "、" : "", `${p.role}：`, p.person ? personButton(p.person, p.name) : p.name]);
      body.append(
        ...[
          date.some(Boolean) && h("p", { class: "meta" }, date.filter(Boolean).join("　")),
          parts.length > 0 && h("p", { class: "meta" }, parts.flat()),
          e.note && h("p", { class: "meta" }, e.note),
          ...e.evidence.map(quote),
          h("p", { class: "meta" }, `${e.id}　読みの確かさ：${e.certainty}　確認：${e.review}`),
        ].filter(Boolean));
    };
    const card = h("details", { class: "event" + (now ? " now" : ""), ontoggle: () => card.open && build() },
      h("summary", null,
        h("div", { class: "head" },
          h("span", null, e.year === null ? (e.era ?? "年不明") : `${e.year}年`),
          showPerson && h("b", null, data.name(e.person)),
          h("span", null, e.kind + (e.category ? `（${e.category}）` : "")),
          e.office && h("span", null, e.office),
          e.layer === "注" && h("span", null, "［注の伝え］")),
        h("div", null, e.summary)),
      body);
    if (open) { build(); card.open = true; }
    return card;
  };

  const eventsTab = (state) => {
    const own = data.ownEvents(state.person);
    const others = data.appearances(state.person);
    const now = (e) => state.year !== null && e.year === state.year;
    return [
      h("h3", null, `本人の記録（伝の順）${own.length}件`),
      own.length ? own.map((e) => eventCard(e, { now: now(e) })) : h("p", { class: "meta" }, "無い。ほかの人の記録に出るだけ。"),
      h("h3", null, `ほかの人の記録に出る ${others.length}件`),
      others.map((e) => eventCard(e, { showPerson: true, now: now(e) })),
    ];
  };

  const tieItems = (list) => list.map((t) => t.event
    ? [h("p", { class: "meta" }, h("span", { class: "swatch", color: data.color(t.group) }), ` ${t.group}　${tieLine(data, t)}`),
       eventCard(data.event(t.event), { showPerson: true })]
    : [h("p", { class: "meta" }, h("span", { class: "swatch", color: data.color(t.group) }), ` ${t.group}　${tieLine(data, t)}`),
       t.note && h("p", { class: "meta" }, t.note), t.evidence.map(quote)]);

  const tiesTab = (state) => {
    const ties = data.tiesOf(state.person);
    if (state.pair) {
      const list = ties.get(state.pair) ?? [];
      return [
        h("h3", null, `${data.name(state.person)} と ${data.name(state.pair)}（${list.length}件）`),
        h("p", { class: "meta" },
          h("button", { class: "person", type: "button", onclick: () => store.set({ pair: null }) }, "← 相手の一覧"), "　",
          h("button", { class: "person", type: "button", onclick: () => store.set({ person: state.pair, tab: "ties" }) }, `${data.name(state.pair)}を中心にする`)),
        list.length ? tieItems(list) : h("p", { class: "meta" }, "二人をじかに結ぶ記録は無い。"),
      ];
    }
    const rows = [...ties].sort((a, b) => b[1].length - a[1].length);
    return [
      h("h3", null, `つながりのある人 ${rows.length}人（記録の多い順）`),
      rows.map(([id, list]) => h("p", null,
        h("button", { class: "person", type: "button", onclick: () => store.set({ pair: id }) }, data.name(id)),
        h("span", { class: "meta" }, `　${list.length}件　${[...new Set(list.map((t) => t.group))].join("・")}`))),
    ];
  };

  const yearTab = (state) => {
    if (state.year === null) return h("p", { class: "meta" }, "下の目盛りで年を選ぶと、その年の記録が出る。");
    const list = data.eventsIn(state.year);
    const undated = data.events.filter((e) => e.year === null).length;
    return [
      h("h3", null, `${state.year}年の記録 ${list.length}件`),
      list.map((e) => eventCard(e, { showPerson: true })),
      h("p", { class: "meta" }, `年の決まらない記録が、ほかに全体で${undated}件ある。ここに無いことは、何も起きなかったことを意味しない。`),
    ];
  };

  return (state) => {
    const p = data.person(state.person);
    const span = p.span;
    const content = { events: eventsTab, ties: tiesTab, year: yearTab }[state.tab](state);
    el.replaceChildren(...[
      portraitFigure(data, p.id),
      h("h2", null, p.name),
      p.names.length > 0 && h("p", { class: "meta" }, p.names.map((n) => `${n.name}（${n.kind}）`).join("、")),
      h("p", { class: "meta" }, span
        ? `年の分かる記録：${span.first}〜${span.last}年` + (span.death ? `　没年：${span.death.year}年（${span.death.event}）` : "　没年：年の分かる記事が無い")
        : "年の分かる記録が無い"),
      !p.surveyed && h("p", { class: "meta" }, "この人の伝は、まだ調べていない。"),
      p.note && h("p", { class: "meta" }, p.note),
      h("div", { class: "segment", role: "tablist" }, TABS.map(([id, title]) =>
        h("button", { type: "button", role: "tab", "aria-selected": String(state.tab === id), onclick: () => store.set({ tab: id }) }, title))),
      content,
      h("p", { class: "credit" }, data.sources.map((x) =>
        [`底本：${x.title}（${x.edition}）。`, h("a", { href: x.url, target: "_blank", rel: "noopener" }, x.site), `。${x.license}`])),
    ].flat(Infinity).filter(Boolean));
  };
}

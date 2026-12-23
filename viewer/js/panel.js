// 横の欄。選んでいる人物・つながり・年の記録と、その根拠を出す。どのビューでも同じ。

import { h } from "./dom.js";
import { UNGROUPED, placeName, tieLine, tiesUntil } from "./data.js";
import { createRecords } from "./event.js";
import { mark } from "./mark.js";
import { PORTRAIT_LABEL, avatar, portraitFigure } from "./portrait.js";

export function createPanel(el, { data, store, yearMode }) {
  const { eventCard, quote, personButton } = createRecords({ data, store });
  const faceNote = (ids) => ids.some((id) => data.portrait(id)) && h("p", { class: "meta" }, `顔は${PORTRAIT_LABEL}`);

  const eventsTab = (state) => {
    const own = data.ownEvents(state.person);
    const others = data.appearances(state.person);
    const now = (e) => state.year !== null && e.year === state.year;
    return [
      h("h3", null, `本人の記録（伝の順）${own.length}件`),
      own.length ? own.map((e) => eventCard(e, { now: now(e) })) : h("p", { class: "meta" }, "無い。ほかの人の記録に出るだけ。"),
      h("h3", null, `ほかの人の記録に出る ${others.length}件`),
      faceNote(others.map((e) => e.person)),
      others.map((e) => eventCard(e, { showPerson: true, now: now(e) })),
    ];
  };

  // 関係図は「その年まで」なので、一覧も図と同じに絞る。ほかのビューでは絞らない
  const listYear = (state) => (yearMode() === "until" ? state.year : null);
  const partners = (state) => [...data.tiesOf(state.person)]
    .map(([id, all]) => ({ id, list: tiesUntil(all, listYear(state)) }))
    .filter((p) => p.list.length);

  const tiesTab = (state) => {
    if (state.pair) return pairTab(state);
    const all = partners(state);
    const later = data.tiesOf(state.person).size - all.length;
    const byGroup = data.groups.map((g) => [g, all.filter((p) => data.mainGroup(p.list) === g).sort((a, b) => b.list.length - a.list.length)]);
    const plain = byGroup.find(([g]) => g === UNGROUPED)?.[1].length ?? 0;
    return [
      h("p", { class: "meta" },
        listYear(state) === null ? "" : `${state.year}年までの記録（年の分からない記録を含む）。`,
        "一人は、記録のいちばん多い種類に一度だけ出す。数字は記録の数。",
        plain > 0 && `「${UNGROUPED}」だけの${plain}人は、関係図でははじめ隠している。`,
        later > 0 && `この年より後の記録だけの${later}人は、出していない。`),
      !all.length && h("p", null, "つながりの記録が無い。"),
      byGroup.filter(([, list]) => list.length).map(([g, list]) => h("div", { class: "tie-group", "data-group": g },
        h("h3", null, mark(data, g), g),
        h("ul", null, list.map((p) => h("li", null,
          h("button", { class: "person name", type: "button", onclick: () => store.set({ pair: p.id }) }, data.name(p.id)),
          h("span", { class: "count" }, p.list.length)))))),
    ];
  };

  const pairTab = (state) => {
    const { person: a, pair: b } = state;
    const list = data.tiesOf(a).get(b) ?? [];
    const groups = data.groups.map((g) => [g, list.filter((t) => t.group === g)]).filter(([, ts]) => ts.length);
    const face = (id) => h("div", { class: "face" }, avatar(data, id, 64),
      id === b ? h("button", { class: "person name", type: "button", title: `${data.name(b)}を中心にする`, onclick: () => store.set({ person: b, tab: "ties" }) }, data.name(b)) : h("span", { class: "name" }, data.name(a)));
    // 一つの記録に、同じ相手が二つの役割で出ることがある。記録は一度だけ開く
    const records = (ts) => {
      const events = new Map();
      for (const t of ts) if (t.event) events.set(t.event, [...(events.get(t.event) ?? []), t]);
      return [
        ts.filter((t) => !t.event).map((t) => [h("p", null, tieLine(data, t)), t.note && h("p", { class: "meta" }, t.note), t.evidence.map(quote)]),
        [...events].map(([id, same]) => [same.map((t) => h("p", { class: "meta" }, tieLine(data, t))), eventCard(data.event(id), { showPerson: true, open: true })]),
      ];
    };
    return [
      h("p", null, h("button", { class: "person", type: "button", onclick: () => store.set({ pair: null }) }, `‹ 相手の一覧（${partners(state).length}人）`)),
      h("div", { class: "pair" }, face(b),
        h("ul", null, groups.map(([g, ts]) => h("li", null, mark(data, g), h("b", null, g),
          h("div", { class: "meta" }, [...new Set(ts.map((t) => (t.source === "続柄" ? `${data.name(t.a)}の${t.label}` : `${data.name(t.b)}＝${t.label}`)))].join("、"))))),
        face(a)),
      faceNote([a, b]),
      list.length ? h("p", { class: "meta" }, `二人の間の記録　${list.length}件` + (listYear(state) === null ? "" : "（年で絞らず、全部）")) : h("p", null, "二人をじかに結ぶ記録は無い。"),
      groups.map(([g, ts]) => [h("h3", null, mark(data, g), `${g}　${ts.length}件`), records(ts)]),
    ];
  };

  const yearTab = (state) => {
    if (state.year === null) return h("p", { class: "meta" }, "下の目盛りで年を選ぶと、その年の記録が出る。");
    const list = data.eventsIn(state.year);
    const undated = data.events.filter((e) => e.year === null).length;
    return [
      h("h3", { class: "year" }, `${state.year}年の記録　${list.length}件`),
      h("p", { class: "meta" }, data.erasIn(state.year).join("・"), "　この年の、全員の記録。"),
      faceNote(list.map((e) => e.person)),
      list.map((e) => eventCard(e, { showPerson: true })),
      h("p", { class: "meta" }, `年の決まらない記録が、ほかに全体で${undated}件ある。ここに無いことは、何も起きなかったことを意味しない。`),
    ];
  };

  const profile = (p) => h("div", { class: "profile" }, portraitFigure(data, p.id),
    h("div", null,
      h("h2", null, p.name),
      p.names.length > 0 && h("p", { class: "names" }, p.names.map((n) => `${n.name}（${n.kind}）`).join("、")),
      p.note && h("p", null, p.note),
      h("p", { class: "meta" }, "年の分かる記録　", h("b", null, p.span ? (p.span.first === p.span.last ? `${p.span.first}年` : `${p.span.first}〜${p.span.last}年`) : "無い")),
      p.sort !== "人物" && h("p", null, h("span", { class: "tag" }, p.sort)),
      p.sort === "人物" && h("p", { class: "meta" }, "没年　", p.span?.death ? [h("b", null, `${p.span.death.year}年`), `（${p.span.death.event}）`] : "年の分かる記事が無い"),
      p.sort === "人物" && !p.surveyed && h("p", { class: "meta" }, "この人の伝は、まだ調べていない。")));

  // 本貫。生まれた場所とは限らない。父祖の記事によるときは、たどった人を出す
  const originBox = (id) => {
    const o = data.originOf(id);
    if (!o) {
      return h("section", { class: "origin-box none" }, h("p", null, h("span", { class: "label" }, "本貫"), "いまの記録に無い"),
        h("p", { class: "meta" }, data.originGap(id) ?? "まだ記録を作っていない。"));
    }
    const p = data.place(o.place);
    return h("section", { class: "origin-box" },
      h("div", { class: "head" }, h("span", { class: "label" }, "本貫"), h("strong", { lang: "zh-Hant" }, placeName(p)),
        h("span", { class: "tag" + (o.via.length ? " unchecked" : "") }, o.via.length ? "父祖の記事から" : "本人の記事")),
      o.via.length > 0 && h("p", null, `${data.name(id)}の記事だけでは決まらない。`,
        o.via.map((v, i) => [i ? " → " : "たどった人：", personButton(v.person)]), `。下は、${data.name(o.via.at(-1).person)}の伝。`),
      quote(o.passage),
      o.note && h("p", { class: "meta" }, o.note),
      h("details", null, h("summary", null, "地図の位置：" + (p.lat === null ? "座標が無い" : p.precision)),
        o.via.length > 0 && [h("p", { class: "meta" }, "つながりの根拠"), o.via.map((v) => quote(v.evidence))],
        h("dl", null, [["位置の根拠", p.coordBasis], ["座標", p.lat !== null && `北緯${p.lat}度・東経${p.lon}度　${p.coordSource}　${p.coordDate}`],
          ["州の分け方", `${p.province}：${p.provinceBasis}`], ["読みの確かさ", o.certainty], ["確認", o.review]]
          .filter(([, v]) => v).map(([k, v]) => h("div", null, h("dt", null, k), h("dd", null, v))))),
      h("p", { class: "meta" }, "「〜の人」と書かれた本貫。生まれた場所とは限らない。"));
  };

  return (state) => {
    const p = data.person(state.person);
    const pairing = state.tab === "ties" && state.pair;
    const tabs = [["events", "記録"], ["ties", `つながり ${partners(state).length}`], ["year", "この年"]];
    const content = { events: eventsTab, ties: tiesTab, year: yearTab }[state.tab](state);
    el.replaceChildren(...[
      pairing ? h("h2", null, p.name) : [profile(p), p.sort === "人物" && originBox(p.id)],   // 二人の間を見るときは、根拠に場所をゆずる
      h("div", { class: "segment", role: "tablist" }, tabs.map(([id, title]) =>
        h("button", { type: "button", role: "tab", "aria-selected": String(state.tab === id), onclick: () => store.set({ tab: id }) }, title))),
      content,
      h("p", { class: "credit" }, data.sources.map((x) =>
        [`底本：${x.title}（${x.edition}）。`, h("a", { href: x.url, target: "_blank", rel: "noopener" }, x.site), `。${x.license}`])),
    ].flat(Infinity).filter(Boolean));
  };
}

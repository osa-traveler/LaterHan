// 入口。データを読み、共通の部分（年の目盛り・横の欄・人物の検索）と、開いているビューをつなぐ。

import { h, hideTip } from "./dom.js";
import { indexData } from "./data.js";
import { createStore } from "./store.js";
import { createPanel } from "./panel.js";
import { createYearbar } from "./yearbar.js";
import { openAbout } from "./about.js";
import { VIEWS } from "./views/index.js";

const $ = (id) => document.getElementById(id);

async function start() {
  const res = await fetch("data.json");
  if (!res.ok) throw new Error(await res.text());
  const data = indexData(await res.json());

  // はじめは、つながりの記録がいちばん多い人を開く
  const weight = (id) => [...data.tiesOf(id).values()].reduce((n, list) => n + list.length, 0);
  const first = data.persons.reduce((a, b) => (weight(b.id) > weight(a.id) ? b : a)).id;

  const store = createStore(
    { view: VIEWS[0].id, person: first, pair: null, year: null, tab: "events" },
    {
      view: (v) => VIEWS.some((x) => x.id === v),
      person: (v) => Boolean(data.person(v)),
      pair: (v) => Boolean(data.person(v)),
      year: (v) => Number.isInteger(v) && v >= data.firstYear && v <= data.lastYear,
      tab: (v) => ["events", "ties", "year"].includes(v),
    });
  // 年の意味（その年まで／その年に）は、開いているビューが決める
  const app = { data, store, yearMode: () => VIEWS.find((v) => v.id === store.get().view).yearMode ?? "at",
    yearText: () => VIEWS.find((v) => v.id === store.get().view).yearText };

  // ビューの切り替え
  const tabs = new Map(VIEWS.map((v) => [v.id, h("button", { type: "button", role: "tab", onclick: () => store.set({ view: v.id }) }, v.title)]));
  $("tabs").replaceChildren(...tabs.values());
  let current = null, currentId = null;
  const showView = (state) => {
    if (state.view !== currentId) {
      current?.destroy?.();
      hideTip();
      $("view").replaceChildren();
      currentId = state.view;
      current = VIEWS.find((v) => v.id === currentId).create($("view"), app);
      for (const [id, tab] of tabs) tab.setAttribute("aria-selected", String(id === currentId));
    }
    current.update(state);
  };

  // 人物の検索。同じ名の人は、番号を添えて選び分ける
  const labels = new Map();
  const same = new Map();
  for (const p of data.persons) same.set(p.name, (same.get(p.name) ?? 0) + 1);
  for (const p of data.persons) {
    labels.set(same.get(p.name) > 1 ? `${p.name}（${p.id}）` : p.name, p.id);
  }
  for (const p of data.persons) {
    for (const n of p.names) if (n.name !== p.name) labels.set(`${n.name}（${p.name}${same.get(p.name) > 1 ? "・" + p.id : ""}）`, p.id);
  }
  // 別名だけを打っても、当たるのが一人なら選ぶ（「呂布」→ 見出しは「吕布」）
  const aliases = new Map();
  for (const p of data.persons) for (const n of p.names) aliases.set(n.name, (aliases.get(n.name) ?? new Set()).add(p.id));
  const byAlias = (text) => (!same.has(text) && aliases.get(text)?.size === 1 ? [...aliases.get(text)][0] : undefined);
  $("people").replaceChildren(...[...labels.keys()].map((value) => h("option", { value })));
  const pick = (loose) => {
    const text = $("q").value.trim();
    if (!text) return;
    const id = labels.get(text) ?? byAlias(text) ?? (loose ? [...labels].find(([label]) => label.startsWith(text))?.[1] : undefined);
    if (id) { $("q").value = ""; $("q").setCustomValidity(""); store.set({ person: id, tab: "events" }); }
    else if (loose) { $("q").setCustomValidity("この名の人物は無い"); $("q").reportValidity(); }
  };
  $("q").addEventListener("input", () => { $("q").setCustomValidity(""); pick(false); });
  $("search").addEventListener("submit", (ev) => { ev.preventDefault(); pick(true); });

  $("about").addEventListener("click", () => openAbout(data));
  $("about").hidden = false;

  const showPanel = createPanel($("panel"), app);
  const showYear = createYearbar($("yearbar"), app);
  const render = (state, before) => {
    showView(state);
    showYear(state);
    // 横の欄は、出す中身が変わるときだけ作り直す（開いた根拠を閉じない）
    const same = before && ["person", "pair", "tab"].every((k) => before[k] === state[k]);
    if (same && before.year === state.year && before.view === state.view) return;
    if (same && state.pair && state.tab === "ties") return;   // 二人の間の記録は、年で変わらない
    showPanel(state);
    if (!same) $("panel").scrollTop = 0;
  };
  store.subscribe(render);
  render(store.get(), null);
}

start().catch((e) => {
  $("view").replaceChildren(h("p", { class: "empty" }, `開けなかった：${e.message}`));
  console.error(e);
});

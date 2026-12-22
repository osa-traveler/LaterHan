// 下の年の目盛り。棒は、その年に置かれた記録の数。

import { h, s } from "./dom.js";

export function createYearbar(el, { data, store }) {
  const { firstYear, lastYear } = data;
  const n = lastYear - firstYear + 1;
  let most = 1;
  for (let y = firstYear; y <= lastYear; y++) most = Math.max(most, data.eventsIn(y).length);

  const bars = new Map();
  const chart = s("svg", { viewBox: `0 0 ${n} 34`, preserveAspectRatio: "none", "aria-hidden": "true" });
  for (let y = firstYear; y <= lastYear; y++) {
    const count = data.eventsIn(y).length;
    if (!count) continue;
    const height = Math.max(3, (count / most) * 32);
    const bar = s("rect", { class: "bar", x: y - firstYear + 0.15, y: 34 - height, width: 0.7, height });
    bars.set(y, bar);
    chart.append(bar);
  }

  let timer = null;
  const stop = () => { clearInterval(timer); timer = null; play.textContent = "再生"; };
  const go = (year) => store.set({ year: Math.max(firstYear, Math.min(lastYear, year)) });
  const recorded = [...bars.keys()];
  const next = () => recorded.find((y) => y > (store.get().year ?? firstYear - 1));
  const previous = () => recorded.filter((y) => y < (store.get().year ?? lastYear + 1)).pop();

  const range = h("input", { type: "range", min: firstYear, max: lastYear, step: 1, "aria-label": "年", oninput: () => { stop(); go(Number(range.value)); } });
  const play = h("button", { class: "plain", type: "button", onclick: () => {
    if (timer) return stop();
    if (next() === undefined) go(firstYear);
    play.textContent = "止める";
    timer = setInterval(() => { const y = next(); if (y === undefined) stop(); else go(y); }, 1200);
  } }, "再生");
  const step = (find, text, label) => h("button", { class: "plain", type: "button", "aria-label": label, title: label,
    onclick: () => { stop(); const y = find(); if (y !== undefined) go(y); } }, text);
  const all = h("button", { class: "plain", type: "button", onclick: () => { stop(); store.set({ year: null }); } }, "すべての年");
  const title = h("strong");
  const sub = h("span");

  el.replaceChildren(
    h("div", { class: "label" }, title, sub),
    h("div", { class: "track" }, chart, range),
    h("div", { class: "buttons" }, step(previous, "◀", "記録のある前の年"), play, step(next, "▶", "記録のある次の年"), all));

  let marked = null;
  return ({ year }) => {
    marked?.classList.remove("on");
    marked = bars.get(year);
    marked?.classList.add("on");
    all.setAttribute("aria-pressed", String(year === null));
    range.value = year ?? lastYear;
    range.setAttribute("aria-valuetext", year === null ? "すべての年" : `${year}年`);
    title.textContent = year === null ? "すべての年" : `${year}年`;
    sub.textContent = year === null ? `${firstYear}〜${lastYear}年` : `${data.erasIn(year).join("・")}　記録${data.eventsIn(year).length}件`;
  };
}

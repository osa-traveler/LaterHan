// 下の年の目盛り。棒は、その年に置かれた全員の記録の数。選んだ人の記録のある年は濃くする。
//
// 年の意味はビューで違う。「その年まで」（until）なら始めから年までを塗り、「その年に」（at）なら縦の線だけにする。

import { h, s } from "./dom.js";

const PAD = 8, BASE = 40, HIGH = 32;   // PAD は、つまみの半分（style.css の 16px と揃える）

export function createYearbar(el, { data, store, yearMode, yearText }) {
  const { firstYear, lastYear } = data;
  const recorded = [];
  let most = 1;
  for (let y = firstYear; y <= lastYear; y++) {
    const n = data.eventsIn(y).length;
    if (n) recorded.push(y);
    most = Math.max(most, n);
  }

  let timer = null;
  const stop = () => { clearInterval(timer); timer = null; play.textContent = "▶\uFE0E"; play.setAttribute("aria-label", "再生"); play.title = "再生"; };
  const go = (year) => store.set({ year: Math.max(firstYear, Math.min(lastYear, year)) });
  const next = () => recorded.find((y) => y > (store.get().year ?? firstYear - 1));
  const previous = () => recorded.filter((y) => y < (store.get().year ?? lastYear + 1)).pop();

  const play = h("button", { class: "button", type: "button", onclick: () => {
    if (timer) return stop();
    if (next() === undefined) go(firstYear);
    play.textContent = "❚❚"; play.setAttribute("aria-label", "止める"); play.title = "止める";
    timer = setInterval(() => { const y = next(); if (y === undefined) stop(); else go(y); }, 1200);
  } });
  stop();
  const step = (find, text, label) => h("button", { class: "button", type: "button", "aria-label": label, title: label,
    onclick: () => { stop(); const y = find(); if (y !== undefined) go(y); } }, text);
  const all = h("button", { class: "button", type: "button", onclick: () => { stop(); store.set({ year: null }); } }, "すべての年");

  const title = h("strong"), eras = h("span", { class: "eras" }), meaning = h("p", { class: "meaning" });
  const legend = h("div", { class: "legend" });
  const chart = s("svg", { height: BASE + 20, "aria-hidden": "true" });
  const range = h("input", { type: "range", min: firstYear, max: lastYear, step: 1, "aria-label": "年", oninput: () => { stop(); go(Number(range.value)); } });
  const track = h("div", { class: "track" }, chart, range);

  el.replaceChildren(
    h("div", { class: "control" },
      h("div", { class: "now" }, title, eras),
      h("div", { class: "buttons" }, all, step(previous, "‹", "記録のある前の年"), play, step(next, "›", "記録のある次の年")),
      meaning),
    h("div", { class: "scale" }, legend, track));

  let width = 0;
  const draw = ({ year, person }) => {
    width = track.clientWidth;
    if (!width) return;
    const x = (y) => PAD + ((y - firstYear) / (lastYear - firstYear)) * (width - PAD * 2);
    const own = new Set(data.person(person).span?.years);
    const bar = Math.max(2, Math.min(5, (width / (lastYear - firstYear)) * 0.7));
    const ticks = [firstYear, lastYear];
    for (let y = Math.ceil((firstYear + 1) / 25) * 25; y < lastYear; y += width < 500 ? 50 : 25) if (x(y) - x(firstYear) > 34 && x(lastYear) - x(y) > 44) ticks.push(y);
    chart.setAttribute("width", width);
    chart.replaceChildren(
      ...recorded.map((y) => {
        const height = Math.max(5, (data.eventsIn(y).length / most) * HIGH);
        return s("rect", { class: own.has(y) ? "bar own" : "bar", x: x(y) - bar / 2, y: BASE - height, width: bar, height });
      }),
      s("line", { class: "base", x1: PAD, x2: width - PAD, y1: BASE, y2: BASE }),
      ...(year === null ? [] : [
        yearMode() === "until" && s("line", { class: "until", x1: PAD, x2: x(year), y1: BASE + 3, y2: BASE + 3 }),
        s("line", { class: "at", x1: x(year), x2: x(year), y1: 2, y2: BASE }),
      ].filter(Boolean)),
      ...ticks.map((y) => s("text", { x: x(y), y: BASE + 17, "text-anchor": y === firstYear ? "start" : y === lastYear ? "end" : "middle", dx: y === firstYear ? -PAD : y === lastYear ? PAD : 0 }, y === lastYear ? `${y}年` : y)));
  };
  new ResizeObserver(() => { if (track.clientWidth !== width) draw(store.get()); }).observe(track);

  return (state) => {
    const { year, person } = state;
    const until = yearMode() === "until";
    all.setAttribute("aria-pressed", String(year === null));
    el.classList.toggle("no-year", year === null);
    range.value = year ?? lastYear;
    range.setAttribute("aria-valuetext", year === null ? "すべての年" : until ? `${year}年まで` : `${year}年`);
    title.textContent = year === null ? "すべての年" : `${year}年`;
    eras.textContent = year === null ? `${firstYear}〜${lastYear}年` : data.erasIn(year).join("・");
    meaning.replaceChildren(year === null ? "年を選ぶと、" : "", ...(until
      ? ["この年", h("b", null, "までの"), "記録に絞る"]
      : ["この年", h("b", null, "に"), yearText?.() ?? "線がかかる人を見る"]));
    const p = data.person(person);
    legend.replaceChildren(
      h("span", null, "棒＝その年の、全員の記録の数" + (year === null ? "" : `（${year}年は${data.eventsIn(year).length}件）`)),
      h("span", null, p.span ? `濃い棒＝${p.name}の記録がある年` : `${p.name}には、年の分かる記録は無い`));
    draw(state);
  };
}

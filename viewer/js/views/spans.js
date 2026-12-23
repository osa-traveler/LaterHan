// 人の年表。年の分かる記録に出る範囲を、人物ごとの棒で並べる。
// 棒は生涯ではない。生まれた年は出さず、記録の最初と最後（没年が分かれば没年）の間だけを描く。

import { h, s, pressable, tip } from "../dom.js";
import { portraitThumb } from "../portrait.js";

const ROW = 22, LEFT = 96, RIGHT = 20, HEAD = 26;

export default {
  id: "spans",
  title: "人の年表",
  yearMode: "at",
  create(el, { data, store }) {
    const people = data.persons.filter((p) => p.span && p.sort === "人物")
      .sort((a, b) => a.span.first - b.span.first || a.span.last - b.span.last);
    const without = data.persons.filter((p) => p.sort === "人物").length - people.length;
    let only = false, width = 0, shownYear = null;

    const status = h("span", { class: "status" });
    const toggle = h("button", { class: "chip toggle", type: "button", "aria-pressed": "false", onclick: () => {
      only = !only; toggle.setAttribute("aria-pressed", String(only)); draw(store.get());
    } }, "この年にかかる人だけ");
    const box = h("div", { class: "spans" });
    el.replaceChildren(h("div", { class: "toolbar" }, toggle, h("span", null, "棒：記録に出る最初〜最後の年　●：記録のある年　✕：没年"), status), box);

    const draw = (state) => {
      width = box.clientWidth || 800;
      const from = Math.floor(data.firstYear / 10) * 10, to = Math.ceil((data.lastYear + 1) / 10) * 10;
      const x = (y) => LEFT + ((y - from) / (to - from)) * (width - LEFT - RIGHT);
      const covers = (p) => state.year !== null && p.span.first <= state.year && state.year <= p.span.last;
      const inYear = people.filter(covers);
      const rows = only && state.year !== null ? inYear : people;
      const height = rows.length * ROW + 10;
      const decades = [];
      for (let y = from; y <= to; y += width < 600 ? 40 : 20) decades.push(y);
      const lines = (h0) => [
        decades.map((y) => s("line", { class: "grid", x1: x(y), x2: x(y), y1: 0, y2: h0 })),
        state.year !== null && s("line", { class: "now", x1: x(state.year), x2: x(state.year), y1: 0, y2: h0 }),
      ];

      const body = s("svg", { width, height, role: "group", "aria-label": "人物ごとの、記録に出る年の範囲" }, lines(height),
        rows.map((p, i) => {
          const y = i * ROW + ROW / 2 + 4;
          const { first, last, years, death } = p.span;
          const cls = ["row", state.year !== null && (covers(p) ? "in" : "out"), p.id === state.person && "selected"].filter(Boolean).join(" ");
          return s("g", { class: cls, ...pressable(`${p.name} ${first}〜${last}年`, () => store.set({ person: p.id })),
              ...tip(() => [portraitThumb(data, p.id), p.name, `記録に出る年：${first}〜${last}年（${years.length}か年）`, death ? `没年：${death.year}年` : "没年の分かる記事は無い"].filter(Boolean)) },
            s("rect", { class: "bg", x: 0, y: y - ROW / 2, width, height: ROW }),
            s("text", { x: 12, y: y + 4 }, p.name),
            s("line", { class: "bar", x1: x(first), x2: x(last), y1: y, y2: y }),
            years.filter((v) => v !== death?.year).map((v) => s("circle", { class: "tick", cx: x(v), cy: y, r: 3.5 })),
            death && s("path", { class: "death", d: `M${x(death.year) - 4} ${y - 4}l8 8m0 -8l-8 8` }));
        }));
      const axis = s("svg", { class: "axis", width, height: HEAD, "aria-hidden": "true" }, lines(HEAD),
        decades.map((y) => s("text", { x: x(y), y: 16, style: "paint-order:stroke;stroke:var(--bg);stroke-width:5px" }, y)));
      const top = box.scrollTop;
      box.replaceChildren(axis, body);
      box.scrollTop = top;
      // 年を替えて、かかる人が一人も見えていなければ、そこまで送る
      if (state.year !== shownYear && inYear.length) {
        const places = inYear.map((p) => rows.indexOf(p) * ROW);
        if (!places.some((y) => y >= top && y + ROW <= top + box.clientHeight - HEAD)) box.scrollTop = Math.max(0, places[0] - ROW);
      }
      shownYear = state.year;
      status.textContent = (state.year === null
        ? `年の分かる記録に出る${people.length}人。`
        : `${state.year}年に、記録の範囲がかかるのは${inYear.length}人。範囲の外の人も、生きていなかったとは限らない。`)
        + `年の分かる記録が無い${without}人は、出していない。`;
    };

    const observer = new ResizeObserver(() => { if (box.clientWidth !== width) draw(store.get()); });
    observer.observe(box);
    return { update: draw, destroy: () => observer.disconnect() };
  },
};

// 人の関係。選んだ人を中心に、つながりのある人を輪に並べる。輪は分類ごとに固まる。

import { h, s, pressable, tip, hideTip } from "../dom.js";
import { PORTRAIT_LABEL, portraitCircle, portraitThumb } from "../portrait.js";
import { UNGROUPED, tieLine, tiesUntil } from "../data.js";

const CELL = 46, STEP = 40;   // 名前 1 つの幅と、輪を重ねるときの間

export default {
  id: "relations",
  title: "人の関係",
  create(el, { data, store }) {
    const hidden = new Set([UNGROUPED]);
    let depth = 1, view = null, viewKey = "";

    const chips = data.groups.map((g) => {
      const chip = h("button", { class: "chip", type: "button", "aria-pressed": String(!hidden.has(g)), onclick: () => {
        if (!hidden.delete(g)) hidden.add(g);
        chip.setAttribute("aria-pressed", String(!hidden.has(g)));
        draw(store.get());
      } }, h("span", { class: "swatch", color: data.color(g) }), g);
      return chip;
    });
    const deeper = h("button", { class: "chip toggle", type: "button", "aria-pressed": "false", onclick: () => {
      depth = depth === 1 ? 2 : 1; deeper.setAttribute("aria-pressed", String(depth === 2)); draw(store.get());
    } }, "その先の人も");
    const status = h("span", { class: "status" });
    const svg = s("svg", { class: "graph", role: "group", "aria-label": "人の関係の図。同じ中身は、横の欄の「つながり」にもある" });
    el.replaceChildren(h("div", { class: "toolbar" }, chips, deeper, status), svg);

    // 見せるつながりだけにする
    const visible = (id, year) => {
      const out = [];
      for (const [other, all] of data.tiesOf(id)) {
        const list = tiesUntil(all, year).filter((t) => !hidden.has(t.group));
        if (!list.length) continue;
        const count = new Map();
        for (const t of list) count.set(t.group, (count.get(t.group) ?? 0) + 1);
        // 色は、記録の多い分類。同じ数なら、分類の順で先のもの
        const group = data.groups.reduce((best, g) => ((count.get(g) ?? 0) > (count.get(best) ?? 0) ? g : best), list[0].group);
        out.push({ id: other, list, group });
      }
      return out.sort((a, b) => data.groups.indexOf(a.group) - data.groups.indexOf(b.group) || b.list.length - a.list.length);
    };

    const layout = (state) => {
      const near = visible(state.person, state.year);
      const placed = new Set([state.person, ...near.map((n) => n.id)]);
      for (const n of near) {
        n.children = [];
        if (depth < 2) continue;
        for (const c of visible(n.id, state.year)) {
          if (!placed.has(c.id)) { placed.add(c.id); n.children.push(c); }
        }
      }
      // 外の輪は 3 段、内の輪は人数に応じて 1〜3 段にずらして、名前の重なりを避ける
      const weights = near.map((n) => Math.max(1, n.children.length / 3));
      const rows = near.length > 40 ? 3 : near.length > 18 ? 2 : 1;
      const total = weights.reduce((a, b) => a + b, 0) + rows - 1;   // 輪のつなぎ目を空ける
      const r1 = Math.max(130, (total * CELL) / (2 * Math.PI) / rows);
      const r2 = r1 + rows * STEP + 50;
      let at = -Math.PI / 2;
      near.forEach((n, i) => {
        const wide = (weights[i] / total) * 2 * Math.PI;
        const put = (node, angle, r) => { node.x = Math.cos(angle) * r; node.y = Math.sin(angle) * r; };
        put(n, at + wide / 2, r1 + (i % rows) * STEP);
        n.children.forEach((c, j) => put(c, at + ((j + 0.5) / n.children.length) * wide, r2 + (j % 3) * STEP));
        at += wide;
      });
      const far = near.some((n) => n.children.length);
      return { near, radius: far ? r2 + 2 * STEP : r1 + (rows - 1) * STEP };
    };

    const node = (n, cls, action) => {
      const face = cls !== "far" && data.portrait(n.id);   // 絵のある人は、丸を顔にする
      const r = cls === "center" ? (face ? 34 : 9) : cls === "far" ? 4 : face ? 17 : 6;
      return s("g", { class: "node " + cls, color: data.color(n.group), transform: `translate(${n.x} ${n.y})`,
        ...pressable(`${data.name(n.id)} を中心にする`, action),
        ...tip(() => [portraitThumb(data, n.id), data.name(n.id), ...(n.list ?? []).slice(0, 5).map((t) => tieLine(data, t)), (n.list?.length ?? 0) > 5 && `ほか${n.list.length - 5}件`].filter(Boolean)) },
      s("circle", { r }),
      face && portraitCircle(data, n.id, r - 1),
      s("text", { y: r + (cls === "center" ? 19 : 14) }, data.name(n.id)));
    };

    const draw = (state) => {
      hideTip();
      const { near, radius } = layout(state);
      const line = (a, b, attrs) => s("line", { x1: a.x, y1: a.y, x2: b.x, y2: b.y, ...attrs });
      const zero = { x: 0, y: 0 };
      const at = new Map(near.map((n) => [n.id, n]));

      const between = [];   // 輪の上の人どうしのつながり
      for (const n of near) {
        for (const m of visible(n.id, state.year)) if (at.has(m.id) && n.id < m.id) between.push(line(n, at.get(m.id), { class: "faint" }));
      }
      const edges = near.map((n) => {
        const open = () => store.set({ pair: n.id, tab: "ties" });
        const dated = state.year === null || n.list.some((t) => t.year !== null);
        return [
          line(zero, n, { class: "edge" + (dated ? "" : " undated") + (state.pair === n.id ? " pair" : ""), color: data.color(n.group), "stroke-width": Math.min(5, 1 + n.list.length) }),
          line(zero, n, { class: "hit", ...pressable(`${data.name(state.person)}と${data.name(n.id)}のつながりの根拠`, open),
            ...tip(() => [`${data.name(state.person)} と ${data.name(n.id)}：${n.list.length}件`, "押すと根拠が出る"]) }),
        ];
      });
      const center = (id) => () => { if (!moved) store.set({ person: id }); };
      svg.replaceChildren(...[
        between,
        near.map((n) => n.children.map((c) => line(n, c, { class: "faint" }))),
        edges,
        near.map((n) => n.children.map((c) => node(c, "far", center(c.id)))),
        near.map((n) => node(n, "near", center(n.id))),
        node({ id: state.person, x: 0, y: 0 }, "center", () => store.set({ pair: null, tab: "events" })),
      ].flat(Infinity));

      // 人か段が変わったときだけ、全体が入る大きさに戻す
      const key = `${state.person}/${depth}`;
      if (key !== viewKey) { viewKey = key; view = { x: 0, y: 0, r: radius + 50 }; }
      frame();
      const second = near.reduce((sum, n) => sum + n.children.length, 0);
      status.textContent = near.length
        ? `${data.name(state.person)}とつながる${near.length}人${second ? `、その先の${second}人` : ""}。`
          + (state.year === null ? "" : `${state.year}年までの記録。破線は、年の分からない記録だけのつながり。`)
          + "名を押すと中心が移り、線を押すと根拠が出る。"
          + ([state.person, ...near.map((n) => n.id)].some((id) => data.portrait(id)) ? `顔は${PORTRAIT_LABEL}。` : "")
        : `${data.name(state.person)}には、いまの絞り込みで出せるつながりが無い。`;
    };

    // 動かす・拡大する
    const frame = () => svg.setAttribute("viewBox", `${view.x - view.r} ${view.y - view.r} ${view.r * 2} ${view.r * 2}`);
    const unit = () => (view.r * 2) / Math.min(svg.clientWidth, svg.clientHeight);
    let drag = null, moved = false;
    svg.addEventListener("pointerdown", (ev) => { drag = { x: ev.clientX, y: ev.clientY, vx: view.x, vy: view.y }; moved = false; });
    svg.addEventListener("pointermove", (ev) => {
      if (!drag || !ev.buttons) return;
      const dx = ev.clientX - drag.x, dy = ev.clientY - drag.y;
      if (Math.hypot(dx, dy) > 4) moved = true;
      if (moved) { view.x = drag.vx - dx * unit(); view.y = drag.vy - dy * unit(); frame(); }
    });
    svg.addEventListener("click", (ev) => { if (moved) { ev.stopPropagation(); moved = false; } }, true);
    svg.addEventListener("wheel", (ev) => {
      ev.preventDefault();
      view.r = Math.max(80, Math.min(3000, view.r * Math.exp(ev.deltaY * 0.0015)));
      frame();
    }, { passive: false });

    return { update: draw };
  },
};

// 人の関係。選んだ人を中心に、相手を分類ごとの方位に置く。だれを中心にしても同じ方位なので、場所で種類が分かる。

import { h, s, pressable, tip, hideTip } from "../dom.js";
import { mark } from "../mark.js";
import { PORTRAIT_LABEL, portraitCircle, portraitThumb } from "../portrait.js";
import { UNGROUPED, firstChar, tieLine, tiesUntil } from "../data.js";

const ANGLES = [0, 51, 103, 154, 206, 257, 309];   // 分類の順の方位。上が 0 度、右回り
const OTHER = 180;                                 // 「そのほか」の方位
const RX = 360, RY = 250;                          // いちばん内の輪（横長の楕円）
const RING = 0.34;                                 // 輪を一つ外へ出すときの倍率
const R = { center: 60, near: 30, far: 9 };
const TEXT = { center: 24, near: 16, far: 12 };

const rad = (deg) => (deg * Math.PI) / 180;
const onRing = (deg, f) => ({ x: RX * f * Math.sin(rad(deg)), y: -RY * f * Math.cos(rad(deg)) });
const gap = (a, b) => { const d = Math.abs(a - b) % 360; return Math.min(d, 360 - d); };

// 長い名は、省かずに折る。「（」の前を先に切る
const nameLines = (name) => name.split(/(?=（)/).flatMap((part) => {
  const chars = [...part], out = [];
  while (chars.length > 8) out.push(chars.splice(0, 7).join(""));
  return [...out, chars.join("")];
});

export default {
  id: "relations",
  title: "人の関係",
  yearMode: "until",
  create(el, { data, store }) {
    const hidden = new Set([UNGROUPED]);
    let depth = 1, view = null, home = null, viewKey = "";

    const angleOf = (g) => (g === UNGROUPED ? OTHER : ANGLES[data.groups.indexOf(g)] ?? OTHER);
    const chips = data.groups.map((g) => {
      const count = h("span", { class: "count" });
      const chip = h("button", { class: "chip", type: "button", "aria-pressed": String(!hidden.has(g)), onclick: () => {
        if (!hidden.delete(g)) hidden.add(g);
        chip.setAttribute("aria-pressed", String(!hidden.has(g)));
        draw(store.get());
      } }, mark(data, g), g, count);
      return { g, chip, count };
    });
    const deeper = h("button", { class: "button", type: "button", "aria-pressed": "false", onclick: () => {
      depth = depth === 1 ? 2 : 1; deeper.setAttribute("aria-pressed", String(depth === 2)); draw(store.get());
    } }, "その先の人まで広げる");
    const zoom = (label, text, k) => h("button", { class: "button", type: "button", "aria-label": label, onclick: () => scale(k) }, text);
    const trail = h("span", { class: "trail" });
    const status = h("span", { role: "status" });
    const legend = h("p", { class: "legend" });
    const svg = s("svg", { class: "graph", role: "group", "aria-label": "人の関係の図。同じ中身は、横の欄の「つながり」にもある" });
    el.replaceChildren(
      h("div", { class: "toolbar" }, chips.map((c) => c.chip),
        h("div", { class: "row" }, trail, status, h("span", { class: "tools" }, deeper, zoom("図を小さくする", "−", 1.25), zoom("図を大きくする", "＋", 0.8)))),
      svg, legend);

    // 見せるつながりだけにする。順は分類の順、中は記録の多い順
    const visible = (id, year) => {
      const out = [];
      for (const [other, all] of data.tiesOf(id)) {
        const list = tiesUntil(all, year).filter((t) => !hidden.has(t.group));
        if (list.length) out.push({ id: other, list, group: data.mainGroup(list) });
      }
      return out.sort((a, b) => data.groups.indexOf(a.group) - data.groups.indexOf(b.group) || b.list.length - a.list.length);
    };

    const layout = (state) => {
      const near = visible(state.person, state.year);
      const shown = data.groups.filter((g) => !hidden.has(g));
      const sectors = shown.map((g) => {
        const angle = angleOf(g);
        const wide = Math.min(51, ...shown.filter((o) => o !== g).map((o) => gap(angle, angleOf(o))));
        return { g, angle, wide, people: near.filter((n) => n.group === g), outer: 1 };
      });
      for (const sector of sectors) {
        const { angle, wide } = sector;
        const count = sector.people.length;
        const rest = count <= 4 ? [] : [...sector.people];
        // 4 人までは角度を一人ずつ変え、狭ければ内と外へ交互に置く（線が、手前の人の丸に隠れない）
        if (!rest.length) sector.people.forEach((n, i) => {
          const f = i % 2 && wide / count < 20 ? 1 + RING : 1;
          n.angle = angle + ((i + 0.5) / count - 0.5) * wide;
          Object.assign(n, onRing(n.angle, f));
          sector.outer = Math.max(sector.outer, f);
        });
        // 5 人以上は、内の輪から入るだけ並べる。あふれた人は一つ外の輪へ
        for (let f = 1; rest.length; f += RING) {
          const row = rest.splice(0, Math.max(1, Math.floor((wide * f) / 25)));
          row.forEach((n, i) => { n.angle = angle + ((i + 0.5) / row.length - 0.5) * wide; Object.assign(n, onRing(n.angle, f)); });
          sector.outer = f;
        }
      }
      if (depth === 2) {
        const placed = new Set([state.person, ...near.map((n) => n.id)]);
        for (const n of near) {
          n.children = visible(n.id, state.year).filter((c) => !placed.has(c.id));
          for (const c of n.children) placed.add(c.id);
        }
        // その先の人は、分類の扇の外側に、つながる人の順でまとめる
        for (const sector of sectors) {
          const rest = [...sector.people].sort((a, b) => a.angle - b.angle).flatMap((n) => n.children);
          for (let f = sector.outer + 0.42; rest.length; f += 0.17) {
            const row = rest.splice(0, Math.max(1, Math.floor((wide(sector) * f) / 11)));
            row.forEach((c, i) => Object.assign(c, onRing(sector.angle + ((i + 0.5) / row.length - 0.5) * wide(sector), f)));
            sector.outer = f;
          }
        }
      }
      return { near, sectors };
    };
    const wide = (sector) => sector.wide - 3;

    // 名。続柄は小さく添える
    const nameText = (id, cls, kin) => {
      const size = TEXT[cls], lines = nameLines(data.name(id));
      return s("text", { class: "name", y: R[cls] + size + 3 }, lines.map((text, i) =>
        s("tspan", { x: 0, dy: i ? size + 2 : 0 }, text, i === lines.length - 1 && kin && s("tspan", { class: "kin" }, ` ${kin}`))));
    };
    const node = (n, cls, action, kin) => s("g", { class: "node " + cls, transform: `translate(${n.x} ${n.y})`,
        ...pressable(cls === "center" ? `${data.name(n.id)}（中心）の記録を見る` : `${data.name(n.id)} を中心にする`, action),
        ...tip(() => [portraitThumb(data, n.id), data.name(n.id), ...(n.list ?? []).slice(0, 5).map((t) => tieLine(data, t)), (n.list?.length ?? 0) > 5 && `ほか${n.list.length - 5}件`].filter(Boolean)) },
      s("circle", { r: R[cls] }),
      cls !== "far" && (portraitCircle(data, n.id, R[cls] - 1) ?? s("text", { class: "initial", "font-size": R[cls] * 0.8, y: R[cls] * 0.29 }, firstChar(data.name(n.id)))),
      nameText(n.id, cls, kin));

    // 中心と相手の間の線。分類ごとに 1 本を、少しずつずらして並べる
    const edge = (n, state) => {
      const length = Math.hypot(n.x, n.y), ux = n.x / length, uy = n.y / length;
      const groups = data.groups.map((g) => ({ g, list: n.list.filter((t) => t.group === g) })).filter((x) => x.list.length);
      const step = groups.length > 1 ? Math.min(15, 48 / (groups.length - 1)) : 0;
      // 印は、中心の名（下）と相手の名（相手が上にいるとき）を避けたところに置く
      const from = R.center + 14 + 32 * Math.max(0, uy), to = length - R.near - 12 - 24 * Math.max(0, -uy);
      const parts = groups.map(({ g, list }, i) => {
        const o = (i - (groups.length - 1) / 2) * step;
        const at = (d) => ({ x: ux * d - uy * o, y: uy * d + ux * o });
        const a = at(Math.sqrt(R.center ** 2 - o * o)), b = at(length - Math.sqrt(R.near ** 2 - o * o));
        const m = at(from + ((to - from) * (i + 0.5)) / groups.length);
        const undated = state.year !== null && list.every((t) => t.year === null);
        const side = -uy * (o || (n.x < 0 ? uy : -uy)) < 0 ? -1 : 1;
        const line = { x1: a.x, y1: a.y, x2: b.x, y2: b.y };
        return {
          line: s("g", { color: data.color(g) }, s("line", { class: "edge" + (undated ? " undated" : ""), "stroke-width": Math.min(3, list.length) * 2, ...line }), s("line", { class: "hit", ...line })),
          mark: s("g", { class: "gmark", color: data.color(g), transform: `translate(${m.x} ${m.y})` },
            s("rect", { x: -11, y: -11, width: 22, height: 22, rx: 4 }), s("text", { y: 4.5 }, data.mark(g)),
            list.length > 1 && s("text", { class: "number", x: side * 20, y: 5 }, list.length)),
        };
      });
      return s("g", { class: "tie" + (state.pair === n.id ? " chosen" : ""),
        ...pressable(`${data.name(state.person)}と${data.name(n.id)}のつながりの根拠。${groups.map((x) => `${x.g}${x.list.length}件`).join("、")}`, () => { if (!moved) store.set({ pair: n.id, tab: "ties" }); }),
        ...tip(() => [`${data.name(state.person)} と ${data.name(n.id)}`, ...groups.map((x) => `${x.g}　${x.list.length}件`), "押すと根拠が出る"]) },
        parts.map((p) => p.line), parts.map((p) => p.mark));
    };

    // 相手どうしの線。中心の丸を横切るときは、外へ曲げる
    const faint = (a, b) => {
      const dx = b.x - a.x, dy = b.y - a.y;
      const t = Math.max(0, Math.min(1, -(a.x * dx + a.y * dy) / (dx * dx + dy * dy || 1)));
      const px = a.x + dx * t, py = a.y + dy * t, d = Math.hypot(px, py), clear = R.center + 45;
      let d2 = `L${b.x} ${b.y}`;
      if (d < R.center + 12) {
        const [nx, ny] = d > 1 ? [px / d, py / d] : [-dy / Math.hypot(dx, dy), dx / Math.hypot(dx, dy)];
        d2 = `Q${(a.x + b.x) / 2 + nx * 2 * (clear - d)} ${(a.y + b.y) / 2 + ny * 2 * (clear - d)} ${b.x} ${b.y}`;
      }
      return s("path", { class: "faint", d: `M${a.x} ${a.y}${d2}` });
    };

    const draw = (state) => {
      hideTip();
      const { near, sectors } = layout(state);
      const at = new Map(near.map((n) => [n.id, n]));
      const center = { id: state.person, x: 0, y: 0 };
      const go = (id) => () => { if (!moved) store.set({ person: id }); };
      const kin = (n) => [...new Set(n.list.filter((t) => t.source === "続柄" && t.a === state.person).map((t) => t.label))].join("・");

      const between = [];
      for (const n of near) for (const m of visible(n.id, state.year)) if (at.has(m.id) && n.id < m.id) between.push(faint(n, at.get(m.id)));
      const outer = Math.max(1, ...sectors.map((x) => x.outer));
      const labels = sectors.map(({ g, angle, people, outer: f }) => {
        const p = onRing(angle, f), down = -Math.cos(rad(angle)), out = Math.sin(rad(angle));
        return s("text", { class: "sector" + (people.length ? "" : " none"), color: data.color(g), x: p.x + out * 72, y: p.y + (down > 0 ? 82 * down : 52 * down) + 5 },
          people.length ? g : `${g}　いない`);
      });
      const borders = sectors.length > 1 ? sectors.map((x, i) => {
        const next = sectors.map((o) => o.angle).sort((a, b) => a - b).find((a) => a > x.angle) ?? Math.min(...sectors.map((o) => o.angle)) + 360;
        const mid = (x.angle + next) / 2, a = onRing(mid, 0.42), b = onRing(mid, outer + 0.18);
        return s("line", { class: "border", x1: a.x, y1: a.y, x2: b.x, y2: b.y });
      }) : [];

      svg.classList.toggle("has-pair", at.has(state.pair));
      svg.replaceChildren(...[
        borders, between,
        near.map((n) => (n.children ?? []).map((c) => s("path", { class: "faint", d: `M${n.x} ${n.y}L${c.x} ${c.y}` }))),
        labels,
        near.map((n) => edge(n, state)),
        near.map((n) => (n.children ?? []).map((c) => node(c, "far", go(c.id)))),
        near.map((n) => node(n, "near", go(n.id), kin(n))),
        node(center, "center", () => store.set({ pair: null, tab: "events" })),
      ].flat(Infinity));

      // 動かしていなければ、いつも全体が入る大きさにする。人か段が替わったら、動かしたぶんを戻す
      const key = `${state.person}/${depth}`;
      const kept = key === viewKey && view !== home;
      viewKey = key;
      if (!kept) { home = view = fit(); }
      frame();

      // 件数と言葉
      const all = [...data.tiesOf(state.person).values()].flatMap((list) => tiesUntil(list, state.year));
      for (const { g, count } of chips) count.textContent = `${all.filter((t) => t.group === g).length}${hidden.has(g) ? " 非表示" : ""}`;
      const path = store.trail();
      trail.replaceChildren(...(path.length < 2 ? [] : ["たどった道　", ...path.flatMap((id, i) => [i ? " › " : "",
        id === state.person ? h("strong", null, data.name(id)) : h("button", { class: "person", type: "button", onclick: () => store.set({ person: id }) }, data.name(id))])]));
      const second = near.reduce((sum, n) => sum + (n.children?.length ?? 0), 0);
      const until = state.year === null ? "" : `${state.year}年まで（年の分からない記録を含む）　`;
      const total = data.tiesOf(state.person).size;
      status.textContent = near.length
        ? `${until}相手${near.length}人・つながりの記録${near.reduce((sum, n) => sum + n.list.length, 0)}件${second ? `・その先の${second}人` : ""}`
        : total ? `${until}いまの絞り込みで出せるつながりが無い。全部では${total}人とつながる。` : `${data.name(state.person)}には、ほかの人とのつながりの記録が無い。`;
      legend.replaceChildren(...[
        [state.person, ...near.map((n) => n.id)].some((id) => data.portrait(id)) && h("strong", null, `顔は${PORTRAIT_LABEL}。無い人は名の一字`),
        "方位＝つながりの種類", "太さ・数字＝記録の数。親しさではない",
        state.year !== null && "破線＝年の分からない記録だけ", "灰色＝相手どうし", "名を押すと中心が移り、線を押すと根拠が出る",
      ].filter(Boolean).map((x) => h("span", null, x)));
    };

    // 全体が入る枠。小さな図を、もとの大きさより広げない
    const fit = () => {
      const box = svg.getBBox(), pad = 14;
      const w = Math.max(box.width + pad * 2, svg.clientWidth), hh = Math.max(box.height + pad * 2, svg.clientHeight);
      return { x: box.x + box.width / 2, y: box.y + box.height / 2, w, h: hh };
    };
    const frame = () => svg.setAttribute("viewBox", `${view.x - view.w / 2} ${view.y - view.h / 2} ${view.w} ${view.h}`);
    const scale = (k) => {
      const w = Math.max(200, Math.min(9000, view.w * k));
      view = { ...view, w, h: (view.h * w) / view.w };
      frame();
    };
    const unit = () => Math.max(view.w / svg.clientWidth, view.h / svg.clientHeight);
    let drag = null, moved = false;
    svg.addEventListener("pointerdown", (ev) => { drag = { x: ev.clientX, y: ev.clientY, vx: view.x, vy: view.y }; moved = false; });
    svg.addEventListener("pointermove", (ev) => {
      if (!drag || !ev.buttons) return;
      const dx = ev.clientX - drag.x, dy = ev.clientY - drag.y;
      if (Math.hypot(dx, dy) > 4) moved = true;
      if (moved) { view = { ...view, x: drag.vx - dx * unit(), y: drag.vy - dy * unit() }; frame(); }
    });
    svg.addEventListener("click", (ev) => { if (moved) { ev.stopPropagation(); moved = false; } }, true);
    svg.addEventListener("wheel", (ev) => { ev.preventDefault(); scale(Math.exp(ev.deltaY * 0.0015)); }, { passive: false });

    return { update: draw };
  },
};

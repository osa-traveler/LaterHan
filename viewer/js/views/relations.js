// 人の関係。選んだ人を中心に、相手を分類ごとの方位に置く。だれを中心にしても同じ方位なので、場所で種類が分かる。
// 一つの方位に 5 人以上いれば枠に束ねる。相手が 3 人以下の人は、図を低くして、下に本人の記録を並べる。

import { h, s, pressable, tip, hideTip } from "../dom.js";
import { createRecords } from "../event.js";
import { mark } from "../mark.js";
import { PORTRAIT_LABEL, portraitCircle, portraitThumb } from "../portrait.js";
import { UNGROUPED, firstChar, tieLine, tiesUntil } from "../data.js";

const ANGLES = [0, 51, 103, 154, 206, 257, 309];   // 分類の順の方位。上が 0 度、右回り
const OTHER = 180;                                 // 「そのほか」の方位
const RX = 360, RY = 250;                          // いちばん内の輪（横長の楕円）
const RING = 0.34;                                 // 輪を一つ外へ出すときの倍率
const R = { center: 60, near: 30, box: 23, far: 9 };
const TEXT = { center: 24, near: 16, box: 14, far: 12 };
const MANY = 5, FEW = 3;                           // 枠に束ねる人数、図を低くする人数
const CELL = { w: 84, h: 72, dx: 13 };             // 枠の中の一人ぶん。丸は、左に置く印のぶん右へ寄せる

const rad = (deg) => (deg * Math.PI) / 180;
const onRing = (deg, f) => ({ x: RX * f * Math.sin(rad(deg)), y: -RY * f * Math.cos(rad(deg)) });
const gap = (a, b) => { const d = Math.abs(a - b) % 360; return Math.min(d, 360 - d); };

// 長い名は、省かずに折る。「（」の前を先に切る
const nameLines = (name, max = 8) => name.split(/(?=（)/).flatMap((part) => {
  const chars = [...part], out = [];
  while (chars.length > max) out.push(chars.splice(0, max - 1).join(""));
  return [...out, chars.join("")];
});
const LINE = { center: 8, near: 8, box: 6, far: 6 };   // 一行の字数

// 四角どうし、四角と線の重なり
const PAD = 14;
const rect = (x, y, w, hh) => ({ x0: x - w / 2, y0: y - hh / 2, x1: x + w / 2, y1: y + hh / 2 });
const meets = (a, b) => a.x0 < b.x1 + PAD && b.x0 < a.x1 + PAD && a.y0 < b.y1 + PAD && b.y0 < a.y1 + PAD;
const crosses = (r, a, b) => {
  for (let i = 0; i <= 40; i++) {
    const x = a.x + ((b.x - a.x) * i) / 40, y = a.y + ((b.y - a.y) * i) / 40;
    if (x > r.x0 - 8 && x < r.x1 + 8 && y > r.y0 - 8 && y < r.y1 + 8) return true;
  }
  return false;
};
// 中心から四角へ引く線が、四角のふちに当たるところ
const edgeOf = (r, from) => {
  const x = (r.x0 + r.x1) / 2, y = (r.y0 + r.y1) / 2, dx = from.x - x, dy = from.y - y;
  const k = Math.min(1, (r.x1 - r.x0) / 2 / Math.abs(dx || 1e-9), (r.y1 - r.y0) / 2 / Math.abs(dy || 1e-9));
  return { x: x + dx * k, y: y + dy * k };
};
const columns = (n) => Math.ceil(Math.sqrt(n * 1.4));
const ZERO = { x: 0, y: 0 };

export default {
  id: "relations",
  title: "人の関係",
  yearMode: "until",
  create(el, { data, store }) {
    const { eventCard } = createRecords({ data, store });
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
    const records = h("div", { class: "records", hidden: true });
    let cards = [], cardsOf = null;
    el.replaceChildren(
      h("div", { class: "toolbar" }, chips.map((c) => c.chip),
        h("div", { class: "row" }, trail, status, h("span", { class: "tools" }, deeper, zoom("図を小さくする", "−", 1.25), zoom("図を大きくする", "＋", 0.8)))),
      svg, records, legend);

    // 見せるつながりだけにする。順は分類の順、中は記録の多い順
    const visible = (id, year) => {
      const out = [];
      for (const [other, all] of data.tiesOf(id)) {
        const list = tiesUntil(all, year).filter((t) => !hidden.has(t.group));
        if (list.length) out.push({ id: other, list, group: data.mainGroup(list) });
      }
      return out.sort((a, b) => data.groups.indexOf(a.group) - data.groups.indexOf(b.group) || b.list.length - a.list.length);
    };

    const layout = (state, low) => {
      const near = visible(state.person, state.year);
      const shown = data.groups.filter((g) => !hidden.has(g));
      const sectors = shown.map((g) => {
        const angle = angleOf(g);
        const wide = Math.min(51, ...shown.filter((o) => o !== g).map((o) => gap(angle, angleOf(o))));
        return { g, angle, wide, people: near.filter((n) => n.group === g), outer: 1 };
      });
      if (low) return placeLow(near, sectors);

      const boxed = sectors.filter((x) => x.people.length >= MANY);
      // 4 人までは角度を一人ずつ変え、狭ければ内と外へ交互に置く（線が、手前の人の丸に隠れない）
      for (const sector of sectors) {
        const { angle, wide, people } = sector;
        if (boxed.includes(sector)) continue;
        people.forEach((n, i) => {
          const f = i % 2 && wide / people.length < 20 ? 1 + RING : 1;
          n.angle = angle + ((i + 0.5) / people.length - 0.5) * wide;
          Object.assign(n, onRing(n.angle, f));
          sector.outer = Math.max(sector.outer, f);
        });
        const p = onRing(angle, sector.outer), down = -Math.cos(rad(angle)), out = Math.sin(rad(angle));
        sector.label = { x: p.x + out * 72, y: p.y + (down > 0 ? 82 : 52) * down + 5 };
      }

      // もう置いたもの。枠は、これに当たらないところまで外へずらす
      const single = near.filter((n) => n.x !== undefined);
      const taken = [rect(0, 18, 150, 170), ...single.map((n) => rect(n.x, n.y + 14, 92, 96)),
        ...sectors.filter((x) => x.label).map((x) => rect(x.label.x, x.label.y - 5, x.people.length ? 70 : 110, 18))];
      const lines = single.map((n) => [ZERO, n]);
      const inside = (o, p) => p.x > o.x0 && p.x < o.x1 && p.y > o.y0 && p.y < o.y1;
      const find = (angle, w, hh, start, from, under) => {
        for (let f = start; f < 30; f += 0.05) {
          for (const turn of [0, 5, -5, 10, -10, 15, -15, 20, -20, 28, -28, 36, -36]) {
            const c = onRing(angle + turn, f), r = rect(c.x, c.y, w, hh), link = [from, edgeOf(r, from)];
            if (taken.some((o) => meets(r, o)) || lines.some(([a, b]) => crosses(r, a, b))) continue;
            // 線が、中心と出どころのほかの四角を横切るところは避ける
            if (!under && taken.some((o, k) => k > 0 && !inside(o, from) && crosses(o, ...link))) continue;
            return { ...r, link, f, angle: angle + turn };
          }
        }
        return null;
      };
      // 避けると遠くなりすぎるときは、線がほかの枠の下をくぐってもよいことにする
      const put = (...args) => {
        const loose = find(...args, true), strict = find(...args, false);
        const r = strict && strict.f < loose.f + 1 ? strict : loose;
        taken.push({ x0: r.x0, y0: r.y0, x1: r.x1, y1: r.y1 });
        lines.push(r.link);
        return r;
      };

      // 大きい枠から順に、中心の近くへ置く
      for (const sector of [...boxed].sort((a, b) => b.people.length - a.people.length)) {
        const { people } = sector, cols = columns(people.length), rows = [];
        for (let i = 0; i < people.length; i += cols) rows.push(people.slice(i, i + cols));
        const heights = rows.map((row) => CELL.h + (Math.max(...row.map((n) => nameLines(data.name(n.id), LINE.box).length)) - 1) * 16);
        const HEAD = 24;   // 枠の上の「登用　17人」
        const b = put(sector.angle, cols * CELL.w + 14, heights.reduce((x, y) => x + y, 0) + 16 + HEAD, 0.7, ZERO);
        b.y0 += HEAD;
        b.link = [ZERO, edgeOf(b, ZERO)];
        let y = b.y0 + 10;
        rows.forEach((row, j) => {
          row.forEach((n, i) => Object.assign(n, { box: b, x: b.x0 + 7 + (i + 0.5) * CELL.w + CELL.dx, y: y + R.box }));
          y += heights[j];
        });
        sector.box = b;
      }

      // その先の人は、つながる人（枠なら枠）ごとに、外側へまとめる
      const clusters = [];
      if (depth === 2) {
        const placed = new Set([state.person, ...near.map((n) => n.id)]);
        for (const n of near) {
          n.children = visible(n.id, state.year).filter((c) => !placed.has(c.id));
          for (const c of n.children) { placed.add(c.id); c.parent = n; }
        }
        const sources = [
          ...single.map((n) => ({ from: n, angle: n.angle, f: 1.2, children: n.children, text: `${data.name(n.id)}の先` })),
          ...sectors.filter((x) => x.box).map((x) => ({ from: { x: (x.box.x0 + x.box.x1) / 2, y: (x.box.y0 + x.box.y1) / 2 }, box: x.box, angle: x.box.angle, f: x.box.f, children: x.people.flatMap((n) => n.children), text: `${x.g}の${x.people.length}人の先` })),
        ].filter((x) => x.children.length);
        for (const { from, box, angle, f, children, text } of sources) {
          const cols = Math.max(2, columns(children.length)), W = 66;
          const rows = [];
          for (let i = 0; i < children.length; i += cols) rows.push(children.slice(i, i + cols));
          const heights = rows.map((row) => 40 + 14 * (Math.max(...row.map((c) => nameLines(data.name(c.id), LINE.far).length)) - 1));
          const r = put(angle, cols * W + 8, heights.reduce((x, y) => x + y, 0) + 28, f, from);
          let y = r.y0 + 34;
          rows.forEach((row, j) => {
            row.forEach((c, i) => Object.assign(c, { x: r.x0 + 4 + (i + 0.5) * W, y }));
            y += heights[j];
          });
          clusters.push({ ...r, link: [box ? edgeOf(box, r.link[1]) : from, r.link[1]], children, text: `${text}　${children.length}人` });
        }
      }
      return { near, sectors, clusters, boxed: boxed.length > 0 };
    };

    // 相手が少ないときの低い図。方位の右半分の分類は右、左半分は左に置く
    const placeLow = (near, sectors) => {
      for (const side of [1, -1]) {
        const people = near.filter((n) => (angleOf(n.group) <= 180 ? 1 : -1) === side);
        people.forEach((n, i) => Object.assign(n, { x: side * (270 + (i % 2) * 150), y: (i - (people.length - 1) / 2) * 74 }));
        for (const n of people) n.label = { x: n.x + side * 76, y: n.y + 5 };
      }
      return { near, sectors, clusters: [], boxed: false };
    };

    // 名。続柄は小さく添える
    const nameText = (id, cls, kin) => {
      const size = TEXT[cls], lines = nameLines(data.name(id), LINE[cls]);
      return s("text", { class: "name", y: R[cls] + size + 3 }, lines.map((text, i) =>
        s("tspan", { x: 0, dy: i ? size + 2 : 0 }, text, i === lines.length - 1 && kin && s("tspan", { class: "kin" }, ` ${kin}`))));
    };
    const node = (n, cls, action, kin) => s("g", { class: "node " + cls, transform: `translate(${n.x} ${n.y})`, "data-id": n.id,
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

    // 枠の中の一人。丸を押すと中心が移り、左の印を押すと根拠が出る
    const boxNode = (n, state, go, kin) => {
      const groups = data.groups.filter((g) => n.list.some((t) => t.group === g));
      const cols = Math.ceil(groups.length / 3), size = 16;
      const undated = state.year !== null && n.list.every((t) => t.year === null);
      const count = (g) => n.list.filter((t) => t.group === g).length;
      const face = node(n, "box", go, kin);
      face.classList.toggle("undated", undated);
      face.style.setProperty("--c", data.color(n.group));
      const width = Math.max(24, cols * size + 6);
      return [face, s("g", { class: "badges" + (state.pair === n.id ? " chosen" : ""), transform: `translate(${n.x - R.box - 1} ${n.y})`,
          ...pressable(`${data.name(state.person)}と${data.name(n.id)}のつながりの根拠。${groups.map((g) => `${g}${count(g)}件`).join("、")}`, () => { if (!moved) store.set({ pair: n.id, tab: "ties" }); }),
          ...tip(() => [`${data.name(state.person)} と ${data.name(n.id)}`, ...groups.map((g) => `${g}　${count(g)}件`), "押すと根拠が出る"]) },
        s("rect", { class: "press", x: -width, y: -28, width, height: 56 }),
        groups.map((g, i) => {
          const inCol = Math.min(3, groups.length - Math.floor(i / 3) * 3);
          return s("g", { class: "gmark", color: data.color(g), transform: `translate(${-size / 2 - Math.floor(i / 3) * size} ${((i % 3) - (inCol - 1) / 2) * (size + 1)})` },
            s("rect", { x: -7.5, y: -7.5, width: 15, height: 15, rx: 3 }), s("text", { y: 4 }, data.mark(g)));
        }))];
    };

    // 枠と、中心からの二重線
    const boxLink = ({ g, people, box }, state) => {
      const [, end] = box.link, length = Math.hypot(end.x, end.y), ux = end.x / length, uy = end.y / length;
      const line = (o, cls) => s("line", { class: cls, x1: ux * R.center - uy * o, y1: uy * R.center + ux * o, x2: end.x - uy * o, y2: end.y + ux * o });
      const mid = (R.center + length) / 2;
      return s("g", { color: data.color(g), class: "tie" + (people.some((n) => n.id === state.pair) ? " chosen" : ""),
            ...pressable(`${g}の${people.length}人の一覧を横の欄に出す`, () => { if (!moved) store.set({ pair: null, tab: "ties" }); }),
            ...tip(() => [`${g}　${people.length}人を束ねた線`, "根拠は、枠の中の一人ずつの印から開く", "押すと、横の欄に一覧が出る"]) },
        line(2.5, "edge double"), line(-2.5, "edge double"), line(0, "hit"),
        length > R.center + 30 && s("g", { class: "gmark", transform: `translate(${ux * mid} ${uy * mid})` }, s("rect", { x: -11, y: -11, width: 22, height: 22, rx: 4 }), s("text", { y: 4.5 }, data.mark(g))));
    };
    const boxFrame = ({ g, people, box }) => s("g", { color: data.color(g) },
      s("rect", { class: "box-frame", x: box.x0, y: box.y0, width: box.x1 - box.x0, height: box.y1 - box.y0, rx: 8 }),
      s("text", { class: "sector start", x: box.x0 + 2, y: box.y0 - 8 }, `${g}　${people.length}人`));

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
      // 絞り込みや年で減っただけのときは、形を変えない
      const low = depth === 1 && data.tiesOf(state.person).size <= FEW;
      svg.classList.toggle("low", low);
      records.hidden = !low;
      if (low) showRecords(state);
      const { near, sectors, clusters, boxed } = layout(state, low);
      const at = new Map(near.map((n) => [n.id, n]));
      const center = { id: state.person, x: 0, y: 0 };
      const go = (id) => () => { if (!moved) store.set({ person: id }); };
      const kin = (n) => [...new Set(n.list.filter((t) => t.source === "続柄" && t.a === state.person).map((t) => t.label))].join("・");

      // 相手どうしの線。枠の中の人にかかる線は、込み入るので、触れたときだけ出す
      const between = [], quiet = [];
      for (const n of near) {
        for (const m of visible(n.id, state.year)) {
          const other = at.get(m.id);
          if (!other || n.id > m.id) continue;
          if (n.box || other.box) quiet.push({ ids: [n.id, m.id], el: s("path", { class: "faint quiet", d: `M${n.x} ${n.y}L${other.x} ${other.y}` }) });
          else between.push(faint(n, other));
        }
      }
      for (const { children } of clusters) for (const c of children) quiet.push({ ids: [c.id, c.parent.id], el: s("path", { class: "faint quiet", d: `M${c.x} ${c.y}L${c.parent.x} ${c.parent.y}` }) });

      const labels = low
        ? near.map((n) => s("text", { class: `sector ${n.x > 0 ? "start" : "end"}`, color: data.color(n.group), x: n.x + Math.sign(n.x) * 46, y: n.y + 5 }, n.group))
        : sectors.filter((x) => x.label).map(({ g, people, label }) =>
          s("text", { class: "sector" + (people.length ? "" : " none"), color: data.color(g), ...label }, people.length ? g : `${g}　いない`));
      const outer = Math.max(1, ...sectors.map((x) => x.outer));
      const order = sectors.map((x) => x.angle).sort((a, b) => a - b);
      const borders = low || boxed || clusters.length || order.length < 2 ? [] : order.map((angle, i) => {
        const mid = (angle + (order[i + 1] ?? order[0] + 360)) / 2, a = onRing(mid, 0.42), b = onRing(mid, outer + 0.18);
        return s("line", { class: "border", x1: a.x, y1: a.y, x2: b.x, y2: b.y });
      });

      svg.classList.toggle("has-pair", at.has(state.pair));
      svg.replaceChildren(...[
        borders, between,
        clusters.map((c) => [
          s("line", { class: "faint", x1: c.link[0].x, y1: c.link[0].y, x2: c.link[1].x, y2: c.link[1].y }),
          s("rect", { class: "cluster", x: c.x0, y: c.y0, width: c.x1 - c.x0, height: c.y1 - c.y0, rx: 8 }),
          s("text", { class: "cluster-name", x: c.x0 + 8, y: c.y0 + 16 }, c.text)]),
        labels,
        sectors.filter((x) => x.box).map((x) => boxLink(x, state)),
        sectors.filter((x) => x.box).map(boxFrame),
        near.filter((n) => !n.box).map((n) => edge(n, state)),
        quiet.map((q) => q.el),
        clusters.map((c) => c.children.map((n) => node(n, "far", go(n.id)))),
        near.map((n) => (n.box ? boxNode(n, state, go(n.id), kin(n)) : node(n, "near", go(n.id), kin(n)))),
        node(center, "center", () => store.set({ pair: null, tab: "events" })),
      ].flat(Infinity));
      for (const el of svg.querySelectorAll(".node")) {
        const mine = quiet.filter((q) => q.ids.includes(el.dataset.id));
        const show = (on) => () => mine.forEach((q) => q.el.classList.toggle("show", on));
        if (!mine.length) continue;
        for (const type of ["pointerenter", "focus"]) el.addEventListener(type, show(true));
        for (const type of ["pointerleave", "blur"]) el.addEventListener(type, show(false));
      }

      // 動かしていなければ、いつも全体が入る大きさにする。人か段が替わったら、動かしたぶんを戻す
      const key = `${state.person}/${depth}/${low}`;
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
        !low && "方位＝つながりの種類", boxed && `二重線＝${MANY}人以上を束ねた線。根拠は、丸の左の印から開く`, "太さ・数字＝記録の数。親しさではない",
        state.year !== null && "破線の線・丸＝年の分からない記録だけ", quiet.length ? `灰色＝相手どうし。枠にかかる${quiet.length}本は、丸に触れると出る` : !low && "灰色＝相手どうし", low && `相手が${FEW}人以下のときは、図を低くして記録を並べる`, "名を押すと中心が移り、線を押すと根拠が出る",
      ].filter(Boolean).map((x) => h("span", null, x)));
    };

    // 本人の記録。人が替わったときだけ作り直す（開いた根拠を閉じない）
    const showRecords = (state) => {
      if (cardsOf !== state.person) {
        cardsOf = state.person;
        const own = data.ownEvents(state.person), others = data.appearances(state.person);
        cards = (own.length ? own : others).map((e) => ({ e, card: eventCard(e, { showPerson: !own.length }) }));
        records.replaceChildren(
          h("h3", null, own.length ? `本人の記録　${own.length}件` : `本人の記録は無い。ほかの人の記録に出る ${others.length}件`, h("small", null, own.length ? "伝の順。押すと原文が開く" : "押すと原文が開く")),
          ...cards.map((c) => c.card));
        records.scrollTop = 0;
      }
      for (const { e, card } of cards) card.classList.toggle("now", state.year !== null && e.year === state.year);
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

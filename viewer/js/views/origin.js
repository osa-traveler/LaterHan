// 出身。人物の本貫（「〜の人」と書かれた籍の土地）を地図に置く。全土では州ごと、寄ると県ごとに吹き出しを出す。
// 生まれた場所とは限らない。県の分からない人に、寄った図で点を打たない。位置は、いまの県のあたりまでのものが多い。

import { h, s, pressable, tip, hideTip } from "../dom.js";
import { PORTRAIT_LABEL, avatar, portraitCircle } from "../portrait.js";
import { firstChar, placeName } from "../data.js";
import { arrange, rect, edgeOf } from "./layout.js";

const KX = 0.83;                       // 経度に掛ける（北緯 34 度あたりで合う正距円筒）
const at = (lon, lat) => ({ x: lon * KX, y: -lat });
const CELL = 50, FACE = 19, BOX_H = 86, TAG_H = 24;
const NEAR = 1.8;                      // 全土の何倍まで寄ったら、県ごとにするか
const MAX = 16;
// 州の並びと、全土の図での吹き出しの場所（横・縦の割合）。海の上と、西の空いた所
const PROVINCES = {
  司隷: [0.42, 0.2], 豫州: [0.7, 0.72], 冀州: [0.6, 0.07], 兗州: [0.915, 0.36], 徐州: [0.915, 0.51], 青州: [0.915, 0.207], 荊州: [0.47, 0.74],
  揚州: [0.88, 0.87], 益州: [0.2, 0.62], 涼州: [0.13, 0.34], 并州: [0.41, 0.07], 幽州: [0.8, 0.07],
};
// 狭い画面での、州の札の場所
const PHONE = {
  司隷: [0.42, 0.29], 豫州: [0.7, 0.56], 冀州: [0.63, 0.17], 兗州: [0.89, 0.33], 徐州: [0.89, 0.45], 青州: [0.89, 0.2], 荊州: [0.48, 0.66],
  揚州: [0.86, 0.66], 益州: [0.2, 0.56], 涼州: [0.14, 0.26], 并州: [0.36, 0.07], 幽州: [0.7, 0.06],
};
const narrow = matchMedia("(max-width: 820px)");
const textWidth = (text, size = 13) => [...text].reduce((n, c) => n + (c.charCodeAt(0) < 256 ? size * 0.6 : size), 0);

let base = null;   // 下絵。一度だけ読む

export default {
  id: "origin",
  title: "出身",
  yearMode: "at",
  yearText: "記録のある人を濃くする",
  create(el, { data, store }) {
    el.classList.add("origin-view");
    const weight = new Map(data.persons.map((p) => [p.id, data.ownEvents(p.id).length + data.appearances(p.id).length]));
    const spots = data.places.filter((p) => p.lat !== null && data.originsAt(p.id).length)
      .map((p) => ({ ...p, ...at(p.lon, p.lat), people: [...data.originsAt(p.id)].sort((a, b) => weight.get(b) - weight.get(a) || (a < b ? -1 : 1)) }))
      .sort((a, b) => Object.keys(PROVINCES).indexOf(a.province) - Object.keys(PROVINCES).indexOf(b.province) || (a.id < b.id ? -1 : 1));
    const spotOf = new Map(spots.flatMap((p) => p.people.map((id) => [id, p])));
    const missing = data.persons.filter((p) => !spotOf.has(p.id) && (data.originOf(p.id) || data.originGap(p.id)));
    const waiting = data.persons.filter((p) => p.surveyed && !data.originOf(p.id) && !data.originGap(p.id));   // 書かれていないのではなく、まだ入れていない
    const provinces = Object.keys(PROVINCES).map((name) => {
      const list = spots.filter((p) => p.province === name);
      return { id: name, name, spots: list, people: list.flatMap((p) => p.people).sort((a, b) => weight.get(b) - weight.get(a) || (a < b ? -1 : 1)) };
    }).filter((p) => p.people.length);

    let cam = null, area = null, level = null, listing = false, open = null, size = { w: 0, h: 0 }, faces = new Map(), shown = "", timer = 0;

    // ---- 枠 ----
    const crumbs = h("span"), count = h("span");
    const byProvince = h("button", { class: "button", type: "button", onclick: () => { listing = false; whole(); } }, "州ごと");
    const byCounty = h("button", { class: "button", type: "button", onclick: () => { listing = false; level = "county"; draw(); } }, "県ごと");
    const listButton = h("button", { class: "link", type: "button", onclick: () => { listing = !listing; draw(); } }, "一覧");
    const note = h("p", { class: "legend" });
    const map = h("div", { class: "map" });
    const list = h("div", { class: "places", hidden: true });
    el.replaceChildren(
      h("div", { class: "toolbar" }, crumbs, byProvince, byCounty,
        h("span", { class: "tools" }, count, listButton,
          h("button", { class: "button", type: "button", "aria-label": "縮める", onclick: () => zoom(1 / 1.5) }, "−"),
          h("button", { class: "button", type: "button", "aria-label": "広げる", onclick: () => zoom(1.5) }, "＋"))),
      map, list, note);

    // ---- 範囲 ----
    const home = () => {
      const [x0, y0, x1, y1] = base.box, a = at(x0, y1), b = at(x1, y0);
      const fit = size.w / (b.x - a.x), tall = size.h / (b.y - a.y);
      return { x: (a.x + b.x) / 2, y: -32.4, k: narrow.matches ? fit : Math.max(fit, tall), a, b };
    };
    const settle = () => {   // 下絵の外へ出ない
      const f = home(), half = { x: size.w / 2 / cam.k, y: size.h / 2 / cam.k };
      cam.k = Math.min(f.k * MAX, Math.max(f.k, cam.k));
      const keep = (v, lo, hi) => (lo > hi ? (lo + hi) / 2 : Math.min(hi, Math.max(lo, v)));
      cam.x = keep(cam.x, f.a.x + half.x, f.b.x - half.x);
      cam.y = keep(cam.y, f.a.y + half.y, f.b.y - half.y);
    };
    const px = (p) => ({ x: (p.x - cam.x) * cam.k + size.w / 2, y: (p.y - cam.y) * cam.k + size.h / 2 });
    const closeUp = () => cam.k > home().k * NEAR;
    const mode = () => level ?? (closeUp() ? "county" : "province");
    const whole = () => { const f = home(); cam = { x: f.x, y: f.y, k: f.k }; area = level = open = null; draw(); };
    const fitTo = (name) => {
      const list = provinces.find((p) => p.name === name).spots, xs = list.map((p) => p.x), ys = list.map((p) => p.y);
      const w = Math.max(...xs) - Math.min(...xs), hh = Math.max(...ys) - Math.min(...ys), pad = 190;
      cam = { x: (Math.max(...xs) + Math.min(...xs)) / 2, y: (Math.max(...ys) + Math.min(...ys)) / 2,
        k: Math.max(home().k * NEAR * 1.05, Math.min((size.w - pad) / Math.max(w, 0.5), (size.h - pad) / Math.max(hh, 0.5))) };
      area = name; level = open = null; draw();
    };
    const zoom = (f, x = size.w / 2, y = size.h / 2) => {
      const before = mode();
      const wx = (x - size.w / 2) / cam.k + cam.x, wy = (y - size.h / 2) / cam.k + cam.y;
      cam.k = Math.min(home().k * MAX, Math.max(home().k, cam.k * f));
      cam.x = wx - (x - size.w / 2) / cam.k; cam.y = wy - (y - size.h / 2) / cam.k;
      level = open = null;
      if (!closeUp()) area = null;
      if (before !== mode()) hideTip();
      draw();
    };

    // ---- 人の並び ----
    const inYear = (id, year) => year === null || Boolean(data.person(id).span?.years.includes(year));
    const ranked = (people, state) => [...people].sort((a, b) =>
      (b === state.person) - (a === state.person) || inYear(b, state.year) - inYear(a, state.year) || people.indexOf(a) - people.indexOf(b));
    const pick = (id) => store.set({ person: id, tab: "events" });

    const face = (id, state) => {
      let f = faces.get(id);
      if (!f) {
        const kin = data.originOf(id).via.length > 0;
        f = s("g", { ...pressable(data.name(id) + (kin ? "（本貫は父祖の記事から）" : ""), (ev) => { ev.stopPropagation(); pick(id); }) },
          s("rect", { class: "press", x: -CELL / 2, y: -FACE - 3, width: CELL, height: 60, rx: 5 }),
          s("circle", { class: "ring", r: FACE + 1 }),
          portraitCircle(data, id, FACE - 0.5) ?? s("text", { class: "initial", y: 6.5 }, firstChar(data.name(id))),
          s("text", { class: "label", y: FACE + 15, "font-size": 13 }));
        const name = data.name(id), label = f.querySelector(".label");
        label.textContent = name;
        const w = textWidth(name);
        if (w > CELL + 2) label.setAttribute("textLength", CELL + 2);   // 長い名は、省かずに詰める
        if (w > CELL + 2) label.setAttribute("lengthAdjust", "spacingAndGlyphs");
        faces.set(id, f);
      }
      f.setAttribute("class", ["face", data.originOf(id).via.length && "kin", id === state.person && "selected", !inYear(id, state.year) && "out"].filter(Boolean).join(" "));
      return f;
    };

    const peopleList = (people, state) => h("ul", { class: "people" }, people.map((id) => h("li", { class: inYear(id, state.year) ? "" : "out" },
      h("button", { type: "button", class: "person name" + (data.originOf(id)?.via.length ? " kin" : ""), "aria-current": String(id === state.person), onclick: () => pick(id) },
        avatar(data, id, 28), data.name(id)))));

    // ---- 吹き出し ----
    // 県ごと：顔は 4 人まで。5 人以上は 3 人と「ほか n 人」
    const countyBox = (p, state) => {
      const show = p.people.length > 4 ? 3 : p.people.length, more = p.people.length - show;
      const head = placeName(p) + (more ? ` ほか${more}人` : "");
      return { w: Math.max(show * CELL + 14, textWidth(head) + 22), h: BOX_H, show, more };
    };
    const title = (x, y, parts) => s("text", { class: "title", x, y }, parts.map(([text, cls]) => s("tspan", { class: cls }, text)));
    const openCard = (what) => { open = open?.key === what.key ? null : what; draw(); };

    const bubble = (b, state) => {
      const { box, item } = b, on = item.people.includes(state.person);
      const out = state.year !== null && !item.people.some((id) => inYear(id, state.year));
      const g = s("g", { class: ["bubble", on && "selected", out && "out"].filter(Boolean).join(" "), role: "group", "aria-label": item.label });
      g.append(s("rect", { class: "frame", x: box.x0, y: box.y0, width: box.x1 - box.x0, height: box.y1 - box.y0, rx: 7 }));
      const press = (label, x, w, action) => s("rect", { class: "press", x, y: box.y0 + 1, width: w, height: TAG_H - 2, rx: 5, ...pressable(label, (ev) => { ev.stopPropagation(); action(); }) });
      const card = () => openCard({ key: item.id, title: item.name ?? item.label, people: item.people, x: box.x1 + 8, y: box.y0 });
      g.append(title(box.x0 + 9, box.y0 + 17, item.tag ? item.tagText : item.head(state)));
      const all = item.people.length > (item.tag ? 0 : item.show);
      if (item.zoom) g.append(press(`${item.name}へ寄る`, box.x0 + 1, 40, item.zoom));
      if (all) {
        const x = item.zoom ? box.x0 + 44 : box.x0 + 1;
        g.append(press(`${item.label}の${item.people.length}人を開く`, x, box.x1 - x - 1, card));
      }
      if (!item.tag) {
        const list = ranked(item.people, state).slice(0, item.show), step = Math.min(CELL + 14, (box.x1 - box.x0 - 14) / list.length);
        list.forEach((id, i) => {
          const f = face(id, state);
          f.setAttribute("transform", `translate(${(box.x0 + box.x1) / 2 + (i - (list.length - 1) / 2) * step} ${box.y0 + 46})`);
          g.append(f);
        });
      }
      return g;
    };
    const lead = (b, to, on) => {   // 吹き出しから点への、くさび形の線
      const e = edgeOf(b, to), dx = to.x - e.x, dy = to.y - e.y, d = Math.hypot(dx, dy);
      if (d < 3) return null;
      const n = { x: (-dy / d) * 5, y: (dx / d) * 5 }, c = { x: e.x - (dx / d) * 3, y: e.y - (dy / d) * 3 };
      return s("path", { class: "lead" + (on ? " selected" : ""), d: `M${c.x + n.x} ${c.y + n.y}L${to.x} ${to.y}L${c.x - n.x} ${c.y - n.y}Z` });
    };

    // ---- 下絵 ----
    const paths = {};
    const path = (points, close) => "M" + points.map(([lon, lat]) => `${(lon * KX).toFixed(3)} ${-lat}`).join("L") + (close ? "Z" : "");
    const ground = (kind) => (paths[kind] ??= [
      s("path", { class: "land", d: base[kind].land.map((r) => path(r, true)).join("") }),
      base[kind].rivers.map((r) => s("path", { class: "river" + (MAIN.has(r.name) ? "" : " branch"), d: r.lines.map((l) => path(l)).join("") }))]);
    const MAIN = new Set();
    const place = (c, w, hh) => `translate(${w / 2 - c.x * c.k} ${hh / 2 - c.y * c.k}) scale(${c.k})`;

    const riverNames = (kind, taken) => { const boxes = [...taken]; return base[kind].rivers.map((r) => {
      const line = r.lines.reduce((a, b) => (b.length > a.length ? b : a));
      const free = r.lines.flat().map(([lon, lat]) => px(at(lon, lat))).filter((p) => p.x > 40 && p.x < size.w - 40 && p.y > 24 && p.y < size.h - 16
        && !boxes.some((b) => p.x > b.x0 - 28 && p.x < b.x1 + 28 && p.y > b.y0 - 12 && p.y < b.y1 + 22));
      if (!free.length || (kind === "near" && line.length < 3)) return null;
      const p = free[Math.floor(free.length * 0.45)];
      boxes.push(rect(p.x, p.y - 11, 40, 18));   // 川の名どうしも重ねない
      return s("text", { class: "river-name", x: p.x, y: p.y - 7 }, r.name);
    }); };

    // ---- 描く ----
    let drawnMs = 0, crowded = 0;
    const draw = (moving = false) => {
      if (!base || !size.w || !cam) return;
      const state = store.get(), started = performance.now();
      const focused = document.activeElement?.closest?.(".map") && document.activeElement.getAttribute("aria-label");   // 顔を置き直すと外れるので、先に読む
      settle();
      const by = mode(), phone = narrow.matches, sel = spotOf.get(state.person);
      byProvince.setAttribute("aria-pressed", String(by === "province"));
      byCounty.setAttribute("aria-pressed", String(by === "county"));
      map.hidden = listing && !phone;
      list.hidden = !listing && !(phone && open?.province);
      listButton.textContent = listing ? "地図に戻る" : "一覧";
      listButton.setAttribute("aria-expanded", String(listing));

      const kind = closeUp() ? "near" : "wide";
      const seen = spots.map((p) => ({ p, ...px(p) })).filter((d) => d.x > 0 && d.x < size.w && d.y > 0 && d.y < size.h);
      // 同じ座標の県（いまの同じ土地に当てたもの）は、点を一つにまとめる
      const dots = [];
      for (const d of seen) {
        if (by === "county" && !d.p.county) continue;   // 寄った図では、県の分からない人に点を打たない
        const same = dots.find((o) => o.x === d.x && o.y === d.y && Boolean(o.spots[0].county) === Boolean(d.p.county));
        if (same) same.spots.push(d.p); else dots.push({ x: d.x, y: d.y, spots: [d.p] });
      }
      for (const d of dots) { d.people = d.spots.flatMap((p) => p.people); d.r = Math.min(13, 3.6 * Math.sqrt(d.people.length)); }

      const marks = base.marks.map((m) => ({ ...m, ...px(at(m.lon, m.lat)) }));
      const mini = closeUp() && !phone ? { x0: size.w - 182, y0: size.h - 150, x1: size.w - 10, y1: size.h - 10 } : null;
      const bounds = { x0: 6, y0: 6, x1: size.w - 6, y1: size.h - 6 };
      const items = moving ? [] : by === "province" ? provinces.map((v) => {
        const label = `${v.name} ${v.people.length}人`;
        const show = Math.min(3, v.people.length), more = v.people.length - show;
        const [fx, fy] = (phone ? PHONE : PROVINCES)[v.name], home = { x: fx * size.w, y: fy * size.h };
        // 線は、選んだ人の県へ。いなければ、吹き出しにいちばん近い県へ
        const far = (p) => { const q = px(p); return Math.hypot(q.x - home.x, q.y - home.y); };
        const inView = v.spots.filter((p) => seen.some((d) => d.p === p));   // 図の外の県へは、線を引かない
        const to = inView.includes(sel) ? sel : inView.length ? inView.reduce((a, b) => (far(b) < far(a) ? b : a)) : null, t = to && px(to);
        return phone
          ? { id: v.id, label, name: v.name, people: v.people, tag: true, w: textWidth(label) + 16, h: TAG_H, near: home, anchor: t, tagText: [[label, "strong"]], soft: true, cardOf: v }
          : { id: v.id, label, name: v.name, people: v.people, show, w: state.year === null ? 168 : 196, h: BOX_H, near: home, anchor: t, soft: true,
            tagW: textWidth(label) + 22, tagText: [[label, "strong"]], zoom: () => fitTo(v.name),
            head: (st) => [[v.name, "strong"], [`　${v.people.length}人`, ""], st.year === null ? [more ? `　ほか${more}人` : "", "more"] : [`（この年${v.people.filter((id) => inYear(id, st.year)).length}人）`, "more"]] };
      }) : seen.map(({ p, x, y }) => {
        const b = countyBox(p, state), full = placeName(p), who = ranked(p.people, { person: state.person, year: null });
        const rest = p.people.length > 1 ? ` ほか${p.people.length - 1}人` : "";
        const tagText = [[p.county ?? `${p.commandery}（県は不明）`, "strong"], [` ${data.name(p === sel ? who[0] : p.people[0])}${rest}`, "more"]];
        return { id: p.id, label: full, people: p.people, ...b, near: { x, y }, anchor: p.county ? { x, y } : null, must: p === sel,
          head: () => (p.county ? [[p.commandery + " ", ""], [p.county, "strong"], [b.more ? ` ほか${b.more}人` : "", "more"]] : [[p.commandery, "strong"], ["（県は不明）", ""], [b.more ? ` ほか${b.more}人` : "", "more"]]),
          tagText, tagW: textWidth(tagText.map(([t]) => t).join("")) + 20 };
      });
      const blocks = [...(mini ? [mini] : []), ...(phone ? [] : marks.map((m) => rect(m.x, m.y - 8, 44, 34)))];
      const { placed, dropped } = arrange(items, dots, blocks, bounds, TAG_H);
      crowded = dropped.length;

      const leads = s("g"), bubbles = s("g");
      for (const b of placed) {
        const on = b.item.people.includes(state.person);
        if (b.item.anchor) leads[on ? "append" : "prepend"](...[lead(b.box, b.item.anchor, on)].filter(Boolean));
        const g = bubble(b, state);
        if (b.item.cardOf) g.append(s("rect", { class: "press", x: b.box.x0, y: b.box.y0, width: b.box.x1 - b.box.x0, height: TAG_H, ...pressable(`${b.item.label}の一覧`, () => openCard({ key: b.item.id, province: b.item.cardOf })) }));
        bubbles.append(g);
      }
      const dotNodes = dots.map((d) => {
        const on = d.people.includes(state.person), label = `${d.spots.map(placeName).join("・")} ${d.people.length}人`;
        const cls = ["dot", !d.spots[0].county && "unknown", on && "selected", !d.people.some((id) => inYear(id, state.year)) && "out"].filter(Boolean).join(" ");
        return s("circle", { class: cls, cx: d.x, cy: d.y, r: on ? Math.max(7, d.r) : d.r,
          ...pressable(label, () => openCard({ key: "dot " + d.spots[0].id, title: d.spots.map(placeName).join("・"), people: d.people, x: d.x + 14, y: d.y })),
          ...tip(() => [label, d.people.slice(0, 6).map((id) => data.name(id)).join("、") + (d.people.length > 6 ? " ほか" : "")]) });
      });
      // 選んだ人の点と線は、いちばん上に重ねる
      const boxes = placed.map((b) => b.box);
      const svg = s("svg", { width: size.w, height: size.h, viewBox: `0 0 ${size.w} ${size.h}`, tabindex: 0, role: "group", "aria-label": "人物の本貫の地図。矢印で動かし、＋と−で寄る" },
        s("g", { transform: place(cam, size.w, size.h) }, ground(kind)),
        s("g", { class: "over" }, riverNames(kind, boxes),
          marks.map((m) => s("g", { class: "capital" }, s("rect", { x: m.x - 4, y: m.y - 4, width: 8, height: 8 }), s("text", { x: m.x, y: m.y - 10 }, m.name))),
          leads, dotNodes, bubbles),
        mini && miniMap(mini));
      map.replaceChildren(svg, ...(open && !open.province && !moving ? [card(state)] : []));
      const opened = map.querySelector(".card");
      if (opened) {
        opened.style.left = Math.max(8, Math.min(open.x, size.w - opened.offsetWidth - 8)) + "px";
        opened.style.top = Math.max(8, Math.min(open.y, size.h - opened.offsetHeight - 8)) + "px";
      }
      if (focused) [...map.querySelectorAll("[aria-label]")].find((n) => n.getAttribute("aria-label") === focused)?.focus({ preventScroll: true });
      texts(state, by, seen, sel);
      if (!list.hidden) list.replaceChildren(...(listing ? everyone(state) : provinceList(open.province, state)));
      drawnMs = performance.now() - started;
      map.dataset.ms = drawnMs.toFixed(1);
    };

    const miniMap = (m) => {
      const w = m.x1 - m.x0, hh = m.y1 - m.y0, f = home(), k = Math.min(w / (f.b.x - f.a.x), hh / (f.b.y - f.a.y)), c = { x: f.x, y: (f.a.y + f.b.y) / 2, k };
      return s("svg", { class: "mini", x: m.x0, y: m.y0, width: w, height: hh, "aria-hidden": "true" },
        s("rect", { class: "back", width: w, height: hh }),
        s("g", { transform: place(c, w, hh) }, ground("wide").flat().map((n) => n.cloneNode())),
        s("rect", { class: "here", x: (cam.x - size.w / 2 / cam.k - c.x) * k + w / 2, y: (cam.y - size.h / 2 / cam.k - c.y) * k + hh / 2, width: (size.w / cam.k) * k, height: (size.h / cam.k) * k }),
        s("rect", { x: 0.5, y: 0.5, width: w - 1, height: hh - 1, fill: "none", stroke: "var(--edge)" }));
    };

    const card = (state) => {
      const node = h("div", { class: "card", role: "dialog", "aria-label": open.title, onkeydown: (ev) => { if (ev.key === "Escape") { open = null; draw(); } } },
        h("h3", null, open.title, h("small", null, `　${open.people.length}人`)),
        peopleList(ranked(open.people, state), state),
        h("button", { class: "chip toggle", type: "button", onclick: () => { open = null; draw(); } }, "閉じる"));
      return node;
    };

    // ---- 文字の一覧（州 → 郡 → 県 → 人） ----
    const provinceList = (v, state) => [h("section", null, h("h3", null, `${v.name}　${v.people.length}人`),
      h("dl", null, v.spots.map((p) => h("div", null, h("dt", null, placeName(p)), h("dd", null, peopleList(ranked(p.people, state), state))))))];
    const everyone = (state) => [
      provinces.flatMap((v) => provinceList(v, state)),
      h("section", null, h("h3", null, `地図に置けない人　${missing.length}人`),
        h("dl", null, missing.map((p) => h("div", null, h("dt", null, h("button", { class: "person name", type: "button", onclick: () => pick(p.id) }, p.name)),
          h("dd", null, data.originOf(p.id) ? "場所に座標が無い。" : data.originGap(p.id)))))),
      waiting.length > 0 && h("section", null, h("h3", null, `本貫の記録をまだ作っていない人　${waiting.length}人`), peopleList(waiting.map((p) => p.id), state)),
    ].flat().filter(Boolean);

    const texts = (state, by, seen, sel) => {
      const n = seen.reduce((m, d) => m + d.p.people.length, 0);
      const top = h("button", { class: "link", type: "button", onclick: whole }, "全土");
      crumbs.replaceChildren(...(closeUp() ? [top, " › ", h("strong", null, area ?? "この範囲"), `　この範囲に${n}人　`] : [h("strong", null, "全土"), by === "province" ? narrow.matches ? "　" : "　州の名を押すと、そこへ寄る　" : "　"]));
      count.replaceChildren(...["地図に置いた ", h("strong", null, `${spotOf.size}人`), "／置けない ", h("strong", null, `${missing.length}人`), waiting.length > 0 && ["／まだ ", h("strong", null, `${waiting.length}人`)], "　"].flat().filter(Boolean));
      const year = state.year !== null;
      note.replaceChildren(...[
        h("b", null, "「〜の人」と書かれた本貫。生まれた場所とは限らない"),
        !sel && h("b", null, `${data.name(state.person)}は、地図に${waiting.some((p) => p.id === state.person) ? "まだ置いていない" : "置けない"}`),
        year && `濃い人＝${state.year}年に記録のある人。この年に記録の無い人は、いなかったとは限らない`,
        crowded > 0 && `混んでいて吹き出しを出せない所が${crowded}。寄るか、点を押すと見える`,
        by === "county" ? "点の無い吹き出し＝県が不明" : "点＝県（大きさ＝人数）　中の抜けた点＝県が不明（郡の治所に置く）",
        "破線の顔＝父祖の記事から", "位置は、今の県のあたり（座標はウィキデータ）", "州の分け方は郡國志による", "海岸線と川は今のもの（Natural Earth）", `肖像は${PORTRAIT_LABEL}`,
      ].filter(Boolean).map((t) => (t instanceof Node ? t : h("span", null, t))));
    };

    // ---- 動かす ----
    let grab = null;
    map.addEventListener("pointerdown", (ev) => { if (ev.button === 0 && !ev.target.closest(".card")) grab = { x: ev.clientX, y: ev.clientY, cam: { ...cam }, moved: false, id: ev.pointerId }; });
    map.addEventListener("pointermove", (ev) => {
      if (!grab || ev.pointerId !== grab.id) return;
      const dx = ev.clientX - grab.x, dy = ev.clientY - grab.y;
      if (!grab.moved && Math.hypot(dx, dy) < 5) return;
      if (!grab.moved) { grab.moved = true; map.setPointerCapture(ev.pointerId); hideTip(); open = null; }
      cam.x = grab.cam.x - dx / cam.k; cam.y = grab.cam.y - dy / cam.k;
      settle();
      // 動かす間は、置き直さずにずらす。放したら置き直す
      const svg = map.querySelector("svg");
      svg.firstChild.setAttribute("transform", place(cam, size.w, size.h));
      svg.querySelector(".over").setAttribute("transform", `translate(${(grab.cam.x - cam.x) * cam.k} ${(grab.cam.y - cam.y) * cam.k})`);
    });
    const release = () => { if (grab?.moved) { area = null; draw(); map.addEventListener("click", stop, { capture: true, once: true }); setTimeout(() => map.removeEventListener("click", stop, { capture: true }), 0); } grab = null; };
    const stop = (ev) => { ev.stopPropagation(); ev.preventDefault(); };
    map.addEventListener("pointerup", release);
    map.addEventListener("pointercancel", release);
    map.addEventListener("wheel", (ev) => {
      if (ev.target.closest(".card")) return;
      ev.preventDefault();
      if (!cam) return;
      const r = map.getBoundingClientRect(), x = ev.clientX - r.left, y = ev.clientY - r.top, f = Math.exp(-Math.max(-60, Math.min(60, ev.deltaY)) * 0.004);
      const wx = (x - size.w / 2) / cam.k + cam.x, wy = (y - size.h / 2) / cam.k + cam.y;
      cam.k = Math.min(home().k * MAX, Math.max(home().k, cam.k * f));
      cam.x = wx - (x - size.w / 2) / cam.k; cam.y = wy - (y - size.h / 2) / cam.k;
      level = open = null; area = closeUp() ? area : null;
      draw(true);   // 回している間は、点だけにする
      clearTimeout(timer);
      timer = setTimeout(draw, 180);
    }, { passive: false });
    map.addEventListener("keydown", (ev) => {
      if (ev.target.tagName !== "svg") return;
      const step = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[ev.key];
      if (step) { ev.preventDefault(); cam.x += (step[0] * 120) / cam.k; cam.y += (step[1] * 120) / cam.k; area = null; draw(); }
      else if (ev.key === "+" || ev.key === "=") zoom(1.5);
      else if (ev.key === "-") zoom(1 / 1.5);
    });

    const fit = () => {
      const w = map.clientWidth, hh = map.clientHeight;
      if (!w || !hh || (w === size.w && hh === size.h)) return;
      size = { w, h: hh };
      if (!base) return;
      if (area) fitTo(area); else if (!cam || !closeUp()) whole(); else draw();
    };
    const measure = new ResizeObserver(() => setTimeout(fit));   // 測っている間に描くと、欄の高さが変わって測り直しになる
    measure.observe(map);

    const ready = async () => {
      if (!base) {
        const res = await fetch("geo/base.json");
        if (!res.ok) throw new Error("地図の下絵が読めない");
        base = await res.json();
      }
      for (const r of base.wide.rivers) MAIN.add(r.name);
      if (size.w) whole();
    };
    if (!spots.length) {
      map.replaceChildren(h("p", { class: "empty" }, "本貫の記録が無い。データベースを作り直し（init --force、load）、サーバーを立て直すと出る。"));
    } else ready().catch((e) => map.replaceChildren(h("p", { class: "empty" }, e.message)));

    return {
      update(state) {
        // ほかの人を選んだとき、寄った図の外の人なら、その州へ移る
        const p = spotOf.get(state.person);
        if (cam && base && state.person !== shown && p && closeUp()) {
          const d = px(p);
          if (d.x < 0 || d.y < 0 || d.x > size.w || d.y > size.h) { shown = state.person; fitTo(p.province); return; }
        }
        shown = state.person;
        draw();
      },
      destroy() { measure.disconnect(); clearTimeout(timer); el.classList.remove("origin-view"); },
    };
  },
};

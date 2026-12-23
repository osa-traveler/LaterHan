// 吹き出しの置き場所を決める。乱数を使わないので、同じ範囲なら毎回同じになる。
//
// arrange(items, dots, blocks, bounds, tagHeight) → { placed: [{ item, box }], dropped }
//   item  { id, w, h, near, anchor, people, soft, must, tagW, tagText }
//         near   ここの近くに置く
//         anchor 線を引く点。無ければ線を引かない
//         soft   点に重なってもよい（全土の州。なるべく避ける）
//         must   選んだ人のいるもの。先に置き、札に縮めない
//   大きい枠で置けないものは、名だけの札（tag）に縮める。札でも置けないものは dropped に入れて返す。

const GAP = 6;
const DISTANCES = [8, 20, 34, 52, 74, 100, 130, 165, 205, 250];
const TURNS = 24;
// これより悪い場所（遠い、線が交わる）しか無ければ、大きい枠は札に縮め、札は出さない
const LIMIT = { full: 75, soft: 170, tag: 95 };
const limitOf = (item) => (item.must || (item.soft && item.tag) ? Infinity : item.tag ? LIMIT.tag : item.soft ? LIMIT.soft : LIMIT.full);

export const rect = (x, y, w, h) => ({ x0: x - w / 2, y0: y - h / 2, x1: x + w / 2, y1: y + h / 2 });
const meets = (a, b, pad) => a.x0 < b.x1 + pad && b.x0 < a.x1 + pad && a.y0 < b.y1 + pad && b.y0 < a.y1 + pad;
const holds = (r, p, pad) => p.x > r.x0 - pad && p.x < r.x1 + pad && p.y > r.y0 - pad && p.y < r.y1 + pad;

// 点から四角へ引く線が、四角のふちに当たるところ
export function edgeOf(r, from) {
  const x = (r.x0 + r.x1) / 2, y = (r.y0 + r.y1) / 2, dx = from.x - x, dy = from.y - y;
  const k = Math.min(1, (r.x1 - r.x0) / 2 / Math.abs(dx || 1e-9), (r.y1 - r.y0) / 2 / Math.abs(dy || 1e-9));
  return { x: x + dx * k, y: y + dy * k };
}

const side = (a, b, c) => (b.x - a.x) * (c.y - a.y) - (b.y - a.y) * (c.x - a.x);
const cross = (a, b, c, d) => side(a, b, c) * side(a, b, d) < 0 && side(c, d, a) * side(c, d, b) < 0;
// 線が四角の中を通るか（Liang–Barsky）
function through(r, a, b) {
  let t0 = 0, t1 = 1;
  const dx = b.x - a.x, dy = b.y - a.y;
  for (const [p, q] of [[-dx, a.x - r.x0], [dx, r.x1 - a.x], [-dy, a.y - r.y0], [dy, r.y1 - a.y]]) {
    if (p === 0) { if (q < 0) return false; continue; }
    const t = q / p;
    if (p < 0) t0 = Math.max(t0, t); else t1 = Math.min(t1, t);
    if (t0 > t1) return false;
  }
  return true;
}

function* spots(item, bounds) {
  const { near, w, h } = item;
  if (!item.anchor || item.soft) yield { d: 0, box: rect(near.x, near.y, w, h) };
  for (const d of DISTANCES) {
    for (let i = 0; i < TURNS; i++) {
      const a = (i / TURNS) * 2 * Math.PI, c = Math.cos(a), n = Math.sin(a);
      // 四角のふちが、点から d だけ離れるところ
      const reach = item.soft ? d : d + Math.min(w / 2 / Math.abs(c || 1e-9), h / 2 / Math.abs(n || 1e-9));
      yield { d, box: rect(near.x + c * reach, near.y + n * reach, w, h) };
    }
  }
}
const inside = (box, b) => box.x0 >= b.x0 && box.x1 <= b.x1 && box.y0 >= b.y0 && box.y1 <= b.y1;
const pushIn = (box, b) => {   // 全土の州は、はみ出したら中へ寄せる
  const dx = Math.max(0, b.x0 - box.x0) - Math.max(0, box.x1 - b.x1), dy = Math.max(0, b.y0 - box.y0) - Math.max(0, box.y1 - b.y1);
  return { x0: box.x0 + dx, x1: box.x1 + dx, y0: box.y0 + dy, y1: box.y1 + dy };
};

function best(item, placed, dots, blocks, bounds) {
  let found = null;
  for (const { d, box: raw } of spots(item, bounds)) {
    if (found && d >= found.cost) break;   // これより遠いものは、良くならない
    const box = item.soft ? pushIn(raw, bounds) : raw;
    if (!inside(box, bounds)) continue;
    let cost = d;
    if (placed.some((p) => meets(box, p.box, GAP))) continue;
    if (blocks.some((b) => meets(box, b, 2))) { if (!item.soft) continue; cost += 60; }
    const covered = dots.filter((p) => holds(box, p, p.r + 2)).length;
    if (covered && !item.soft) continue;
    cost += covered * (item.tag ? 5 : 30);
    const line = item.anchor && [edgeOf(box, item.anchor), item.anchor];
    for (const p of placed) {
      if (line && through(p.box, ...line)) cost += 90;
      if (p.line && through(box, ...p.line)) cost += 90;
      if (line && p.line && cross(...line, ...p.line)) cost += 45;
    }
    if (!found || cost < found.cost) found = { item, box, line, cost };
  }
  return found && found.cost <= limitOf(item) ? found : null;
}

function attempt(items, dots, blocks, bounds) {
  const placed = [], failed = [];
  for (const item of items) {
    const b = best(item, placed, dots, blocks, bounds);
    if (b) placed.push(b); else failed.push(item);
  }
  // 後から置いたものに合わせて、置き直すと良くなるものを直す
  for (let round = 0; round < 2; round++) {
    for (let i = 0; i < placed.length; i++) {
      const others = placed.filter((_, j) => j !== i), b = best(placed[i].item, others, dots, blocks, bounds);
      if (b && b.cost < placed[i].cost + 1) placed[i] = b;
    }
  }
  return { placed, failed };
}

export function arrange(items, dots, blocks, bounds, tagHeight) {
  const asTag = (item) => ({ ...item, tag: true, w: item.tagW, h: tagHeight });
  const order = (a, b) => (b.must ?? false) - (a.must ?? false) || Boolean(a.tag) - Boolean(b.tag) || b.people.length - a.people.length || (a.id < b.id ? -1 : 1);
  // 大きい枠の広さの合計が、画面の四割を超えるなら、人の少ないものから札にする
  let room = ((bounds.x1 - bounds.x0) * (bounds.y1 - bounds.y0)) * 0.42;
  let list = [...items].sort(order).map((item) => {
    room -= item.w * item.h;
    return room < 0 && item.tagW && !item.must ? asTag(item) : item;
  });
  for (let i = 0; ; i++) {
    const { placed, failed } = attempt(list.sort(order), dots, blocks, bounds);
    const shrink = new Set(failed.filter((f) => !f.tag && f.tagW).map((f) => f.id));
    if (!shrink.size || i === 5) {
      const rank = new Map(items.map((item, n) => [item.id, n]));   // 画面の順（Tab の順）は、渡された並びに戻す
      return { placed: placed.sort((a, b) => rank.get(a.item.id) - rank.get(b.item.id)), dropped: failed };
    }
    list = list.map((item) => (shrink.has(item.id) ? asTag(item) : item));
  }
}

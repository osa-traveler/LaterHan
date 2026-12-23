// data.json を読み、番号から引ける表にする。ビューは、ここにある関数だけでデータを引く。

export const UNGROUPED = "そのほか";

const MARKS = {
  "血縁・婚姻": "血", "師弟・交友": "師", "登用": "登", "評価・言論": "評",
  "救済・庇護": "救", "協力・従属": "協", "対立・処罰": "対", [UNGROUPED]: "他",
};

export const firstChar = (text) => [...text][0] ?? "";

export function indexData(raw) {
  const persons = new Map(raw.persons.map((p) => [p.id, p]));
  const events = new Map(raw.events.map((e) => [e.id, e]));
  const push = (map, key, value) => { if (!map.has(key)) map.set(key, []); map.get(key).push(value); };

  const own = new Map();        // 人物 → 本人の記録
  const appears = new Map();    // 人物 → ほかの人の記録に出るもの
  const byYear = new Map();     // 年 → 出来事
  for (const e of raw.events) {
    push(own, e.person, e);
    if (e.year !== null) push(byYear, e.year, e);
    const seen = new Set([e.person]);
    for (const p of e.participants) {
      if (p.person && !seen.has(p.person)) { seen.add(p.person); push(appears, p.person, e); }
    }
  }

  const ties = new Map();       // 人物 → 相手 → つながりの並び
  for (const t of raw.ties) {
    if (t.a === t.b) continue;
    for (const [from, to] of [[t.a, t.b], [t.b, t.a]]) {
      if (!ties.has(from)) ties.set(from, new Map());
      push(ties.get(from), to, t);
    }
  }

  const portraits = new Map();   // 人物 → 肖像（一覧で先のもの）
  for (const p of raw.portraits) if (!portraits.has(p.person)) portraits.set(p.person, p);

  const places = new Map((raw.places ?? []).map((p) => [p.id, p]));
  const origins = new Map((raw.origins ?? []).map((o) => [o.person, o]));   // 人物 → 本貫
  const natives = new Map();     // 場所 → そこを本貫とする人の番号
  for (const o of origins.values()) push(natives, o.place, o.person);

  const groups = raw.tieGroups;
  const colors = new Map(groups.map((g, i) => [g, g === UNGROUPED || i > 6 ? "var(--g0)" : `var(--g${i + 1})`]));
  const years = [...byYear.keys()];

  return {
    persons: raw.persons, events: raw.events, groups, eras: raw.eras, sources: raw.sources,
    firstYear: Math.min(...years), lastYear: Math.max(...years),
    person: (id) => persons.get(id),
    name: (id) => persons.get(id)?.name ?? id,
    event: (id) => events.get(id),
    passage: (id) => raw.passages[id],
    portrait: (id) => portraits.get(id),
    ownEvents: (id) => own.get(id) ?? [],
    appearances: (id) => appears.get(id) ?? [],
    eventsIn: (year) => byYear.get(year) ?? [],
    tiesOf: (id) => ties.get(id) ?? new Map(),
    mark: (group) => MARKS[group] ?? firstChar(group),
    places: [...places.values()],
    place: (id) => places.get(id),
    originOf: (id) => origins.get(id),
    originsAt: (place) => natives.get(place) ?? [],
    originGap: (id) => raw.originGaps?.[id],   // 本貫を置けないわけ
    // 代表の分類。記録の多いもの。同じ数なら、分類の順で先のもの。「そのほか」は、それしか無いときだけ
    mainGroup: (list) => {
      const count = new Map();
      for (const t of list) count.set(t.group, (count.get(t.group) ?? 0) + 1);
      const known = groups.filter((g) => g !== UNGROUPED && count.has(g));
      return known.length ? known.reduce((best, g) => (count.get(g) > count.get(best) ? g : best)) : UNGROUPED;
    },
    color: (group) => colors.get(group) ?? "var(--g0)",
    erasIn: (year) => raw.eras.filter((a) => a.start <= year && year <= a.end)
      .map((a) => a.name + (year === a.start ? "元" : year - a.start + 1) + "年"),
  };
}

// 「潁川襄城」「潁川（県は不明）」
export const placeName = (p) => (p.commandery ?? "") + (p.county ?? "（県は不明）");

// その年までのつながり。年の分からないものは、year を選んでいても残す（薄く・破線で描き分ける）。
export const tiesUntil = (list, year) => list.filter((t) => year === null || t.year === null || t.year <= year);

// つながりの向きが分かる一行。a は記録の主。
export function tieLine(data, t) {
  const when = t.year === null ? "" : `${t.year}年　`;
  if (t.source === "続柄") return `${data.name(t.a)} の ${t.label}：${data.name(t.b)}`;
  return `${when}${data.name(t.a)}の「${data.event(t.event).kind}」で、${data.name(t.b)}は「${t.label}」`;
}

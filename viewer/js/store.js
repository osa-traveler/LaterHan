// 全部のビューが共有する状態。URL の # にも書くので、見ている画面をそのままブックマークできる。
//
//   view   開いているビュー
//   person 選んでいる人物の番号
//   pair   つながりを見ている相手の番号（person との間）
//   year   選んでいる西暦の年。null は「すべての年」
//   tab    横の欄の見出し（events / ties / year）

const KEYS = ["view", "person", "pair", "year", "tab"];

export function createStore(defaults, valid) {
  const listeners = [];

  const read = () => {
    const params = new URLSearchParams(location.hash.slice(1));
    const next = { ...defaults };
    for (const key of KEYS) {
      if (!params.has(key)) continue;
      const value = key === "year" ? Number(params.get(key)) : params.get(key);
      if (valid[key](value)) next[key] = value;
    }
    return next;
  };

  let state = read();

  const write = (replace) => {
    const params = new URLSearchParams();
    for (const key of KEYS) if (state[key] !== null && state[key] !== undefined) params.set(key, state[key]);
    history[replace ? "replaceState" : "pushState"](null, "", "#" + params);
  };

  // たどった道。選んだ人物の新しい 5 人。前にいた人に戻ったら、その先を切る。URL には書かない
  let trail = [state.person];
  const follow = () => {
    const i = trail.indexOf(state.person);
    trail = i < 0 ? [...trail, state.person].slice(-5) : trail.slice(0, i + 1);
  };

  const emit = (before) => { follow(); listeners.forEach((fn) => fn(state, before)); };

  addEventListener("popstate", () => { const before = state; state = read(); emit(before); });

  return {
    get: () => state,
    trail: () => trail,
    subscribe: (fn) => { listeners.push(fn); },
    // patch だけを変える。人物を変えたら、前の人物とのつながりは閉じる。
    set(patch) {
      const before = state;
      const next = { ...state, ...patch };
      if (next.person !== state.person && !("pair" in patch)) next.pair = null;
      if (KEYS.every((k) => next[k] === state[k])) return;
      state = next;
      // 年を動かすだけのときは、履歴を増やさない
      write(KEYS.every((k) => k === "year" || next[k] === before[k]));
      emit(before);
    },
  };
}

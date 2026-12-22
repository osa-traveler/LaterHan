// 一字印。分類を、色だけに頼らずに示す四角。絞り込み・線の上・横の欄で、同じものを使う。
// 隣に分類の名を書くところでは、読み上げが重ならないように label を渡さない。

import { h } from "./dom.js";

export const mark = (data, group, label) =>
  h("span", { class: "mark", color: data.color(group), role: label && "img", "aria-label": label, "aria-hidden": label ? null : "true" }, data.mark(group));

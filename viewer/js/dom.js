// 要素を作る道具。文字はすべて textContent で入れる（記録の文字を HTML として読ませない）。

const SVG_NS = "http://www.w3.org/2000/svg";

function fill(el, attrs, children) {
  for (const [key, value] of Object.entries(attrs || {})) {
    if (value === null || value === undefined || value === false) continue;
    if (key.startsWith("on")) el.addEventListener(key.slice(2), value);
    else if (key === "color") el.style.setProperty("--c", value);
    else el.setAttribute(key, value === true ? "" : value);
  }
  el.append(...children.flat(Infinity).filter((c) => c !== null && c !== undefined && c !== false));
  return el;
}

export const h = (tag, attrs, ...children) => fill(document.createElement(tag), attrs, children);
export const s = (tag, attrs, ...children) => fill(document.createElementNS(SVG_NS, tag), attrs, children);

// クリックと Enter の両方で動くようにする（SVG の印はそのままではキーボードで押せない）。
export function pressable(label, action) {
  return {
    tabindex: 0, role: "button", "aria-label": label,
    onclick: action,
    onkeydown: (ev) => { if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); action(ev); } },
  };
}

// 吹き出し。lines は文字列か要素の並び。
export function tip(lines) {
  const el = document.getElementById("tip");
  const place = (x, y) => {
    el.style.left = Math.max(4, Math.min(x + 14, innerWidth - el.offsetWidth - 8)) + "px";
    el.style.top = (y + 18 + el.offsetHeight > innerHeight ? y - el.offsetHeight - 10 : y + 18) + "px";
  };
  const show = (x, y) => {
    el.replaceChildren(...lines().map((t) => (t instanceof Node ? t : h("p", null, t))));
    el.hidden = false;
    place(x, y);
  };
  const hide = () => { el.hidden = true; };
  return {
    onpointerenter: (ev) => show(ev.clientX, ev.clientY),
    onpointermove: (ev) => place(ev.clientX, ev.clientY),
    onpointerleave: hide,
    onfocus: (ev) => { const r = ev.target.getBoundingClientRect(); show(r.right, r.top); },
    onblur: hide,
  };
}

export const hideTip = () => { document.getElementById("tip").hidden = true; };

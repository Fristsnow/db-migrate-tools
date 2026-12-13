export const $ = (s, root = document) => root.querySelector(s);
export const esc = (v) =>
  String(v ?? "").replace(
    /[&<>"']/g,
    (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c],
  );
export const clone = structuredClone.bind(window);
export const json = (v) => JSON.stringify(v, null, 2);
export const list = (v) =>
  (v || "")
    .split(/[,，]/)
    .map((x) => x.trim())
    .filter(Boolean);
export const join = (x) => (Array.isArray(x) ? x.join(", ") : x || "");
export function parse(text, label = "JSON") {
  try {
    return JSON.parse(text);
  } catch (e) {
    throw Error(label + " 的 JSON 格式有误，" + e.message);
  }
}
const shapes = {
  expand: "M3 9V3h6M15 3h6v6M21 15v6h-6M9 21H3v-6",
  db: "M4 5c0-4.5 16-4.5 16 0S4 9.5 4 5v14c0 4.5 16 4.5 16 0V5M4 12c0 4.5 16 4.5 16 0",
  grid: "M3 4h18v16H3zM3 9h18M9 9v11",
  plus: "M12 5v14M5 12h14",
  x: "M6 6l12 12M6 18L18 6",
  check: "M4 12l5 5L20 6",
  right: "M5 12h14m-6-6 6 6-6 6",
  left: "M19 12H5m6-6-6 6 6 6",
  up: "m6 15 6-6 6 6",
  down: "m6 9 6 6 6-6",
  next: "m9 6 6 6-6 6",
  terminal: "M3 4h18v16H3zM7 9l3 3-3 3m6 0h4",
  code: "m7 7-5 5 5 5m10-10 5 5-5 5M14 4l-4 16",
  save: "M4 3h13l4 4v14H3V3h1M7 3v6h9V3M7 21v-7h10v7",
  edit: "m14 6 4 4M4 20l5-1L21 7l-4-4L5 15z",
  trash: "M3 6h18M9 6V3h6v3m4 0-1 15H6L5 6m5 4v7m4-7v7",
  refresh: "M21 5v6h-6m6 0a9 9 0 1 0-2 7",
  settings: "M3 7h4m4 0h10M3 17h10m4 0h4M7 5h4v4H7zM13 15h4v4h-4z",
  layers: "m2 7 10-5 10 5-10 5zm0 5 10 5 10-5M2 17l10 5 10-5",
  link: "m9 15 6-6m-5-2 3-3a5 5 0 0 1 7 7l-3 3m-3 3-3 3a5 5 0 1 1-7-7l3-3",
  play: "M6 4v16l14-8z",
  search: "M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0m-2 5 6 6",
  file: "M5 2h9l5 5v15H5zM14 2v6h5M8 12h8m-8 4h6",
  key: "M14 13a5.5 5.5 0 1 0-3-3l-8 8v3h4v-3h3v-2zM16 7h1",
  info: "M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0M12 11v5m0-9v.5",
  copy: "M9 8h12v13H9zM5 16H3V3h12v2",
  wand: "m3 18 11-11 3 3L6 21zM10 11l3 3M6 3v4M4 5h4m11-3v4m-2-2h4m-1 10v4m-2-2h4",
  arrow: "M3 8h17l-4-4M21 16H4l4 4",
  shield: "M12 2 3 6v5q0 7 9 11 9-4 9-11V6zM8 12l3 3 5-6",
  download: "M12 3v12m-5-5 5 5 5-5M4 15v6h16v-6",
  menu: "M3 6h18M3 12h18M3 18h18",
};
export const icon = (name, size = 17) =>
  `<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${shapes[name] || ""}"/></svg>`;
export const btn = (action, label, svg = "", cls = "", off = false, title = "") =>
  `<button type="button" data-do="${esc(action)}" class="${cls}" ${off ? "disabled" : ""} ${title ? 'title="' + esc(title) + '" aria-label="' + esc(title) + '"' : ""}>${svg ? icon(svg) : ""}${esc(label)}</button>`;
export const tool = (action, svg, title, cls = "") => btn(action, "", svg, "tool " + cls, false, title);
export const tag = (text, cls = "") => `<span class="tag ${cls}">${esc(text)}</span>`;
export const help = (s, cls = "") =>
  `<div class="help ${cls}">${icon("info")}<span>${esc(s)}</span></div>`;
export const label = (name, inner, hint = "", wide = false) =>
  `<label class="control ${wide ? "wide" : ""}"><span>${esc(name)}</span>${inner}${hint ? "<small>" + esc(hint) + "</small>" : ""}</label>`;
export function input(key, name, value = "", opts = {}) {
  const {
    hint,
    wide,
    choices = [],
    type = "text",
    placeholder = "",
    readonly = false,
    required = false,
  } = opts;
  const items = choices.length
    ? `<datalist id="l-${key}">${choices.map((c) => `<option value="${esc(c)}"></option>`).join("")}</datalist>`
    : "";
  return label(
    name,
    `<input name="${key}" type="${type}" placeholder="${esc(placeholder)}" value="${esc(value)}" ${items ? 'list="l-' + key + '"' : ""} ${readonly ? "readonly" : ""} ${required ? "required" : ""}>${items}`,
    hint,
    wide,
  );
}
export const options = (items, selected) =>
  (Array.isArray(items) ? items.map((x) => [x, x]) : Object.entries(items))
    .map(
      ([v, n]) =>
        `<option value="${esc(v)}" ${String(v) === String(selected) ? "selected" : ""}>${esc(n)}</option>`,
    )
    .join("");
export const select = (k, n, v, items, hint = "", wide = false) =>
  label(n, `<select name="${k}">${options(items, v)}</select>`, hint, wide);
export const area = (k, n, v, hint = "", rows = 4) =>
  label(n, `<textarea rows="${rows}" name="${k}" spellcheck="false">${esc(v)}</textarea>`, hint, true);
export const check = (k, n, v) =>
  `<label class="check"><input type="checkbox" name="${k}" ${v ? "checked" : ""}>${esc(n)}</label>`;
export const field = (form, k) => form.elements.namedItem(k);
export const val = (form, k) => field(form, k)?.value.trim() || "";
export const modal = $("#modal");
export function dialog(title, html, apply, submit = "应用", kind = "") {
  modal.className = kind;
  modal.innerHTML = `<form autocomplete="off"><header><h2>${esc(title)}</h2>${tool("close", "x", "关闭")}</header><div class="body">${html}</div><div class="error" role="alert" hidden></div><footer>${btn("close", apply ? "取消" : "关闭")}${apply ? `<button type="submit" class="primary">${esc(submit)}</button>` : ""}</footer></form>`;
  const form = $("form", modal);
  form.onsubmit = async (e) => {
    e.preventDefault();
    if (!apply) return;
    const button = $("[type=submit]", form);
    button.disabled = true;
    try {
      await apply(form);
      modal.close();
    } catch (e) {
      notice(e.message, true);
    } finally {
      button.disabled = false;
    }
  };
  if (!modal.open) modal.showModal();
  return form;
}
modal.addEventListener("close", () => {
  modal.replaceChildren();
});
let timer;
export function notice(text, error = false) {
  if (error && modal.open) {
    const box = $(".error", modal);
    box.hidden = false;
    box.textContent = text;
    return;
  }
  const el = $("#notice");
  clearTimeout(timer);
  el.className = error ? "bad" : "ok";
  el.textContent = text;
  timer = setTimeout(
    () => {
      el.textContent = "";
    },
    error ? 7800 : 3200,
  );
}
export async function request(action, data = {}) {
  const res = await fetch("/api/" + action, {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-Studio": $("meta[name=token]").content },
    body: JSON.stringify(data),
  });
  if (res.status === 403) throw Error("服务已重新启动，请刷新页面");
  if (!res.headers.get("content-type")?.includes("application/json"))
    throw Error("本地服务异常，请检查终端");
  const r = await res.json();
  if (!res.ok) throw Error(r.error);
  return r;
}

/** Render interactive SVG edges using the actual port positions after layout. */
export function mountBoard(root, { source, target, rules, state, onLink, onRule }) {
  const viewport = $(".wire-viewport", root),
    stage = $(".wire-stage", root);
  const left = $(".wire-from", stage),
    right = $(".wire-to", stage),
    middle = $(".wire-labels", stage);
  const svg = $(".wires", stage),
    note = $(".wire-note", root);
  const pending = $("[name=pending]", root),
    a = $("[name=findSource]", root),
    b = $("[name=findTarget]", root);
  const byTarget = new Map(rules.map((r) => [r.target, r]));
  const used = new Set(rules.flatMap((r) => r.sources));
  let picked = null,
    drag = null,
    links = [],
    hover = null,
    frame = 0;
  const matches = (name, query) => name.toLowerCase().includes(query.trim().toLowerCase());
  a.value = state.source || "";
  b.value = state.target || "";
  pending.checked = !!state.pending;

  function column(c, side) {
    const input = side === "source",
      connected = input ? used.has(c.name) : byTarget.has(c.name);
    const marker = c.pk ? tag("PK", "amber") : c.parent ? tag("FK", "purple") : "";
    const hint = [
      c.name,
      c.type,
      c.pk ? "主键" : "",
      c.parent ? "外键 → " + c.parent : "",
      c.nullable === false ? "非空" : "",
    ]
      .filter(Boolean)
      .join(" · ");
    const kind = c.pk ? "key" : c.parent ? "link" : "grid";
    return `<button type="button" data-side="${side}" data-name="${esc(c.name)}" class="port-row ${connected ? "wired" : ""} ${c.absent ? "absent" : ""}" title="${esc(hint)}" aria-label="${input ? "源字段" : "目标字段"} ${esc(c.name)}">
    ${icon(kind, 15)}<span class="col-title">${esc(c.name)}</span>${marker}<small>${esc(c.type)}</small><i class="port"></i></button>`;
  }

  function filter() {
    state.source = a.value;
    state.target = b.value;
    state.pending = pending.checked;
    const sources = source.filter((c) => matches(c.name, a.value) || c.name === picked);
    const targets = target.filter(
      (c) => matches(c.name, b.value) && (!pending.checked || !byTarget.has(c.name)),
    );
    left.innerHTML = sources.map((c) => column(c, "source")).join("") || "<p>没有匹配的源字段</p>";
    right.innerHTML = targets.map((c) => column(c, "target")).join("") || "<p>没有匹配的目标字段</p>";
    middle.innerHTML = targets
      .map((c, i) => {
        const r = byTarget.get(c.name);
        if (!r) return '<div class="rule-slot"></div>';
        return `<div class="rule-slot"><button type="button" data-link="${i}" class="wire-rule ${r.color}" title="${esc(r.detail)}" aria-label="配置 ${esc(r.target)} 的规则">${icon(r.icon, 14)}<span>${esc(r.label)}</span></button></div>`;
      })
      .join("");
    const inputs = new Map([...left.querySelectorAll("button")].map((n) => [n.dataset.name, n]));
    links = [...right.querySelectorAll("button")].map((out, i) => {
      const rule = byTarget.get(out.dataset.name);
      if (!rule) return null;
      return {
        rule,
        out,
        idx: i,
        button: $("button", middle.children[i]),
        inputs: rule.sources.map((n) => inputs.get(n)).filter(Boolean),
      };
    });
    inform();
    draw();
    viewport.scrollTop = state.top || 0;
  }
  const bounds = (node, origin) => {
    const r = node.getBoundingClientRect();
    return { x: r.left - origin.left, y: r.top + r.height / 2 - origin.top, w: r.width };
  };
  function curve(x, y, to, end) {
    const control = (to - x) * 0.52;
    return `M${x},${y} C${x + control},${y} ${to - control},${end} ${to},${end}`;
  }
  function draw() {
    const box = stage.getBoundingClientRect();
    const paths = links.map((link) => {
      if (!link) return "";
      const { inputs, out, button, rule, idx } = link;
      const mid = bounds(button, box),
        last = bounds($(".port", out), box);
      const lines = inputs.map((node) => {
        const first = bounds($(".port", node), box);
        const start = first.x + first.w / 2;
        // Keep every rule in its own target row, even when many inputs converge.
        return curve(start, first.y, mid.x, mid.y);
      });
      lines.push(curve(mid.x + mid.w, mid.y, last.x - 5, last.y));
      const d = lines.join(" ");
      return `<g data-link="${idx}" class="wire-edge ${rule.color}"><path class="hit" d="${d}"/><path class="ink" d="${d}"/><path class="tip" d="M${last.x - 9} ${last.y - 4}l7 4-7 4z"/></g>`;
    });
    svg.innerHTML = paths.join("") + '<path class="live-wire" />';
    highlight(null);
  }
  function inform() {
    note.textContent =
      picked !== null
        ? "已选 " + picked + "，点选右侧目标字段，按 Esc 取消。"
        : "从左侧拖到右侧，或依次点选两个字段。点击连线可编辑或移除。";
    $(".cancel-pick", root).hidden = picked === null;
    root.classList.toggle("linking", picked !== null);
  }
  function highlight(el) {
    hover = el;
    const idx = el?.closest("[data-link]")?.dataset.link;
    const node = el?.closest("[data-side]");
    const from = node?.dataset.side === "source" ? node.dataset.name : picked;
    const hot = new Set();
    for (const link of links) {
      if (!link) continue;
      if (
        idx !== undefined
          ? Number(idx) === link.idx
          : node === link.out || link.rule.sources.includes(from)
      ) {
        hot.add(link.idx);
        hot.add(link.out);
        for (const input of link.inputs) hot.add(input);
      }
    }
    root.classList.toggle("highlight", hot.size > 0);
    for (const el of stage.querySelectorAll("[data-link]"))
      el.classList.toggle("hot", hot.has(Number(el.dataset.link)));
    for (const el of stage.querySelectorAll("[data-side]")) {
      el.classList.toggle("hot", hot.has(el));
      el.classList.toggle("selected", el.dataset.side === "source" && picked === el.dataset.name);
    }
  }
  function clear() {
    picked = null;
    inform();
    highlight(null);
  }
  function connect(sourceName, targetName) {
    const old = byTarget.get(targetName);
    clear();
    onLink(sourceName, targetName, old);
  }
  stage.onclick = (e) => {
    const index = e.target.closest("[data-link]")?.dataset.link;
    if (index !== undefined) {
      clear();
      onRule(links[Number(index)].rule);
      return;
    }
    const row = e.target.closest("[data-side]");
    if (!row) {
      clear();
      return;
    }
    const name = row.dataset.name;
    if (row.dataset.side === "source") {
      picked = picked === name ? null : name;
      inform();
      highlight(null);
    } else if (picked !== null) connect(picked, name);
    else if (byTarget.has(name)) onRule(byTarget.get(name));
    else onLink("", name);
  };
  stage.onpointerover = (e) => {
    if (drag) return;
    const el = e.target.closest("[data-side],[data-link]");
    if (hover !== el) highlight(el);
  };
  stage.onpointerleave = () => {
    if (!drag) highlight(null);
  };
  stage.onpointerdown = (e) => {
    const row = e.target.closest("[data-side=source]");
    if (!row || !e.isPrimary || e.button !== 0) return;
    if (e.pointerType === "touch" && !e.target.closest(".port")) return;
    drag = { id: e.pointerId, row, x: e.clientX, y: e.clientY, active: false };
    row.setPointerCapture(e.pointerId);
  };
  function move() {
    if (!drag?.active) return;
    const { row, cx, cy } = drag;
    const box = stage.getBoundingClientRect(),
      r = bounds($(".port", row), box);
    $(".live-wire", svg).setAttribute("d", curve(r.x + r.w / 2, r.y, cx - box.left, cy - box.top));
    const dst = document.elementFromPoint(cx, cy)?.closest("[data-side=target]");
    if (dst !== drag.to) {
      drag.to?.classList.remove("drop");
      dst?.classList.add("drop");
      drag.to = dst;
    }
    const view = viewport.getBoundingClientRect(),
      top = viewport.scrollTop;
    if (cy > view.bottom - 30) viewport.scrollTop += 9;
    else if (cy < view.top + 30) viewport.scrollTop -= 9;
    if (top !== viewport.scrollTop) frame = requestAnimationFrame(move);
  }
  stage.onpointermove = (e) => {
    if (!drag || e.pointerId !== drag.id) return;
    if (!drag.active) {
      if (Math.hypot(e.clientX - drag.x, e.clientY - drag.y) < 5) return;
      drag.active = true;
      picked = drag.row.dataset.name;
      inform();
      highlight(null);
    }
    drag.cx = e.clientX;
    drag.cy = e.clientY;
    cancelAnimationFrame(frame);
    move();
  };
  function finish(e) {
    if (!drag || drag.id !== e.pointerId) return;
    const last = drag;
    drag = null;
    cancelAnimationFrame(frame);
    if (!last.active) return;
    last.to?.classList.remove("drop");
    $(".live-wire", svg).removeAttribute("d");
    const dst = document.elementFromPoint(e.clientX, e.clientY)?.closest("[data-side=target]");
    // Pointer capture directs the click following a drag back to its starting row.
    stage.addEventListener("click", swallow, { once: true, capture: true });
    setTimeout(() => stage.removeEventListener("click", swallow, true), 0);
    if (dst && e.type === "pointerup") connect(last.row.dataset.name, dst.dataset.name);
    else clear();
  }
  function swallow(e) {
    e.stopImmediatePropagation();
  }
  stage.onpointerup = stage.onpointercancel = stage.onlostpointercapture = finish;
  viewport.onscroll = () => {
    state.top = viewport.scrollTop;
  };
  $(".cancel-pick", root).onclick = clear;
  root.onkeydown = (e) => {
    if (e.key === "Escape") {
      if (picked !== null) clear();
      else if (state.full) $("[data-do=full-board]", root).click();
    }
  };
  a.oninput =
    b.oninput =
    pending.onchange =
      () => {
        state.top = 0;
        filter();
      };
  filter();
  const resize = new ResizeObserver(draw);
  resize.observe(stage);
  return () => {
    cancelAnimationFrame(frame);
    resize.disconnect();
  };
}

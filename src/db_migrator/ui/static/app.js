import {
  $,
  esc,
  clone,
  json,
  parse,
  join,
  icon,
  btn,
  tool,
  tag,
  help,
  options,
  input,
  area,
  check,
  field,
  dialog,
  modal,
  mountBoard,
  notice,
  request,
} from "./widgets.js";
import {
  taskDialog,
  rulesDialog,
  projectDialog,
  connectionDialog,
  editField,
  editRelation,
  expandDialog,
  relTypes,
  transformLabels,
} from "./editors.js";

const steps = ["连接数据库", "配置任务", "字段映射", "关联关系", "校验与执行"];
const hints = [
  "确认源库和目标库，测试连接后读取可用的数据表。",
  "指定数据来源、目标表与写入策略，为每组迁移规则建立任务。",
  "手动连接不同名的字段。旧值是名称、目标需要 ID 时，选择「查表取值」。",
  "通过旧键引用已生成的标识，或按业务字段查找目标记录。",
  "核对任务范围，先模拟迁移，确认结果后再写入目标库。",
];
const modes = {
  validate: "校验配置",
  "dry-run": "试运行",
  run: "执行迁移",
  resume: "断点续跑",
  retry: "重试失败记录",
  verify: "核对结果",
  status: "最近报告",
};
const app = $("#app");
let canvasView = true,
  boardState = {},
  disposeBoard,
  undoLink;
let doc,
  demo,
  create,
  endpoints,
  defs,
  connection,
  catalog,
  mode,
  idx = 0,
  page = 1,
  dirty = false,
  loading = false,
  cols = { source: [], target: [] },
  seq = 0;
let job,
  confirmation,
  scope = "all",
  validated = false,
  search = "";
const task = () => doc.tasks[idx];
const ctx = () => ({ t: task(), doc, cols, catalog, defs, change, connection });
const active = () => doc.config.tasks.filter((r) => r.enabled !== false);
const value = (v) => (v === null ? "null" : typeof v === "object" ? JSON.stringify(v) : v);
const shortPath = (v) =>
  String(v || "")
    .split(/[/\\]/)
    .pop();
const typeName = (d) =>
  ({ sqlite: "SQLite", mysql: "MySQL", postgresql: "PostgreSQL" })[d?.split("+")[0]] || d || "等待配置";
const isBusy = () => loading || job?.running;
const ref = () => doc.config.tasks[idx];
const display = (t = task()) => t?.name || t?.id || "新建任务";
const pair = () => ({ source: task()?.source.table, target: task()?.target.table });
const count = () => `${task()?.fields?.length || 0} 个字段 · ${task()?.relations?.length || 0} 个关联`;
const status = (ok, title) => `<span class="status ${ok ? "online" : ""}"><i></i>${esc(title)}</span>`;
const actions = (name, i, desc) =>
  `<div class="tools">${tool(name + ":" + i, "edit", "编辑" + desc)}${tool("delete-" + name + ":" + i, "trash", "删除" + desc, "danger")}</div>`;
const empty = (title, text, action = "") =>
  `<div class="empty">${icon("layers", 30)}<h3>${esc(title)}</h3><p>${esc(text)}</p>${action}</div>`;
const row = (name, val) => `<div class="kv"><span>${esc(name)}</span><b>${esc(val ?? "—")}</b></div>`;
function reset() {
  undoLink = null;
  confirmation = null;
  job = null;
  validated = false;
}
function change(index, dest, previous) {
  if (index !== undefined) idx = index;
  if (!task() || ref()?.enabled === false) scope = "all";
  document.body.classList.remove("showMenu");
  if (dest) page = dest;
  dirty = true;
  reset();
  undoLink = previous;
  search = "";
  if (dest === 2 || dest === 3) cols = { source: [], target: [] };
  render();
  if (dest === 2 || dest === 3) loadColumns();
}
function nav(step) {
  if (isBusy()) return;
  page = Number(step);
  search = "";
  render();
  window.scrollTo(0, 0);
  document.body.classList.remove("showMenu");
  if (page >= 2 && page <= 4) loadColumns();
}
async function loadColumns() {
  const key = ++seq;
  if (!task() || !connection) return;
  try {
    const tables = pair();
    for (const [i, side] of ["source", "target"].entries()) {
      if (!catalog[i].tables.includes(tables[side])) delete tables[side];
    }
    const result = await request("columns", { connection, ...tables });
    if (key === seq) {
      cols = result;
      render();
    }
  } catch (e) {
    if (key === seq) {
      cols = { source: [], target: [] };
      notice(e.message, true);
    }
  }
}
function sidebar() {
  return `<aside><div class="brand"><svg viewBox="0 0 36 36" width="34" height="34" fill="none" aria-hidden="true"><rect width="36" height="36" rx="10" fill="#1cc5a0"/><path d="M8 12h19l-5-5M28 24H9l5 5" stroke="white" stroke-width="2.7" stroke-linecap="round" stroke-linejoin="round"/><path d="M8 18h20" stroke="white" stroke-opacity=".6" stroke-width="2.7" stroke-linecap="round"/></svg>DB Migrate</div>
 <div class="project"><div class="inline"><span>当前方案</span><div class="spacer"></div>${btn("projects", "切换 / 新建", "", "ghost")}</div><button data-do="project" title="迁移方案设置">${icon("layers", 19)}<b>${esc(doc.config.name)}</b>${icon("settings")}</button></div>
 <div class="sideTitle">迁移任务 <span>${doc.tasks.length}</span><div class="spacer"></div>${tool("new", "plus", "新增任务")}</div>
 <nav>${doc.tasks.map((t, i) => `<button class="task ${i === idx ? "chosen" : ""}" data-do="task:${i}" ${!t ? "disabled" : ""} title="${esc(doc.config.tasks[i].file)}">${icon("grid", 18)}<div><b>${esc(t?.name || doc.config.tasks[i].id)}</b><small>${esc(t?.target.table || "缺少文件")}</small></div>${doc.config.tasks[i].enabled === false ? "<small>停用</small>" : i === idx ? icon("next", 15) : ""}</button>`).join("") || btn("new", "新建首个任务", "plus", "ghost")}</nav>
 <div class="sideBottom">${btn("guide", "操作指南", "info", "ghost") + btn("terminal", "终端命令", "terminal", "ghost")}
 <div class="local">${icon("shield")}本地工作台<span>${demo ? "演示模式" : "本机服务"}</span></div></div></aside><button data-do="menu" class="scrim" aria-label="关闭菜单"></button>`;
}
function render() {
  disposeBoard?.();
  disposeBoard = null;
  const t = task(),
    busy = isBusy();
  app.innerHTML =
    sidebar() +
    `<main><header class="bar">${tool("menu", "menu", "任务列表", "menu")}
 <span>迁移工作台</span>${icon("next", 14)}<b>${esc(page === 1 ? "数据连接" : page === 5 ? "运行中心" : display())}</b>
 <div class="spacer"></div>${dirty ? status(false, "未保存") : status(true, "已同步")}${btn("json", "JSON", "code", "", !t && doc.tasks.length === 0)}${btn("save", "保存配置", "save", "primary", !dirty)}</header>
 <div class="content"><div class="steps">${steps
   .map((s, i) => {
     const done =
       i === 0
         ? connection
         : i === 1
           ? t?.target.primary_key?.length
           : i === 2
             ? t?.fields?.length || t?.target.id_strategy || t?.relations?.length
             : i === 3
               ? validated
               : job?.mode === "verify" && job?.result?.status === "completed";
     return `<button class="${page === i + 1 ? "current" : done && i + 1 < page ? "done" : ""}" data-do="page:${i + 1}"><em>${done && i + 1 < page ? icon("check", 15) : i + 1}</em>${s}</button>`;
   })
   .join("<span></span>")}</div>
 <div class="heading"><div><h1>${steps[page - 1]}</h1><p>${hints[page - 1]}</p></div><div class="tools">
 ${page === 1 ? tag(demo ? "SQLite 演示环境" : mode === "session" ? "本次连接" : ".env 环境配置", "green") : page === 2 ? btn("new", "新增任务", "plus") : page === 3 && t ? btn("rules", "校验规则", "shield") + btn("auto", "推荐映射", "wand", "", !connection || !t.source.table) + btn("field", "添加字段", "plus", "primary") : page === 4 && t ? btn("expand", "展开设置", "layers") + btn("relation", "添加关联", "plus", "primary") : ""}
 </div></div>
 ${page === 1 ? connectPage() : page === 5 ? runPage() : !t ? empty("先创建一个迁移任务", "将一张源表与目标表配对，随后配置列和关联。", btn("new", "新建任务", "plus", "primary")) : page === 2 ? taskPage(t) : page === 3 ? mappingPage(t) : relationPage(t)}
 <div class="bottom">${page > 1 ? btn("page:" + (page - 1), "上一步", "left") : "<span></span>"}
 ${page < 5 ? `<button class="primary" data-do="page:${page + 1}" ${!t && page >= 2 ? "disabled" : ""}>下一步　${steps[page]}${icon("right")}</button>` : ""}</div>
 </div></main>`;
  if (busy) app.querySelectorAll("button:not(.menu),select,input").forEach((el) => (el.disabled = true));
  if (page === 3 && t && canvasView && !busy) {
    disposeBoard = mountBoard($(".canvas-card"), {
      ...boardModel(t),
      state: boardState,
      onLink: openWire,
      onRule: (rule) => openWire("", rule.target, rule),
    });
  }
  if (page === 3 && $("#search")) {
    $("#search").value = search;
    $("#search").oninput = (e) => {
      search = e.target.value;
      filterRows();
    };
    filterRows();
  }
}
function connectPage() {
  const dbs = catalog || endpoints;
  return `<div class="pair">${["源数据库", "目标数据库"]
    .map((title, i) => {
      const info = dbs[i],
        tables = info?.tables || [],
        file = info?.database;
      return `<article class="card db ${i ? "target" : "source"}"><header><div class="dbIcon">${icon("db", 25)}</div>
 <div><h2>${title}</h2><small>${i ? "TARGET" : "SOURCE"}</small></div><div class="spacer"></div>${status(connection, connection ? "已连接" : loading ? "连接中" : "待连接")}</header>
 <div class="info">${row("数据库类型", typeName(info?.driver))}${row("数据库", shortPath(file) || "未配置") + row(info?.host ? "主机地址" : "文件位置", info?.host ? [info.host, info.port].filter(Boolean).join(":") : file || "—")}</div>
 <div class="catalog"><div class="inline"><b>数据表</b>${tag(connection ? tables.length : "—")}<span class="spacer"></span><small>${i ? "写入目标" : "只读访问"}</small></div>
 <div class="tables">${tables.map((n) => `<button class="ghost" data-do="inspect:${i}:${esc(n)}">${icon("grid")}${esc(n)}${icon("next", 14)}</button>`).join("") || `<p>${connection ? "未发现可用表" : "测试连接后显示数据表和字段"}</p>`}</div></div></article>`;
    })
    .join(`<div class="transfer">${icon("right", 22)}</div>`)}</div>
 <div class="card connectActions"><div>${icon("shield", 21)}<span>${demo ? "仅使用 demo 目录下的两个 SQLite 文件，与业务库隔离。" : mode === "session" ? "本次连接仅保留在当前服务内存中。" : "默认读取 .env 和系统环境变量，密码不会显示在页面上。"}</span></div>
 <div class="tools">${demo ? "" : mode === "session" ? btn("connect", "使用 .env", "refresh") : btn("session", "填写连接", "edit")}
 ${btn(create ? "create" : mode === "session" ? "session" : "connect", loading ? "正在连接…" : create ? "创建演示库并连接" : mode === "session" ? "更换连接" : connection ? "重新测试连接" : "测试连接", connection ? "refresh" : "link", "primary")}</div></div>
 ${!connection && !demo ? help("可以先填写临时连接，也可以离线编辑迁移任务。校验与执行时需要连接两端数据库。") : ""}`;
}
function taskPage(t) {
  const s = t.source,
    d = t.target;
  return `<article class="card"><header><div class="square">${icon("grid", 21)}</div><div><h2>${esc(display())}</h2><small>${esc(ref().file)}</small></div>${tag(ref().enabled === false ? "已停用" : "已启用", ref().enabled === false ? "" : "green")}<div class="spacer"></div>${tool("remove", "trash", "移除任务", "danger") + btn("settings", "编辑任务", "edit")}</header>
 <div class="split"><div><h3>源数据</h3>${row(s.table ? "源表" : "SQL 文件", s.table || s.sql_file) + row("源主键", join(s.primary_key)) + row("分页游标", join(s.cursor || s.primary_key)) + row("过滤条件", (s.filters?.length || 0) + " 条")}</div>
 <div><h3>写入目标</h3>${row("目标表", d.table) + row("目标主键", join(d.primary_key)) + row("主键策略", d.id_strategy?.type || "按字段配置") + row("写入模式", (d.write_mode || "insert") + " · 已映射 " + (d.on_existing_mapping || "skip"))}</div></div>
 <footer>${tag(t.id, "green")}<span>${esc(count())}</span><div class="spacer"></div>${btn("project", "方案设置", "settings", "ghost")}</footer></article>
 ${help("前置任务　" + (join(t.depends_on) || "未手动指定") + "。立即解析的 ID 映射会自动补充依赖。")}
 `;
}
const tableNames = (t) =>
  `<div class="tableNames">${icon("grid")}<b>${esc(t.source.table || t.source.sql_file)}</b>${icon("right")}<b>${esc(t.target.table)}</b><span>${esc(count())}</span></div>`;
function filterRows() {
  let n = 0;
  document.querySelectorAll("#mapped tbody tr").forEach((row) => {
    row.hidden = !row.textContent.toLowerCase().includes(search.toLowerCase());
    if (!row.hidden) n++;
  });
  $("#none").hidden = n > 0;
}
function listPage(t) {
  const fields = t.fields || [],
    pk = t.target.primary_key || [];
  const assigned = new Set(
    [...fields, ...(t.relations || [])].map((f) => f.target).concat(t.target.id_strategy ? pk : []),
  );
  const missing = cols.target.filter((c) => !assigned.has(c.name));
  return `<div class="card"><header>${tableNames(t)}<div class="spacer"></div><label class="search">${icon("search")}<input type="search" id="search" placeholder="搜索字段或规则"></label></header>
 <div class="scroll"><table id="mapped"><thead><tr><th>源字段 / 取值</th><th>转换规则</th><th></th><th>目标字段</th><th>必填</th><th>操作</th></tr></thead>
 <tbody>${fields
   .map((f, i) => {
     const s = cols.source.find((c) => c.name === f.source),
       d = cols.target.find((c) => c.name === f.target);
     const chips = [
       ...(f.dictionary || f.dictionary_file ? [tag("字典映射", "purple")] : []),
       ...(f.transforms || []).map((m) =>
         tag(
           m.name === "uuid4"
             ? "UUIDv4" + (m.params?.format === "hex" ? " · hex" : "")
             : transformLabels[m.name] || m.name,
           "blue",
         ),
       ),
     ];
     if ("default" in f) chips.push(tag("默认 " + JSON.stringify(f.default)));
     return `<tr><td><button class="text" data-do="field:${i}">${esc(f.source || join(f.sources) || JSON.stringify(f.constant))}</button><small>${esc("constant" in f ? "固定值" : s?.type)}</small></td><td><div class="chips">${chips.join("") || tag("constant" in f ? "固定值" : "直接映射")}</div></td><td class="arrow">${icon("right")}</td>
 <td><b>${esc(f.target)}</b> ${pk.includes(f.target) ? tag("PK", "amber") : ""}<small>${esc(d?.type)}</small></td><td>${f.required ? tag("是", "green") : "—"}</td><td>${actions("field", i, "映射")}</td></tr>`;
   })
   .join("")}</tbody></table></div>
 <div id="none">${empty(fields.length ? "未找到匹配字段" : "暂无字段映射", fields.length ? "更换关键词后重试。" : "可以手动添加规则，也可以先根据表结构推荐映射。")}</div>
 <footer><span>共 ${fields.length} 条映射</span>${t.target.id_strategy ? tag("主键 · " + t.target.id_strategy.type, "amber") : ""}<span class="spacer"></span>${btn("field", "添加字段", "plus", "ghost")}</footer></div>
 ${missing.length ? `<div class="hintline">尚未配置的目标列　${missing.map((c) => btn("missing:" + c.name, c.name + (c.parent ? " · 外键" : ""), "plus", "mini")).join("")}</div>` : ""}`;
}

function mappingPage(t) {
  if (boardState.id !== t.id) boardState = { id: t.id };
  const toggle = `<div class="map-toggle">${btn("view:canvas", "连线画布", "link", canvasView ? "active" : "") + btn("view:list", "字段列表", "grid", canvasView ? "" : "active")}</div>`;
  if (!canvasView) return toggle + listPage(t);
  const model = boardModel(t);
  const assigned = new Set(model.rules.map((r) => r.target));
  const total = model.target.length,
    done = model.target.filter((c) => assigned.has(c.name)).length;
  function heading(name, side, count) {
    const isSource = side === "source";
    return `<div class="wire-head ${side}"><div>${icon("grid", 18)}<strong title="${esc(name)}">${esc(name)}</strong>${tool("edit-tables", "edit", isSource ? "修改源表" : "修改目标表")}<span>${isSource ? "源" : "目标"} · ${count}</span></div>
    <label>${icon("search", 14)}<input name="${isSource ? "findSource" : "findTarget"}" type="search" placeholder="搜索${isSource ? "源" : "目标"}字段" autocomplete="off"></label></div>`;
  }
  const missing =
    connection &&
    ((t.source.table && !catalog[0].tables.includes(t.source.table)) ||
      !catalog[1].tables.includes(t.target.table));
  return `<div class="canvas-card card ${boardState.full ? "full-board" : ""}">
  <div class="map-top">${toggle}<div class="spacer"></div>${undoLink ? btn("undo-link", "撤销连线", "left", "ghost") : ""}<b>已配置 ${done} / ${total}</b>${check("pending", "只看未配置目标", false)}${btn("full-board", boardState.full ? "收起画布" : "展开画布", "expand", "mini")}</div>
  ${missing ? help("当前任务的表与已连接数据库不一致。请点击表名旁的编辑按钮，或在新方案中选择实际表。", "warn") : ""}
  <div class="wire-tip">${icon("info", 15)}<span class="wire-note"></span><button type="button" class="cancel-pick ghost" hidden>取消选择</button></div>
  <div class="wire-heads">
    ${heading(t.source.table || t.source.sql_file, "source", model.source.length)}
    <div class="through"><strong>字段处理</strong><small>点击规则查看详情</small></div>
    ${heading(t.target.table, "target", total)}
  </div>
  <div class="wire-viewport">
    <div class="wire-stage">
      <svg class="wires" xmlns="http://www.w3.org/2000/svg" aria-hidden="true"></svg>
      <div class="wire-from"></div><div class="wire-labels"></div><div class="wire-to"></div>
    </div>
  </div>
  <footer><div class="wire-legend"><span class="plain">直接映射</span><span class="transform">转换与字典</span><span class="lookup">查表取值</span><span class="reference">关联</span></div>
  <div class="spacer"></div>${btn("lookup", "按名称查 ID", "search", "ghost") + btn("relation", "添加关联", "link", "ghost")}</footer>
  </div>${!connection ? help("当前仅展示配置中已有的列。连接数据库后可读取两侧全部表字段。") : !t.source.table ? help("SQL 来源展示已声明的列。查询中其他别名可通过「添加字段」手动输入。") : ""}
  ${model.source.concat(model.target).some((c) => c.absent) ? help("标记为「列不存在」的字段来自现有配置，请重新连线或检查表名。", "warn") : ""}`;
}

function boardModel(t) {
  const rules = [];
  function add(group, index, row, sources, label, color, ico, detail = "") {
    const keys = [sources].flat().filter(Boolean);
    rules.push({
      group,
      index,
      row,
      target: row.target,
      sources: keys,
      label,
      color,
      icon: ico,
      detail: [keys.join(" + "), detail || label, row.target].filter(Boolean).join(" → "),
    });
  }
  for (const [i, f] of (t.fields || []).entries()) {
    const parts = (f.transforms || []).map((m) =>
      m.name === "uuid4"
        ? "UUIDv4" + (m.params?.format === "hex" ? " · hex" : "")
        : transformLabels[m.name] || m.name,
    );
    if (f.dictionary || f.dictionary_file) parts.unshift("字典映射");
    if ("constant" in f) parts.unshift("常量 " + JSON.stringify(f.constant));
    if ("default" in f) parts.push("默认 " + JSON.stringify(f.default));
    add(
      "field",
      i,
      f,
      f.source || f.sources,
      parts.length ? parts[0] + (parts.length > 1 ? " +" + (parts.length - 1) : "") : "直接映射",
      parts.length ? "transform" : "plain",
      parts.length ? "settings" : "right",
      parts.join(" → "),
    );
  }
  for (const [i, r] of (t.relations || []).entries()) {
    if (r.type === "lookup") {
      const q = r.lookup,
        terms = q.conditions?.length ? q.conditions : [{ source: r.source, target: q.match_field }];
      add(
        "relation",
        i,
        r,
        terms.map((p) => p.source),
        q.table + "." + q.return_field,
        "lookup",
        "search",
        q.table + " (" + terms.map((p) => p.target).join(", ") + ") → " + q.return_field,
      );
    } else
      add(
        "relation",
        i,
        r,
        r.source,
        relTypes[r.type],
        "reference",
        "link",
        [relTypes[r.type], r.reference_task, r.reference_field].filter(Boolean).join(" · "),
      );
  }
  const s = t.target.id_strategy;
  if (s)
    add(
      "strategy",
      0,
      { target: t.target.primary_key[0] },
      s.type === "preserve"
        ? s.source || t.source.primary_key[0]
        : s.type === "uuid5"
          ? s.source_fields || t.record_key || t.source.primary_key
          : [],
      "主键 · " + s.type,
      "transform",
      "key",
    );
  function merge(columns, keys, primary, virtual) {
    const result = new Map(columns.map((c) => [c.name, c]));
    for (const k of keys) {
      if (!k || result.has(k)) continue;
      const absent = columns.length > 0 && k !== virtual;
      result.set(k, {
        name: k,
        type: absent ? "列不存在" : k === virtual ? "展开列" : "",
        pk: primary.includes(k),
        absent,
      });
    }
    return [...result.values()];
  }
  const source = merge(
    cols.source,
    [
      ...t.source.primary_key,
      ...(t.source.cursor || []),
      ...(t.record_key || []),
      ...(t.source.filters || []).map((f) => f.field),
      t.expand?.source,
      t.expand?.output,
      ...rules.flatMap((r) => r.sources),
    ],
    t.source.primary_key,
    t.expand?.output,
  );
  const target = merge(
    cols.target,
    [...t.target.primary_key, ...rules.map((r) => r.target)],
    t.target.primary_key,
  );
  return { source, target, rules };
}

function wireContext() {
  const previous = task(),
    draft = clone(previous);
  return {
    ...ctx(),
    t: draft,
    change() {
      if (previous !== task()) return;
      doc.tasks[idx] = draft;
      change(undefined, undefined, { previous, dirty });
    },
  };
}
function openWire(source, target, old) {
  const t = task(),
    meta = cols.target.find((c) => c.name === target);
  const selected = source || old?.sources[0] || "";
  const editing = old && !source;
  const choice = (type, title, desc, ico) =>
    `<button type="button" class="wire-choice ${type}" data-choice="${type}"><i>${icon(ico, 19)}</i><span><b>${title}</b><small>${desc}</small></span>${icon("next", 15)}</button>`;
  const form = dialog(
    editing ? "编辑连线" : old ? "替换连线" : "配置连线",
    `<div class="wire-pair"><b>${esc(source || old?.sources.join(" + ") || "选择来源")}</b>${icon("right")}<b>${esc(target)}</b></div>
  ${old ? help((editing ? "当前规则　" : "应用后将替换原规则　") + old.detail, editing ? "" : "warn") : ""}
  ${editing ? `<div class="wire-actions">${old.group === "strategy" ? btn("edit-tables", "编辑主键策略", "edit", "accent") : btn(old.group + ":" + old.index, "编辑规则", "edit", "accent") + btn("delete-" + old.group + ":" + old.index, "移除连线", "trash", "danger")}</div>` : ""}
  <h3 class="wire-subtitle">${editing ? "改用其他方式" : "如何写入目标字段"}</h3>
  <div class="wire-choices">
  ${selected ? choice("plain", "直接映射", "原值写入，允许新旧列名不同。", "right") : ""}
  ${choice("transform", "字段处理", "转换格式、生成 UUID、合并列或配置字典与常量。", "settings")}
  ${choice("lookup", "查表取值 · 名称转 ID", "在目标库的另一张表中按名称等条件匹配，取出 ID。", "search")}
  ${choice("reference", "引用迁移任务", "用旧编号找到父任务生成的新主键或标识。", "link")}
  </div>`,
  );
  form.querySelector(".wire-choices").onclick = async (e) => {
    const button = e.target.closest("[data-choice]");
    if (!button) return;
    const choice = button.dataset.choice;
    // Only publish an edited copy once its new rule has passed validation.
    const context = { ...wireContext(), lockedTarget: target };
    const copy = context.t;
    if (old?.group === "strategy") delete copy.target.id_strategy;
    else if (old) copy[old.group === "field" ? "fields" : "relations"].splice(old.index, 1);
    const pair = { source: selected, target };
    if (choice === "plain") {
      button.disabled = true;
      try {
        await request("check-field", pair);
        if (!form.isConnected) return;
        (copy.fields ??= []).push(pair);
        context.change();
        modal.close();
      } catch (e) {
        notice(e.message, true);
      } finally {
        button.disabled = false;
      }
    } else if (choice === "transform") {
      const seed = old?.group === "field" && "source" in old.row ? { ...old.row, ...pair } : pair;
      editField(context, -1, seed);
    } else {
      const lookup = choice === "lookup";
      const ref = doc.tasks.find((x) => x?.target.table === meta?.parent);
      editRelation(
        context,
        -1,
        lookup
          ? { ...pair, type: "lookup", lookup: { table: meta?.parent } }
          : {
              ...pair,
              type: ref?.id === t.id ? "self_reference" : "id_mapping",
              reference_task: ref?.id,
              phase: ref?.id === t.id ? "deferred" : "immediate",
            },
      );
    }
  };
}
function relationPage(t) {
  return `<article class="card"><header>${tableNames(t)}</header>
 ${
   (t.relations || [])
     .map((r, i) => {
       const src =
         join(r.source) ||
         join(r.lookup?.conditions?.map((x) => x.source)) ||
         (value(r.constant) ?? r.name);
       const match = r.lookup
         ? join(r.lookup.conditions?.map((x) => x.target) || r.lookup.match_field)
         : "";
       const ref = r.reference_task || r.lookup?.table || r.name || "固定值";
       return `<div class="relation"><div class="inline">${tag(relTypes[r.type], "green") + tag(r.phase === "deferred" || r.type === "deferred" ? "延迟回填" : "立即解析")}<span class="spacer"></span>${actions("relation", i, "关联")}</div>
 <div class="flow"><div><small>源字段 / 取值</small><b>${esc(src)}</b></div>${icon("right")}<div><small>${r.lookup ? "匹配列 · " + esc(match) : "引用规则"}</small><b>${esc(ref)}${esc(r.reference_field ? "." + r.reference_field : r.lookup ? "." + r.lookup.return_field : "")}</b></div>${icon("right")}<div><small>写入目标列</small><b>${esc(r.target)}</b></div></div>
 ${r.type !== "constant" ? `<small>匹配失败　${esc(r.on_missing || "error")}　 ·　${r.required === false ? "允许空输入" : "检查空输入"}</small>` : ""}</div>`;
     })
     .join("") ||
   empty(
     "没有关联规则",
     "普通字段可直接进入下一步。跨表外键请引用父任务的映射。",
     btn("relation", "添加关联", "plus"),
   )
 }
 <footer>${icon("layers")}<span>记录键　${esc(join(t.record_key || t.source.primary_key))}</span><span class="spacer"></span>${btn("expand", t.expand ? "编辑展开 · " + t.expand.output : "设置一行转多行", "settings", "ghost")}</footer></article>
 ${help("旧库外键保留原有编号作为输入。选择 ID 映射，引用父任务生成的新主键或指定 UUID 列。树结构可用延迟回填。")}`;
}

function runPage() {
  const ready = connection && !dirty && active().length,
    result = job?.result;
  const items = result?.checks || result?.tasks || job?.counts || {};
  const verify = job?.mode === "verify",
    plan = Array.isArray(items) ? items.map((x) => ({ id: x.task_id })) : job?.plan || [];
  const selected = scope === "all" || !ref() ? active() : [ref()];
  const summary = job?.running
    ? "正在" + modes[job.mode]
    : job?.error
      ? "执行失败"
      : result?.status === "completed"
        ? "已完成"
        : result?.status === "partial"
          ? "存在异常"
          : "待执行";
  return `<article class="card"><header><h2>执行范围</h2><span class="spacer"></span>
 <select id="scope" aria-label="任务范围">${options({ all: "全部启用任务 · " + active().length, ...(task() && ref()?.enabled !== false ? { dependencies: "当前任务及依赖 · " + task().id, one: "仅当前任务 · " + task().id } : {}) }, scope)}</select></header>
 <div class="runBody"><div class="chips">${(plan.length ? plan : selected).map((r) => tag(r.id + (r.deferred?.length ? " · 回填" : ""), "blue")).join("")}</div>
 ${row("写入位置", catalog?.[1].database || "未连接") + row("命名空间", doc.config.namespace)}
 ${!connection ? help("请先在第一步测试数据库连接。", "warn") : dirty ? help("当前修改尚未保存，请先保存配置，再校验并运行。", "warn") : !active().length ? help("请先创建并启用任务。") : help(confirmation ? "试运行通过，可确认写入。实际约束以数据库写入结果为准。" : "试运行会校验表结构并执行转换，不写入目标数据库。")}
 <div class="tools runButtons">${!connection ? btn("page:1", "返回连接", "link") : dirty ? btn("save", "保存配置", "save", "primary") : ""}
 ${btn("run:validate", "1　校验配置", "shield", validated ? "" : "accent", !ready)}
 ${btn("run:dry-run", "2　试运行", "play", !confirmation ? "accent" : "", !ready)}
 ${btn("run:run", "3　执行迁移", "right", "primary", !ready || !confirmation)}
 ${btn("run:verify", "4　核对结果", "check", "", !ready)}</div>
 <div class="tools">${btn("run:resume", "断点续跑", "refresh", "ghost", !confirmation || !ready) + btn("run:retry", "重试失败记录", "refresh", "ghost", !confirmation || !ready || scope !== "one", "请选择仅当前任务并完成试运行") + btn("run:status", "最近报告", "file", "ghost", !ready)}</div></div></article>
 <article class="card results"><header><h2>${esc(modes[job?.mode] || "运行结果")}</h2>${tag(summary, job?.error || result?.status === "partial" ? "red" : result ? "green" : "")}<span class="spacer"></span>${result ? btn("download", "导出结果", "download") : ""}</header>
 ${job?.running ? '<div class="moving"></div>' : ""}
 ${job?.error ? help(job.error, "warn") : ""}
 ${result?.run_id ? `<div class="runId">运行 ID　${esc(result.run_id)}</div>` : ""}
 ${
   plan.length
     ? `<div class="scroll"><table><thead><tr>${(verify ? ["任务", "预期", "已找到", "差异", "未解决错误", "结果"] : ["任务", "读取", "成功", "跳过", "失败", "目标表"]).map((h) => "<th>" + h + "</th>").join("")}</tr></thead><tbody>
 ${plan
   .map((r) => {
     const o = Array.isArray(items) ? items.find((x) => x.task_id === r.id) : items[r.id];
     return (
       "<tr>" +
       (verify
         ? [
             r.id,
             o?.expected,
             o?.found,
             o?.mismatches,
             o?.open_errors,
             o ? (o.ok ? "一致" : "异常") : "—",
           ]
         : [
             r.id,
             o?.read_count,
             o?.success_count,
             o?.skipped_count,
             o?.failed_count,
             r.table || o?.status,
           ]
       )
         .map((v) => "<td>" + esc(v ?? "—") + "</td>")
         .join("") +
       "</tr>"
     );
   })
   .join("")}</tbody></table></div>`
     : empty("等待运行", "完成配置后，先执行校验和试运行。")
 }
 ${result ? `<details><summary>完整结果与统计</summary><pre>${esc(json(result))}</pre></details>` : ""}</article>`;
}
async function start(action) {
  const body = {
    mode: action,
    version: doc.version,
    connection,
    task: scope === "all" ? null : task().id,
    dependencies: scope === "dependencies",
    confirmation,
  };
  loading = true;
  job = null;
  render();
  try {
    job = await request("start", body);
    if (modal.open) modal.close();
    if (!["verify", "status"].includes(action)) confirmation = null;
  } finally {
    loading = false;
    render();
  }
  while (job.running) {
    await new Promise((resolve) => setTimeout(resolve, 450));
    try {
      job = await request("progress", { id: job.id });
    } catch (e) {
      job = { mode: action, error: e.message + "。请确认服务状态或查阅最近报告。" };
    }
    if (!job.running && !job.error) {
      if (job.confirmation) confirmation = job.confirmation;
      if (["dry-run", "validate"].includes(action)) validated = true;
    }
    render();
  }
}
async function connect(data = {}) {
  loading = true;
  connection = null;
  catalog = null;
  mode = demo ? "demo" : "env";
  reset();
  render();
  try {
    const res = await request("connect", data);
    connection = res.connection;
    mode = res.mode;
    catalog = res.catalog;
    create = false;
    cols = { source: [], target: [] };
    seq++;
    if (!demo || data.create) notice("连接成功，已读取两端数据表");
  } finally {
    loading = false;
    render();
  }
}
function save() {
  dialog(
    "保存配置",
    help("将先校验所有启用的任务和插件。保存后，终端将直接使用相同的 JSON 文件。") +
      `<pre>${esc(doc.path)}\n${esc(doc.config.tasks.map((x) => x.file).join("\n"))}</pre>`,
    async () => {
      doc = await request("save", doc);
      dirty = false;
      reset();
      notice("配置已保存");
      render();
    },
    "确认保存",
  );
}
function inspectJSON() {
  const snapshot = clone({ config: doc.config, tasks: doc.tasks });
  const targets = [
    ["全局配置", snapshot.config],
    ...snapshot.tasks.map((t, i) => [doc.config.tasks[i].file, t]),
  ];
  let current = task() ? idx + 1 : 0;
  const form = dialog(
    "编辑 JSON",
    `<select id="file" aria-label="配置文件">${options(Object.fromEntries(targets.map(([k], i) => [i, k])), current)}</select>
 ${area("text", "配置内容", json(targets[current][1]), "按文件切换并保留修改。任务增减请使用任务管理，保存时会校验整个方案。", 17)}`,
    async (f) => {
      saveFile();
      if (json(snapshot.config.tasks) !== json(doc.config.tasks))
        throw Error("请通过任务管理修改任务列表");
      snapshot.tasks.forEach((t, i) => {
        if (
          t &&
          (!t.source ||
            !t.target ||
            t.id !== doc.config.tasks[i].id ||
            ["fields", "relations"].some((k) => k in t && !Array.isArray(t[k])))
        )
          throw Error("请检查任务结构和 ID");
      });
      await request("check-json", snapshot);
      Object.assign(doc, snapshot);
      change();
      loadColumns();
    },
    "应用修改",
    "large",
  );
  function saveFile() {
    const obj = parse(field(form, "text").value);
    if (!obj || typeof obj !== "object" || Array.isArray(obj)) throw Error("请输入配置对象");
    if (current === 0) snapshot.config = obj;
    else snapshot.tasks[current - 1] = obj;
    targets[current][1] = obj;
  }
  $("#file", form).onchange = (e) => {
    try {
      saveFile();
      current = Number(e.target.value);
      field(form, "text").value = json(targets[current][1]);
    } catch (err) {
      e.target.value = current;
      notice(err.message, true);
    }
  };
}
async function recommend() {
  const t = task();
  const rows = await request("compare", { connection, ...pair() });
  const used = [...(t.fields || []), ...(t.relations || [])]
    .map((x) => x.target)
    .concat(t.target.id_strategy ? t.target.primary_key : []);
  const add = rows.filter(
    (r) =>
      r.source &&
      r.target &&
      !used.includes(r.target) &&
      !cols.target.some((c) => c.name === r.target && c.parent),
  );
  if (!add.length) return notice("没有可追加的匹配列。已配置列和外键会保留，请手动补充。");
  dialog(
    "审核推荐映射",
    help("仅追加勾选的项目。请核对类型，必要时在字段编辑器中添加转换。") +
      add
        .map(
          (r, i) =>
            `<div class="part">${check("r" + i, r.source + " → " + r.target, r.source === r.target && r.old_type === r.new_type)}<small>${esc(r.old_type)} → ${esc(r.new_type)}</small></div>`,
        )
        .join(""),
    (f) => {
      add.forEach((r, i) => {
        if (field(f, "r" + i).checked) (t.fields ??= []).push({ source: r.source, target: r.target });
      });
      change();
    },
    "添加选中字段",
  );
}
async function switchProject() {
  if (dirty) return notice("请先保存当前修改，或刷新页面放弃未保存内容。", true);
  const projects = await request("projects");
  const form = dialog(
    "切换或新建方案",
    `<div class="formgrid">
 ${input("folder", "新方案目录名", "", { wide: true, hint: "使用字母、数字、短横线或下划线。保存后生成独立配置文件，不修改原方案。", placeholder: "例如 orders_v2" })}
 <div class="wide"><small>或选择已有方案</small><select name="project" aria-label="已有方案">${options({ "": "启动配置 · " + projects.initial, ...Object.fromEntries(projects.names.map((n) => [n, n])) }, "")}</select></div>
 </div>${help("只切换配置，连接仍为当前两端数据库。新方案的 SQL 和字典路径相对新目录。")}`,
    async (f) => {
      const name = field(f, "folder").value.trim();
      doc = await request("switch", { name: name || field(f, "project").value, create: !!name });
      idx = Math.max(0, doc.tasks.findIndex(Boolean));
      scope = "all";
      cols = { source: [], target: [] };
      reset();
      nav(2);
      notice("当前方案　" + doc.config.name);
    },
    "打开方案",
  );
  field(form, "folder").oninput = (e) => (field(form, "project").disabled = !!e.target.value.trim());
}
function commandHelp() {
  const path = doc.path.replaceAll("'", "''");
  const cmd = "uv run migrate --config '" + path + "'" + (demo ? " --demo" : "");
  const flags =
    scope === "all"
      ? ""
      : " --task " + task().id + (scope === "dependencies" ? " --with-dependencies" : "");
  dialog(
    "终端命令",
    help(
      mode === "session"
        ? "当前使用临时连接，先在 .env 中配置相同的数据库。"
        : "请先保存当前方案，在启动工作台的项目根目录运行。",
    ) +
      `<pre>${esc(["plan" + flags, "validate", "run --dry-run" + flags, "run" + flags, "verify" + (scope === "one" ? " --task " + task().id : "")].map((a) => cmd + " " + a).join("\n\n"))}</pre>` +
      help("同一目标库和命名空间只运行一个迁移进程。请勿与界面同时写入。"),
  );
}
async function handle(action) {
  const [cmd, arg, ...rest] = action.split(":"),
    i = arg === undefined ? -1 : Number(arg),
    t = task();
  if (cmd === "close") return modal.close();
  if (cmd === "menu") return document.body.classList.toggle("showMenu");
  if (cmd === "page") return nav(i);
  if (cmd === "view") {
    canvasView = arg === "canvas";
    boardState.full = false;
    render();
    return;
  }
  if (cmd === "edit-tables") return taskDialog(ctx(), false, 3);
  if (cmd === "undo-link" && undoLink) {
    doc.tasks[idx] = undoLink.previous;
    dirty = undoLink.dirty;
    reset();
    return render();
  }
  if (cmd === "full-board") {
    boardState.full = !boardState.full;
    return render();
  }
  if (cmd === "lookup") return editRelation(wireContext(), -1, { type: "lookup" });
  if (cmd === "task") {
    idx = i;
    seq++;
    cols = { source: [], target: [] };
    scope = "all";
    reset();
    return nav([3, 4].includes(page) ? page : 2);
  }
  if (cmd === "connect" || cmd === "create") return connect({ create: cmd === "create" });
  if (cmd === "session") return connectionDialog(connect);
  if (cmd === "project") return projectDialog(ctx());
  if (cmd === "projects") return switchProject();
  if (cmd === "new" || cmd === "settings") return taskDialog(ctx(), cmd === "new");
  if (cmd === "field") return editField(page === 3 ? wireContext() : ctx(), i);
  if (cmd === "relation") return editRelation(page === 3 ? wireContext() : ctx(), i);
  if (cmd === "expand") return expandDialog(ctx());
  if (cmd === "rules") return rulesDialog(ctx());
  if (cmd === "auto") return recommend();
  if (cmd === "missing") {
    const name = [arg, ...rest].join(":"),
      col = cols.target.find((c) => c.name === name);
    if (col?.parent)
      return editRelation(ctx(), -1, {
        target: name,
        reference_task: doc.tasks.find((v) => v?.target.table === col.parent)?.id,
      });
    return editField(ctx(), -1, { target: name });
  }
  if (cmd === "inspect") {
    const key = i ? "target" : "source",
      table = rest.join(":");
    const c = (await request("columns", { [key]: table, connection }))[key];
    dialog(
      table,
      `<div class="scroll"><table><thead><tr><th>字段</th><th>类型</th><th>约束</th></tr></thead><tbody>${c.map((v) => `<tr><td>${esc(v.name)}</td><td>${esc(v.type)}</td><td>${v.pk ? tag("PK", "amber") : ""}${v.parent ? tag("→ " + v.parent, "blue") : ""}${!v.nullable ? tag("非空") : ""}</td></tr>`).join("")}</tbody></table></div>`,
    );
  }
  if (cmd.startsWith("delete-")) {
    const context = page === 3 ? wireContext() : ctx();
    const rows = cmd === "delete-field" ? context.t.fields : context.t.relations;
    dialog(
      "删除规则",
      help("将移除目标列 " + rows[i].target + " 的赋值规则。保存后生效。"),
      () => {
        rows.splice(i, 1);
        context.change();
      },
      "删除",
    );
  }
  if (cmd === "remove")
    dialog(
      "移除任务",
      help("从方案移除 " + t.id + "，原任务文件和已迁移数据会保留。请检查其他任务对它的引用。"),
      () => {
        doc.tasks.splice(idx, 1);
        doc.config.tasks.splice(idx, 1);
        idx = Math.max(0, doc.tasks.findIndex(Boolean));
        scope = "all";
        change(idx, 2);
      },
      "确认移除",
    );
  if (cmd === "save") return save();
  if (cmd === "json") return inspectJSON();
  if (cmd === "terminal") return commandHelp();
  if (cmd === "guide")
    return dialog(
      "操作指南",
      steps.map((s, i) => `<section><h3>${i + 1}　${s}</h3><p>${hints[i]}</p></section>`).join("") +
        help(
          "更多参数与示例见项目 docs/field-config.md。数据库结构需提前创建，正式迁移前请备份目标库。",
        ),
    );
  if (cmd === "run") {
    if (["run", "resume", "retry"].includes(arg))
      return dialog(
        "确认" + modes[arg],
        help("此操作将真实写入目标库。已提交的批次会保留，请确认备份与执行范围。", "warn") +
          row("目标库", catalog[1].database) +
          row("目标主机", catalog[1].host || "本地文件") +
          row("命名空间", doc.config.namespace) +
          row("执行范围", $("#scope").selectedOptions[0].textContent),
        () => start(arg),
        "确认写入",
      );
    return start(arg);
  }
  if (cmd === "download") {
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([json(job.result)], { type: "application/json" }));
    a.download = "migration-" + job.mode + ".json";
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  }
}
document.addEventListener("click", (e) => {
  const b = e.target.closest("button[data-do]");
  if (!b || b.disabled) return;
  handle(b.dataset.do).catch((e) => notice(e.message, true));
});
document.addEventListener("change", (e) => {
  if (e.target.id === "scope") {
    scope = e.target.value;
    reset();
    render();
  }
});
window.addEventListener("beforeunload", (e) => {
  if (dirty || job?.running) {
    e.preventDefault();
    e.returnValue = true;
  }
});
try {
  const data = await request("open");
  ({ doc, demo, create, endpoints, transforms: defs } = data);
  idx = Math.max(
    0,
    doc.tasks.findIndex((t, i) => t && doc.config.tasks[i].enabled !== false),
  );
  render();
  if (demo && !create) await connect();
} catch (err) {
  if (!doc) app.innerHTML = empty("无法读取配置", err.message);
  else notice(err.message, true);
}

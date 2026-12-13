import {
  $,
  esc,
  json,
  clone,
  icon,
  list,
  join,
  parse,
  btn,
  tool,
  tag,
  help,
  input,
  label,
  select,
  options,
  area,
  check,
  field,
  val,
  dialog,
  request,
} from "./widgets.js";

const names = (cols) => cols.map((c) => c.name);
const put = (obj, k, v) => {
  if (v === undefined || v === "" || (Array.isArray(v) && !v.length)) delete obj[k];
  else obj[k] = v;
};
const enabled = (f, k) => !!field(f, k)?.checked;
const items = (arr) => Object.fromEntries(arr.filter((x) => x).map((x) => [x, x]));
const one = (value) => (Array.isArray(value) && value.length === 1 ? value[0] : value);
function valueInput(key, name, value, optional = false) {
  const type =
    value === undefined && optional
      ? "omit"
      : typeof value === "string" || value === undefined
        ? "string"
        : "json";
  return label(
    name,
    `<div class="inline"><select name="${key}Type">${options({ ...(optional ? { omit: "未设置" } : {}), string: "文本", json: "JSON 值" }, type)}</select><input name="${key}" value="${esc(type === "json" ? JSON.stringify(value) : value)}" placeholder="文本或 0 / true / null"></div>`,
    "数字、布尔值、空值或对象请选择 JSON 值。",
    true,
  );
}
function readValue(f, k) {
  const type = val(f, k + "Type"),
    v = field(f, k).value;
  if (type === "omit") {
    if (v) throw Error("请先选择默认值的类型");
    return undefined;
  }
  return type === "json" ? parse(v, "值") : v;
}
export const transformLabels = {
  uuid4: "生成 UUIDv4",
  trim: "去除首尾空格",
  lowercase: "转为小写",
  uppercase: "转为大写",
  concat: "拼接多列",
  split: "拆分取值",
  to_int: "转整数",
  to_decimal: "转小数",
  to_bool: "转布尔值",
  parse_json: "解析 JSON",
  parse_datetime: "解析日期时间",
  to_datetime: "日期时间",
  normalize_phone: "清理手机号",
  normalize_legacy_username: "规范用户名",
};
const paramLabels = {
  format: "格式",
  separator: "分隔符",
  ignore_null: "跳过空值",
  index: "取第几段（从 0 起）",
  factor: "换算倍率",
  scale: "小数位数",
  source_timezone: "原时区",
  target_timezone: "目标时区",
  prefix: "前缀",
};
function transformsUI(root, steps, defs) {
  const params = (step, i) =>
    Object.entries(defs[step.name]?.params || {})
      .map(([p, d]) => {
        const v = step.params?.[p] ?? d,
          key = "p" + i + "-" + p,
          name = paramLabels[p] || p;
        if (step.name === "uuid4" && p === "format")
          return select(key, "UUID 格式", v, {
            canonical: "标准 · 36 位，带连字符",
            hex: "紧凑 · 32 位",
          });
        if (typeof d === "boolean") return select(key, name, v, { true: "是", false: "否" });
        return input(key, name, v ?? "", {
          type: typeof d === "number" || p === "scale" ? "number" : "text",
          placeholder: d === null ? "可选" : "",
        });
      })
      .join("");
  const read = () =>
    steps.forEach((step, i) => {
      const obj = { ...step.params };
      for (const [p, d] of Object.entries(defs[step.name]?.params || {})) {
        const v = $('[name="p' + i + "-" + CSS.escape(p) + '"]', root).value;
        if (v === "" && d === null) delete obj[p];
        else if (v !== String(d) || p in obj)
          obj[p] =
            typeof d === "boolean"
              ? v === "true"
              : typeof d === "number" || p === "scale"
                ? Number(v)
                : v;
      }
      if (Object.keys(obj).length) step.params = obj;
      else delete step.params;
    });
  function draw() {
    root.innerHTML = `<div class="inline"><strong>转换顺序</strong><select id="addTransform">${options({ "": "+ 添加转换", ...Object.fromEntries(Object.keys(defs).map((n) => [n, (transformLabels[n] || "插件") + " · " + n])) }, "")}</select></div>
 ${steps.map((step, i) => `<div class="part"><div class="inline">${tag(i + 1, "green")}<b>${esc(step.name)}</b><span class="spacer"></span>${i ? tool("move:" + i, "up", "上移") : ""}${tool("drop:" + i, "trash", "删除转换")}</div><div class="formgrid">${params(step, i)}</div></div>`).join("")}
 ${steps.some((s) => defs[s.name]?.once) ? help("一次性生成器必须放在最后。相同记录重跑时会复用已写入的标识，外键请在关联步骤配置。") : ""}`;
    $("#addTransform", root).onchange = (e) => {
      read();
      if (e.target.value) steps.push({ name: e.target.value });
      draw();
    };
  }
  root.onclick = (e) => {
    const b = e.target.closest("button");
    if (!b) return;
    e.stopPropagation();
    const [cmd, index] = b.dataset.do.split(":"),
      i = Number(index);
    read();
    if (cmd === "drop") steps.splice(i, 1);
    else steps.splice(i - 1, 0, ...steps.splice(i, 1));
    draw();
  };
  draw();
  return () => {
    read();
    return steps;
  };
}
function ensureUnique(t, target, group, index) {
  if (!target) throw Error("请指定目标列");
  if (t.target.id_strategy && t.target.primary_key.includes(target))
    throw Error("此列已使用任务主键策略，请先在任务设置中切换为逐列映射");
  for (const g of ["fields", "relations"])
    if ((t[g] || []).some((x, i) => x.target === target && (group !== g || i !== index)))
      throw Error("该目标列已有赋值，请编辑原规则");
}
export function editField(ctx, i, seed = {}) {
  const { t, cols, defs, change } = ctx,
    f = clone(t.fields?.[i] || seed);
  const sources = names(cols.source).concat(t.expand ? [t.expand.output] : []);
  const kind = "constant" in f ? "constant" : f.sources ? "sources" : "source";
  const mode = f.dictionary ? "inline" : f.dictionary_file ? "file" : "off";
  const form = dialog(
    i < 0 ? "添加字段映射" : "编辑字段映射",
    `<div class="formgrid">
 ${select("kind", "取值方式", kind, { source: "单个源字段", sources: "多个源字段", constant: "固定值" })}
 ${input("target", "目标字段", f.target, { choices: names(cols.target), required: true, readonly: !!ctx.lockedTarget })}
 <div class="wide" id="sourceBox"></div></div>
 <section id="steps"></section>
 <section class="formgrid">
 ${select("dict", "字典映射", mode, { off: "不使用字典", inline: "内联字典", file: "外部 JSON 文件" })}
 ${select("on_unmapped", "字典未命中", f.on_unmapped || "error", { error: "报错", keep: "保留原值", default: "使用默认值" })}
 <div class="wide" id="dictBox"></div>
 ${valueInput("fallback", "默认值", f.default, true)}
 ${check("required", "必填，转换结果不能为 null", f.required)}
 </section>`,
    async (form) => {
      const target = val(form, "target");
      ensureUnique(t, target, "fields", i);
      const out = { target },
        k = val(form, "kind");
      out[k] =
        k === "constant" ? readValue(form, k) : k === "sources" ? list(val(form, k)) : val(form, k);
      put(out, "transforms", readSteps());
      if (out.transforms?.some((s, j) => defs[s.name]?.once && j !== out.transforms.length - 1))
        throw Error("请把一次性生成器移到最后");
      if (
        out.transforms?.some((s) => defs[s.name]?.once) &&
        cols.target.some((c) => c.name === target && c.parent)
      )
        throw Error("外键需要引用已有标识，请在关联步骤配置");
      const d = val(form, "dict");
      if (d !== "off") {
        if (d === "inline") out.dictionary = parse(val(form, "dictionary"), "字典");
        else out.dictionary_file = val(form, "dictionary_file");
        out.on_unmapped = val(form, "on_unmapped");
      }
      const fallback = readValue(form, "fallback");
      if (fallback !== undefined) out.default = fallback;
      if (enabled(form, "required")) out.required = true;
      await request("check-field", out);
      if (!form.isConnected) return;
      t.fields ??= [];
      if (i < 0) t.fields.push(out);
      else t.fields[i] = out;
      change();
    },
    "应用映射",
    "drawer",
  );
  function drawSource() {
    const k = val(form, "kind");
    $("#sourceBox", form).innerHTML =
      k === "constant"
        ? valueInput("constant", "固定值", f.constant)
        : input(k, k === "sources" ? "源字段列表" : "源字段", join(f[k]), {
            choices: sources,
            required: true,
            hint: k === "sources" ? "按顺序用逗号分隔多个字段，可用 concat 拼接。" : "",
          });
  }
  function drawDict() {
    const d = val(form, "dict");
    field(form, "on_unmapped").disabled = d === "off";
    $("#dictBox", form).innerHTML =
      d === "inline"
        ? area(
            "dictionary",
            "键值对",
            json(f.dictionary || { 0: false, 1: true }),
            "键为字符串，值保留 JSON 类型。",
          )
        : d === "file"
          ? input("dictionary_file", "字典路径", f.dictionary_file, {
              placeholder: "dictionaries/status.json",
              required: true,
            })
          : "";
  }
  field(form, "kind").onchange = drawSource;
  field(form, "dict").onchange = drawDict;
  drawSource();
  drawDict();
  const readSteps = transformsUI($("#steps", form), f.transforms || [], defs);
}

export const relTypes = {
  id_mapping: "ID 映射",
  self_reference: "自关联",
  deferred: "延迟回填",
  lookup: "查表取值 · 名称转 ID",
  constant: "常量",
  custom: "插件",
};
// A lookup compares raw source values with columns on a target-side reference table.
function lookupUI(box, form, ctx, rule, tasks, sources) {
  const q = rule.lookup || {};
  const tables = ctx.catalog?.[1]?.tables || [];
  const existing = q.conditions?.length
    ? q.conditions
    : [{ source: one(rule.source), target: q.match_field }];
  const terms = clone(existing);
  let columns = [],
    loaded = false,
    busy = false,
    failed = false;
  const choose = (key, title, v, values, placeholder, free = false) => {
    if (free || !values.length)
      return input(key, title, v, { placeholder, choices: values, required: true });
    const keys = values.map((x) =>
      typeof x === "string"
        ? [x, x]
        : [x.name, x.name + (x.pk ? " · 主键" : "") + "  " + (x.type || "")],
    );
    if (v && !keys.some(([k]) => k === v)) keys.push([v, v + " · 未找到"]);
    return select(key, title, v || "", Object.fromEntries([["", placeholder], ...keys]));
  };
  box.innerHTML = `<div class="wide lookup-box">
  <div class="lookup-title">${icon("search")}<b>在目标库中查找</b></div>
  ${choose("table", "关联表", q.table, tables, "请选择目标库中的表")}
  <div class="lookup-load" role="status"></div>
  <div id="conditions"></div>
  ${btn("more-match", "增加匹配条件", "plus", "ghost")}
  <div id="return"></div><div id="lookupTask"></div>
  <div id="lookupPreview" aria-live="polite"></div>
  </div>`;
  const table = field(form, "table");
  const name = (key, i) => (i ? key + i : key);
  function readRows() {
    return terms.map((_, i) => ({
      source: val(form, name("source", i)),
      target: val(form, name("match_field", i)),
    }));
  }
  function preview() {
    const endpoint = val(form, "table"),
      result = val(form, "return_field");
    const pairs = readRows();
    const summary = $("#lookupPreview", box);
    const dest = val(form, "target");
    if (!result || !dest || !endpoint || pairs.some((p) => !p.source || !p.target)) {
      summary.innerHTML = help(
        "例如用旧库的部门名称匹配部门表的名称列，取部门表主键写入新库。重名时可增加租户等匹配条件。",
      );
    } else {
      summary.innerHTML = help(
        "匹配 " +
          pairs.map((p) => p.source + " = " + endpoint + "." + p.target).join(" 且 ") +
          "，将 " +
          endpoint +
          "." +
          result +
          " 写入 " +
          dest +
          "。匹配多行时会报错。",
      );
    }
  }
  function conditions() {
    const holder = $("#conditions", box);
    holder.innerHTML = terms
      .map(
        (p, i) => `<div class="lookup-term">
      ${choose(name("source", i), i ? "附加源字段" : "旧库源字段", p.source, sources, "如部门名称", !ctx.cols.source.length)}
      <b>=</b>
      ${choose(name("match_field", i), "关联表匹配列", p.target, columns, "选择匹配列")}
      ${i ? tool("remove-match:" + i, "trash", "删除匹配条件", "danger") : ""}
    </div>`,
      )
      .join("");
    holder.querySelectorAll("button").forEach(
      (btn) =>
        (btn.onclick = () => {
          terms.splice(0, terms.length, ...readRows());
          terms.splice(Number(btn.dataset.do.split(":")[1]), 1);
          conditions();
          preview();
        }),
    );
  }
  $("[data-do=more-match]", box).onclick = () => {
    terms.splice(0, terms.length, ...readRows(), {});
    conditions();
    preview();
  };
  function returnField(v) {
    $("#return", box).innerHTML = choose(
      "return_field",
      "取哪一列写入目标字段",
      v,
      columns,
      "选择 ID 或其他返回列",
    );
  }
  function dependency() {
    const parents = tasks.filter((t) => t.id !== ctx.t.id && t.target.table === table.value);
    const options = Object.fromEntries(
      parents.map((t) => [t.id, "先执行 " + t.id + " · " + (t.name || t.target.table)]),
    );
    const parent = parents.find((t) => ctx.t.depends_on?.includes(t.id));
    $("#lookupTask", box).innerHTML = parents.length
      ? select(
          "lookup_task",
          "关联表数据来源",
          parent?.id || "",
          { "": "使用目标库已有数据", ...options },
          "若本次需要先迁移关联表，请选择前置任务。已声明的依赖请在任务设置中移除。",
        )
      : "";
  }
  let ticket = 0;
  async function load(initial = false) {
    const id = ++ticket,
      tableName = table.value;
    const status = $(".lookup-load", box);
    columns = [];
    loaded = false;
    busy = false;
    failed = false;
    if (!initial) {
      const prev = readRows();
      terms.forEach((p, i) => {
        p.source = prev[i].source;
        p.target = "";
      });
    }
    conditions();
    returnField(initial ? q.return_field : "");
    dependency();
    preview();
    status.textContent = "";
    if (!ctx.connection || !tableName) return;
    busy = true;
    status.textContent = "正在读取关联表字段…";
    try {
      const result = await request("columns", { connection: ctx.connection, target: tableName });
      if (ticket !== id || !table.isConnected) return;
      const pk = result.target.filter((c) => c.pk);
      terms.splice(0, terms.length, ...readRows());
      const current = val(form, "return_field");
      columns = result.target;
      loaded = true;
      conditions();
      returnField(current || (pk.length === 1 ? pk[0].name : ""));
      status.textContent = "";
      preview();
    } catch (e) {
      if (ticket === id && table.isConnected) {
        failed = true;
        status.textContent = e.message + "。请重新选择关联表。";
      }
    } finally {
      if (ticket === id) busy = false;
    }
  }
  table.onchange = () => load();
  box.oninput = preview;
  field(form, "target").oninput = preview;
  load(true);
  return () => {
    if (busy || failed) throw Error(busy ? "正在读取关联表，请稍候" : "未能读取关联表，请重新选择");
    const pairs = readRows();
    const tableName = val(form, "table"),
      result = val(form, "return_field");
    if (!tableName || !result || pairs.some((p) => !p.source || !p.target))
      throw Error("请填写关联表、匹配条件和返回列");
    if (
      loaded &&
      ![result, ...pairs.map((p) => p.target)].every((k) => columns.some((c) => c.name === k))
    )
      throw Error("匹配列或返回列不在当前关联表中");
    if (new Set(pairs.map((p) => p.target)).size !== pairs.length) throw Error("请勿重复选择同一匹配列");
    const lookup = { table: tableName, return_field: result };
    if (pairs.length === 1)
      return { source: pairs[0].source, lookup: { ...lookup, match_field: pairs[0].target } };
    return { lookup: { ...lookup, conditions: pairs } };
  };
}

export function editRelation(ctx, i, seed = {}) {
  const { t, cols, doc, defs, change } = ctx,
    r = clone(t.relations?.[i] || seed);
  const tasks = doc.tasks.filter((v, j) => v && doc.config.tasks[j].enabled !== false);
  const sources = names(cols.source).concat(t.expand ? [t.expand.output] : []);
  let readLookup;
  const form = dialog(
    i < 0 ? "添加关联规则" : "编辑关联规则",
    `<div class="formgrid">
 ${select("type", "关联方式", r.type || "id_mapping", relTypes)}
 ${input("target", "写入目标字段", r.target, { choices: names(cols.target), required: true, readonly: !!ctx.lockedTarget })}
 </div><section class="formgrid" id="match"></section><section class="formgrid" id="missing"></section>`,
    async (form) => {
      const type = val(form, "type"),
        target = val(form, "target");
      ensureUnique(t, target, "relations", i);
      const out = { type, target };
      if (type === "constant") out.constant = readValue(form, "constant");
      else {
        out.required = enabled(form, "required");
        out.on_missing = val(form, "on_missing");
        if (out.on_missing === "default") out.default = readValue(form, "fallback");
        if (type === "lookup") {
          Object.assign(out, readLookup());
        } else if (type === "custom") {
          out.name = val(form, "name");
          out.params = parse(val(form, "params"), "插件参数");
        } else {
          out.source = one(list(val(form, "source")));
          out.reference_task = val(form, "reference_task");
          put(out, "reference_field", val(form, "reference_field"));
          out.phase = val(form, "phase");
          if (val(form, "roots")) out.root_values = parse(val(form, "roots"), "根节点");
        }
      }
      await request("check-relation", out);
      if (!form.isConnected) return;
      const dependency = val(form, "lookup_task");
      if (type === "lookup" && dependency && !t.depends_on?.includes(dependency)) {
        (t.depends_on ??= []).push(dependency);
      }
      t.relations ??= [];
      if (i < 0) t.relations.push(out);
      else t.relations[i] = out;
      change();
    },
    "应用关联",
    "drawer",
  );
  function draw() {
    const type = val(form, "type"),
      box = $("#match", form);
    box.oninput = null;
    field(form, "target").oninput = null;
    const src = (v, hint) =>
      input("source", "本任务源字段", join(v), { choices: sources, required: true, hint });
    if (type === "constant") box.innerHTML = valueInput("constant", "常量", r.constant);
    else if (type === "custom")
      box.innerHTML =
        input("name", "插件名称", r.name, { required: true }) +
        area("params", "参数", json(r.params || {}));
    else if (type === "lookup") {
      readLookup = lookupUI(box, form, ctx, r, tasks, sources);
    } else {
      const self = type === "self_reference",
        ref = self ? t.id : r.reference_task;
      box.innerHTML =
        src(r.source, "按被引用任务的记录键顺序填写，逗号分隔") +
        select(
          "reference_task",
          "引用任务",
          ref,
          self ? [t.id] : { "": "请选择任务", ...items(tasks.map((x) => x.id)) },
        ) +
        '<div id="refFields" class="wide"></div>' +
        select(
          "phase",
          "解析阶段",
          type === "deferred"
            ? "deferred"
            : r.type === type
              ? r.phase || (self ? "deferred" : "immediate")
              : self
                ? "deferred"
                : "immediate",
          type === "deferred"
            ? { deferred: "延迟回填" }
            : { immediate: "立即解析", deferred: "延迟回填" },
        ) +
        input("roots", "根节点取值", json(r.root_values || (self ? [0, null] : [])).replace(/\n/g, ""), {
          placeholder: "[0, null]",
          hint: "JSON 数组，仅单列键生效",
        });
      function updateRef() {
        const parent = tasks.find((x) => x.id === val(form, "reference_task"));
        const pk = parent?.target.primary_key || [];
        const generated =
          parent?.fields
            ?.filter((f) => f.transforms?.some((s) => defs[s.name]?.once))
            .map((f) => f.target) || [];
        $("#refFields", form).innerHTML = select(
          "reference_field",
          "引用的目标列",
          r.reference_field || "",
          {
            "": pk.length === 1 ? "默认主键 · " + pk[0] : "请选择引用列",
            ...items([...pk, ...generated]),
          },
          parent
            ? "被引用任务的记录键为 " + join(parent.record_key || parent.source.primary_key)
            : "可引用主键或已持久化的生成字段。",
        );
      }
      field(form, "reference_task").onchange = updateRef;
      updateRef();
    }
    const miss = $("#missing", form);
    miss.innerHTML =
      type === "constant"
        ? ""
        : select("on_missing", "找不到关联时", r.on_missing || "error", {
            error: "报错",
            null: "写入 null",
            default: "使用默认值",
            skip_record: "跳过记录",
          }) +
          check("required", "空输入也按缺失处理", r.required !== false) +
          '<div class="wide" id="fallback"></div>';
    if (type !== "constant") {
      const toggle = () =>
        ($("#fallback", form).innerHTML =
          val(form, "on_missing") === "default"
            ? valueInput("fallback", "缺失时写入的目标值", r.default)
            : "");
      field(form, "on_missing").onchange = toggle;
      toggle();
    }
  }
  field(form, "type").onchange = draw;
  draw();
}

function filtersUI(form, filters, choices) {
  const ops = {
    eq: "等于",
    ne: "不等于",
    gt: "大于",
    ge: "大于等于",
    lt: "小于",
    le: "小于等于",
    in: "包含于数组",
    not_in: "不在数组内",
    is_null: "为空",
    is_not_null: "非空",
  };
  const box = $("#filters", form);
  let count = 0;
  function add(rule) {
    const i = count++,
      row = document.createElement("div");
    row.className = "part filter";
    const mode = typeof rule.value === "string" ? "string" : "json";
    row.innerHTML = `<div class="inline">${input("col" + i, "源字段", rule.field, { choices, required: true })}${select("op" + i, "条件", rule.operator || "eq", ops)}${tool("del-filter", "trash", "移除条件")}</div>
 <div class="inline">${select("kind" + i, "类型", mode, { json: "JSON 值", string: "文本" })}
 ${input("v" + i, "比较值", mode === "json" ? JSON.stringify(rule.value) : rule.value, { placeholder: "如 0、true 或 [1,2]" })}</div>`;
    box.append(row);
    const toggle = () => {
      row.lastElementChild.hidden = ["is_null", "is_not_null"].includes(val(form, "op" + i));
    };
    field(form, "op" + i).onchange = toggle;
    toggle();
    $("button", row).onclick = () => row.remove();
    row.read = () => {
      const op = val(form, "op" + i),
        result = { field: val(form, "col" + i), operator: op };
      if (!row.lastElementChild.hidden) {
        const raw = field(form, "v" + i).value;
        result.value = val(form, "kind" + i) === "json" ? parse(raw, "过滤值") : raw;
        if (["in", "not_in"].includes(op) && !Array.isArray(result.value))
          throw Error("包含条件请填写 JSON 数组");
      }
      return result;
    };
  }
  filters.forEach(add);
  $("[data-do=add-filter]", form).onclick = () => add({});
  return () => [...box.children].map((row) => row.read());
}

export function rulesDialog({ t, change }) {
  const v = t.validation || {};
  const keys = [
    ...new Set([
      ...t.target.primary_key,
      ...(t.fields || []).map((x) => x.target),
      ...(t.relations || []).map((x) => x.target),
    ]),
  ];
  dialog(
    "校验与核对规则",
    help("非空和长度在写入前检查。核对列默认全选，汇总用于金额等数值列。") +
      `<div class="scroll"><table class="rules"><thead><tr><th>目标字段</th><th>非空</th><th>最大长度</th><th>核对</th><th>汇总</th></tr></thead><tbody>${keys.map((k, i) => `<tr><td>${esc(k)}</td><td>${check("null" + i, "", v.not_null?.includes(k))}</td><td><input type="number" min="1" name="length${i}" value="${esc(v.max_length?.[k])}" placeholder="默认"></td><td>${check("compare" + i, "", !v.compare_fields || v.compare_fields.includes(k))}</td><td>${check("sum" + i, "", v.sum_fields?.includes(k))}</td></tr>`).join("")}</tbody></table></div>`,
    (f) => {
      const out = { ...v };
      const chosen = (prefix) => keys.filter((k, i) => enabled(f, prefix + i));
      const selected = chosen("compare");
      if (!selected.length) throw Error("请至少选择一个核对列");
      const lengths = keys.map((k, i) => [k, Number(val(f, "length" + i))]).filter(([, v]) => v > 0);
      if (lengths.length) out.max_length = Object.fromEntries(lengths);
      else delete out.max_length;
      put(out, "not_null", chosen("null"));
      put(out, "sum_fields", chosen("sum"));
      put(out, "compare_fields", selected.length === keys.length ? undefined : selected);
      t.validation = out;
      change();
    },
    "应用规则",
    "large",
  );
}

export function taskDialog(ctx, create, destination = 2) {
  const { doc, catalog, change } = ctx,
    t = create ? { source: {}, target: {} } : ctx.t,
    s = t.source,
    d = t.target;
  const strategy = d.id_strategy || {},
    opt = t.options || {};
  const form = dialog(
    create ? "新增迁移任务" : "配置迁移任务",
    `<div class="formgrid">
 ${input("id", "任务 ID", t.id, { required: true, readonly: !create, placeholder: "如 accounts" })}
 ${input("name", "显示名称", t.name, { placeholder: "如 账户迁移" })}
 ${input("deps", "前置依赖", join(t.depends_on), { choices: doc.config.tasks.map((r) => r.id).filter((id) => id !== t.id), hint: "多个任务 ID 用逗号分隔" })}
 ${check("active", "启用此任务", create || doc.config.tasks[doc.tasks.indexOf(t)]?.enabled !== false)}
 </div><section><h3>读取源数据</h3><div class="formgrid">
 ${select("type", "来源", s.type || "table", { table: "数据库表", sql: "SQL 文件" })}
 <div id="tableBox"></div>
 ${input("spk", "源主键", join(s.primary_key), { required: true, placeholder: "如 user_id", hint: "复合键用逗号分隔" })}
 ${input("cursor", "分页游标", join(s.cursor), { placeholder: "默认使用源主键" })}
 </div></section>
 <section><h3>写入目标表</h3><div class="formgrid">
 ${input("dst", "目标表", d.table, { required: true, choices: catalog?.[1].tables })}
 ${input("dpk", "目标主键", join(d.primary_key), { required: true, hint: "需与数据库实际主键一致" })}
 ${select("write", "写入模式", d.write_mode || "insert", { insert: "新增 · insert", update: "更新 · update", upsert: "新增或更新 · upsert" })}
 ${select("existing", "已有映射", d.on_existing_mapping || "skip", { skip: "跳过", update: "更新", error: "报错" })}
 <div id="conflict" class="wide"></div>
 ${select("strategy", "主键生成策略", strategy.type || "", { "": "逐列配置字段或关联", preserve: "保留旧值", uuid4: "随机 UUIDv4", uuid5: "确定性 UUIDv5", database: "数据库生成", lookup: "查找已有主键", custom: "插件" }, "字段已配置 UUIDv4 时请选择逐列配置。", true)}
 <div class="wide formgrid" id="strategy"></div>
 </div></section>
 <details><summary>过滤条件与执行选项</summary><div class="formgrid">
 <div class="wide"><div class="inline"><b>全部条件同时满足</b><div class="spacer"></div>${btn("add-filter", "添加条件", "plus")}</div><div id="filters"></div></div>
 ${input("batch", "每批行数", opt.batch_size, { type: "number", placeholder: "继承全局设置" })}
 ${select("error", "错误策略", opt.error_strategy || "", { "": "继承全局设置", stop: "遇错停止", skip_record: "跳过记录", quarantine: "隔离记录" })}
 </div></details>`,
    (form) => {
      const id = val(form, "id");
      if (!/^[\w.-]{1,128}$/.test(id) || [".", ".."].includes(id))
        throw Error("任务 ID 使用英文、数字、点、横线或下划线");
      if (create && doc.config.tasks.some((r) => r.id.toLowerCase() === id.toLowerCase()))
        throw Error("任务 ID 已存在");
      const out = clone(t);
      out.id = id;
      put(out, "name", val(form, "name"));
      put(out, "depends_on", list(val(form, "deps")));
      const type = val(form, "type");
      out.source = {
        type,
        [type === "table" ? "table" : "sql_file"]: val(form, "src"),
        primary_key: list(val(form, "spk")),
      };
      put(out.source, "cursor", list(val(form, "cursor")));
      put(out.source, "filters", readFilters());
      out.target = {
        table: val(form, "dst"),
        primary_key: list(val(form, "dpk")),
        write_mode: val(form, "write"),
        on_existing_mapping: val(form, "existing"),
      };
      if (val(form, "write") === "upsert") put(out.target, "conflict_keys", list(val(form, "conflict")));
      const method = val(form, "strategy");
      if (method) {
        const settings = { type: method };
        for (const k of ["source", "name", "namespace", "source_fields", "match_fields"])
          put(settings, k, k.endsWith("fields") ? list(val(form, "st_" + k)) : val(form, "st_" + k));
        out.target.id_strategy = settings;
      }
      const next = { ...opt };
      put(next, "batch_size", val(form, "batch") ? Number(val(form, "batch")) : undefined);
      put(next, "error_strategy", val(form, "error"));
      if (Object.keys(next).length) out.options = next;
      else delete out.options;
      if (!out.source.primary_key.length || !out.target.primary_key.length)
        throw Error("请指定源主键及目标主键");

      if (create) {
        doc.config.tasks.push({
          id,
          file: "mappings/ui/" + id + ".json",
          enabled: enabled(form, "active"),
        });
        doc.tasks.push(out);
      } else {
        doc.config.tasks[doc.tasks.indexOf(t)].enabled = enabled(form, "active");
        Object.assign(t, out);
        if (!out.options) delete t.options;
        if (!out.depends_on) delete t.depends_on;
        if (!out.name) delete t.name;
      }
      change(create ? doc.tasks.length - 1 : undefined, destination);
    },
    create ? "创建任务" : "应用设置",
    "large",
  );
  const readFilters = filtersUI(form, s.filters || [], create ? [] : names(ctx.cols.source));
  const tableBox = () => {
    $("#tableBox", form).innerHTML =
      val(form, "type") === "sql"
        ? input("src", "SQL 相对路径", s.sql_file, { required: true, placeholder: "sql/order.sql" })
        : input("src", "源表", s.table, { required: true, choices: catalog?.[0].tables });
  };
  const conflict = () =>
    ($("#conflict", form).innerHTML =
      val(form, "write") === "upsert"
        ? input("conflict", "冲突键", join(d.conflict_keys), { placeholder: "默认使用目标主键" })
        : "");
  const extra = () =>
    ($("#strategy", form).innerHTML =
      {
        preserve: input("st_source", "保留的源列", strategy.source, { placeholder: "默认第一列源主键" }),
        custom: input("st_name", "插件名", strategy.name, { required: true }),
        lookup: input("st_match_fields", "业务唯一键", join(strategy.match_fields), { required: true }),
        uuid5:
          input("st_namespace", "UUID 命名空间", strategy.namespace) +
          input("st_source_fields", "源字段", join(strategy.source_fields), {
            placeholder: "默认使用记录键",
          }),
      }[val(form, "strategy")] || "");
  field(form, "type").onchange = tableBox;
  field(form, "strategy").onchange = extra;
  field(form, "write").onchange = conflict;
  tableBox();
  extra();
  conflict();
  form.addEventListener("change", async (e) => {
    const source = e.target.name === "src",
      side = source ? "source" : "target";
    if (!catalog || !["src", "dst"].includes(e.target.name) || (source && val(form, "type") !== "table"))
      return;
    const name = e.target.value;
    if (!catalog[source ? 0 : 1].tables.includes(name)) return;
    try {
      const cols = await request("columns", { connection: ctx.connection, [side]: name });
      if (e.target.value === name)
        field(form, source ? "spk" : "dpk").value = join(
          cols[side].filter((c) => c.pk).map((c) => c.name),
        );
    } catch {
      /* Allow manual key input if metadata is unavailable. */
    }
  });
}
export function expandDialog({ t, cols, change }) {
  const ex = t.expand || {};
  dialog(
    "展开源记录",
    `<div class="formgrid">
 ${select("mode", "展开方式", ex.type || "", { "": "不展开", split: "分隔符拆分", json: "JSON 数组" })}
 ${input("source", "原始列", ex.source, { choices: names(cols.source) })}
 ${input("output", "临时输出列", ex.output, { placeholder: "legacy_role_id" })}
 ${input("separator", "分隔符", ex.separator ?? ",")}
 ${select("cast", "展开后的类型", ex.cast || "", { "": "保留原类型", int: "转整数", str: "转字符串" })}
 ${check("trim", "清除首尾空格", ex.trim !== false)}
 ${check("ignore_empty", "跳过空项", ex.ignore_empty !== false)}
 ${check("distinct", "去重", ex.distinct !== false)}
 ${input("key", "记录键", join(t.record_key || t.source.primary_key), { wide: true, hint: "用逗号分隔。启用展开后自动补充临时输出列。" })}</div>`,
    (f) => {
      const mode = val(f, "mode"),
        keys = list(val(f, "key")),
        output = val(f, "output");
      if (mode) {
        if (!output || !val(f, "source") || !field(f, "separator").value)
          throw Error("请填写原始列、临时列和分隔符");
        t.expand = {
          type: mode,
          source: val(f, "source"),
          output,
          separator: field(f, "separator").value,
          trim: enabled(f, "trim"),
          ignore_empty: enabled(f, "ignore_empty"),
          distinct: enabled(f, "distinct"),
        };
        put(t.expand, "cast", val(f, "cast"));
        if (!keys.includes(output)) keys.push(output);
      } else delete t.expand;
      put(
        t,
        "record_key",
        keys.filter((k) => k !== ex.output || (mode && k === output)),
      );
      change();
    },
  );
}
export function projectDialog({ doc, change }) {
  const c = doc.config,
    d = c.defaults || {};
  dialog(
    "迁移方案设置",
    `<div class="formgrid">
 ${input("name", "方案名称", c.name, { required: true })}
 ${input("ns", "命名空间", c.namespace, { required: true, hint: "隔离 ID 映射与断点。重跑时请保持一致。" })}
 ${input("batch", "每批行数", d.batch_size ?? 1000, { type: "number", required: true })}
 ${input("workers", "并行任务数", d.max_workers ?? 1, { type: "number", hint: "1 至 10，SQLite 目标始终串行" })}
 ${select("error", "异常处理", d.error_strategy || "stop", { stop: "遇错停止", skip_record: "跳过异常记录", quarantine: "隔离异常记录" })}
 ${check("checkpoint", "保存断点", d.enable_checkpoint !== false)}
 ${area("desc", "方案说明", c.description || "", "", 2)}</div>
 ${help("全局配置文件位于 " + doc.path)}`,
    (f) => {
      const batch_size = Number(val(f, "batch")),
        max_workers = Number(val(f, "workers"));
      if (
        !Number.isInteger(batch_size) ||
        batch_size < 1 ||
        !Number.isInteger(max_workers) ||
        max_workers < 1 ||
        max_workers > 10
      )
        throw Error("请检查批次与并行数");
      c.name = val(f, "name");
      c.namespace = val(f, "ns");
      c.description = val(f, "desc");
      c.defaults = {
        ...d,
        batch_size,
        max_workers,
        error_strategy: val(f, "error"),
        enable_checkpoint: enabled(f, "checkpoint"),
      };
      change();
    },
  );
}
export function connectionDialog(connect) {
  const form = dialog(
    "本次数据库连接",
    help("凭据仅在本地服务内存中使用，关闭服务后清除。要与终端共用连接，请在 .env 中配置。") +
      ["source", "target"]
        .map(
          (k, i) =>
            `<section><h3>${i ? "目标库" : "源库"}</h3>${select(k + "driver", "数据库类型", "sqlite", { sqlite: "SQLite", "mysql+pymysql": "MySQL", "postgresql+psycopg": "PostgreSQL" })}<div class="formgrid" id="${k}Info"></div></section>`,
        )
        .join(""),
    async (f) => {
      const session = {};
      for (const k of ["source", "target"])
        session[k] = Object.fromEntries(
          ["driver", "host", "port", "database", "username", "password"].map((p) => [
            p,
            p === "password" ? field(f, k + p)?.value : val(f, k + p),
          ]),
        );
      await connect({ session });
    },
    "测试并使用",
    "large",
  );
  for (const k of ["source", "target"]) {
    const draw = () => {
      const d = val(form, k + "driver"),
        sqlite = d === "sqlite";
      $("#" + k + "Info", form).innerHTML =
        (sqlite
          ? ""
          : input(k + "host", "主机", "127.0.0.1", { required: true }) +
            input(k + "port", "端口", d === "mysql+pymysql" ? 3306 : 5432, {
              type: "number",
              required: true,
            }) +
            input(k + "username", "用户名", "", { required: true }) +
            input(k + "password", "密码", "", { type: "password" })) +
        input(k + "database", sqlite ? "已有 SQLite 文件路径" : "数据库名称", "", {
          wide: true,
          required: true,
        });
    };
    field(form, k + "driver").onchange = draw;
    draw();
  }
}

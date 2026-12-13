# 数据库迁移工具 · JSON 字段配置手册

[JSON 版](field-config.json) · [完整用户任务](#example) · [本地演练](#demo) · [常见问题](#faq) · [示例文件](#files)

本文件是配置参考。运行时请把完整任务保存为单独的 JSON 文件，或把示例中的配置片段放进对应位置。手册中的中文说明键不能写入任务。

位置中的 [] 表示数组内的一项，点号表示嵌套层级。例如 fields[].transforms[].params 表示某个字段中某一步转换的参数对象。表格的示例只给出当前属性的值。

文件使用 UTF-8 和标准 JSON 语法。键名区分大小写。不要写注释、重复键、尾随逗号或未定义的属性。可选项通常直接省略，显式 null 只适用于允许空值的配置。

<a id="index"></a>
## 按配置位置查阅

| 章节 | 配置位置 |
| --- | --- |
| [1. 每个目标列如何赋值](#fields) | `fields[]` |
| [2. 自增编号、独立 UUID 与外键](#uuid) | `fields[].transforms[] / relations[]` |
| [3. 配置转换顺序与参数](#transform) | `fields[].transforms[]` |
| [4. 任务文件顶层](#task) | `单个任务 JSON` |
| [5. 选择表、SQL 与游标](#source) | `source` |
| [6. 过滤条件与 10 种运算符](#filter) | `source.filters[]` |
| [7. 写入方式与重复迁移](#target) | `target` |
| [8. 单列主键的六种策略](#strategy) | `target.id_strategy` |
| [9. 关联列与缺失策略](#relation) | `relations[]` |
| [10. ID 映射、树结构和延迟回填](#reference) | `relations[] · id_mapping / self_reference / deferred` |
| [11. 按目标表业务键查找](#lookup) | `relations[] · lookup` |
| [12. 常量关系和自定义关系](#other) | `relations[] · constant / custom` |
| [13. 把一行展开为多条记录](#expand) | `expand / record_key` |
| [14. 钩子与写入处理器](#hooks) | `hooks / handler` |
| [15. 写入检查与迁移核对](#validation) | `validation` |
| [16. 全局文件与路径规则](#migration) | `migration.json` |
| [17. 登记任务文件](#tasks) | `migration.json → tasks[]` |
| [18. 迁移状态表](#metadata) | `migration.json → metadata` |
| [19. 批次、并发、失败处理和撤销](#options) | `migration.json → defaults / 任务 → options` |
| [20. 设置自动重试](#retry) | `defaults.retry / options.retry` |

<a id="example"></a>
## 从自增用户编号迁移到 UUIDv4

1. 先看用户任务。旧库 old_user.user_id 是递增整数，继续用于识别源行和分页。新库 sys_user.id 由 fields 中的 uuid4 单独生成。保留旧编号时，再把同一源列映射到另一个整数列即可。
2. 为关联列选择取值方式。用户的 department_id 从 department 的映射读取。订单中的 user_id 同样读取 user 生成的主键。独立生成多个标识和指定引用列的写法见第 2 节。
3. 配置自己的任务时，先建好目标表，替换源表、目标表和每一项列名。把任务文件登记在 configs/migration.json 的 tasks 数组，确保 id 一致。自定义连接放在 .env 中。
4. 先用 plan 看依赖，再用 validate 检查表结构，用 run --dry-run 试算。确认结果后再运行 run 和 verify。连接自己的数据库时去掉 --demo，并先在测试副本中执行。

### 完整任务文件

[configs/mappings/system/user.json](../configs/mappings/system/user.json)

```json
{
  "$schema": "../../schemas/task.schema.json",
  "id": "user",
  "name": "用户数据迁移",
  "description": "旧系统用户迁移至新系统用户表",
  "depends_on": ["department"],
  "source": {
    "type": "table",
    "table": "old_user",
    "primary_key": ["user_id"],
    "cursor": ["user_id"],
    "filters": [{"field": "is_del", "operator": "eq", "value": 0}]
  },
  "target": {
    "table": "sys_user",
    "primary_key": ["id"],
    "write_mode": "insert",
    "on_existing_mapping": "skip"
  },
  "fields": [
    {
      "source": "user_name",
      "target": "username",
      "required": true,
      "transforms": [{"name": "trim"}]
    },
    {
      "source": "real_name",
      "target": "display_name",
      "transforms": [{"name": "trim"}],
      "default": "未知用户"
    },
    {"source": "mobile", "target": "phone", "transforms": [{"name": "normalize_phone"}]},
    {
      "source": "sex",
      "target": "gender",
      "dictionary": {"0": "FEMALE", "1": "MALE"},
      "on_unmapped": "default",
      "default": "UNKNOWN"
    },
    {
      "source": "state",
      "target": "enabled",
      "dictionary_file": "dictionaries/status.json",
      "on_unmapped": "error"
    },
    {"source": "create_time", "target": "created_at", "transforms": [{"name": "to_datetime"}]},
    {"target": "source_type", "constant": "LEGACY_SYSTEM"},
    {"source": "user_id", "target": "id", "transforms": [{"name": "uuid4"}]}
  ],
  "relations": [
    {
      "type": "id_mapping",
      "source": "dept_id",
      "target": "department_id",
      "reference_task": "department",
      "required": false,
      "on_missing": "error"
    }
  ],
  "hooks": {"before_transform": [], "after_transform": ["user_enrichment"], "before_write": []},
  "validation": {"not_null": ["username"], "max_length": {"username": 100, "phone": 30}},
  "options": {"batch_size": 1000, "error_strategy": "stop"}
}
```

### 用一条源记录核对结果

```json
{
  "user_id": 1,
  "user_name": " test1 ",
  "real_name": null,
  "dept_id": 1,
  "sex": 1,
  "state": 1,
  "mobile": " 000-000 ",
  "create_time": "2024-01-01 00:00:00",
  "role_ids": "1, 2,2,",
  "is_del": 0,
  "dept_name": "开发组"
}
```

| 目标列或关联表 | 预期结果 |
| --- | --- |
| id | 新生成的 36 字符 UUIDv4。同一源记录再次迁移时沿用已提交的标识。 |
| username | 去除首尾空白得到 "test1"。 |
| display_name | real_name 为 null，使用默认值 "未知用户"。 |
| phone | 清理空白和连字符后保留字符串 "000000"。 |
| gender | 整数 1 通过内联字典得到 "MALE"。 |
| enabled | 整数 1 通过外部字典得到布尔值 true。 |
| created_at | 将创建时间转换为日期时间值 2024-01-01 00:00:00。 |
| source_type | 写入常量 "LEGACY_SYSTEM"。 |
| department_id | 读取旧部门 1 对应的开发组 UUID，与 sys_department.id 一致。 |
| sys_user_role | 另一个任务展开 role_ids，去重后写入角色 1 和 2 的两条关联，均复用此用户的 UUID。 |

<a id="demo"></a>
### 本地演练

在项目根目录执行。第二条命令只用于首次创建演示库。如果 demo 目录已有两份示例库，请跳过它。--demo 仅使用本地演示库。

```powershell
uv sync --locked
uv run migrate demo
uv run migrate --demo plan --task user --with-dependencies
uv run migrate --demo validate
uv run migrate --demo run --dry-run
uv run migrate --demo run
uv run migrate --demo verify
```

首次全量运行写入 11 行，包括 2 个部门、2 个角色、2 个用户、3 条用户角色关联及 2 笔订单。verify 的五个任务均应返回 ok=true，订单合计 3.69。再次全量运行应跳过 11 行。

<a id="fields"></a>
## 1. 每个目标列如何赋值

`fields[]` · [返回目录](#index)

在任务的 fields 数组里，每个对象给一个目标列赋值。一个源列可以重复使用。source、sources、constant 三选一。目标列必须唯一，不能再由 relations 或 target.id_strategy 赋值。

| 配置项 | 类型 | 必填条件 | 省略时 | 示例值 | 用法 |
| --- | --- | --- | --- | --- | --- |
| `source` | 非空字符串 | 三选一 | 未选用 | `"user_name"` | 填写源表列名、SQL 结果别名或 expand.output。取当前记录的单个值。字段名拼错会在 validate 阶段报错，default 不能补救不存在的列。 |
| `sources` | 非空字符串数组 | 三选一 | 未选用 | `["province", "city"]` | 按数组顺序读取多个值，第一步转换收到的是列表。合成地址时先用 concat，直接写普通文本列不会自动拼接。 |
| `constant` | 任意 JSON 值 | 三选一 | 未选用 | `"LEGACY_SYSTEM"` | 对每一行使用同一个值。显式写 null 也算选择了此输入。数字、布尔值与字符串应按目标列类型填写。 |
| `target` | 非空字符串 | 必填 | 无 | `"username"` | 要写入的目标表列名。若希望使用数据库的列默认值，应省略整条字段映射，显式写入 null 会提交空值。 |
| `required` | 布尔值 | 可选 | false | `true` | 应用转换与默认值后仍为 null 则报 REQUIRED。空字符串、0 和 false 可以通过此检查。要拒绝空白文本，请增加校验器。 |
| `default` | 任意 JSON 值 | on_unmapped 为 default 时必填 | null | `"未知用户"` | 转换后为 null 时使用。on_unmapped 设为 default 时必须显式配置，字典未命中时此值会先进入转换链。普通的最终兜底值不再执行转换。 |
| `dictionary` | 对象 | 可选 | 不查字典 | `{"0": false, "1": true}` | 键必须是字符串。非空输入先用 Python str 转成键查找，输出保持 JSON 类型。例如整数 1 匹配键 "1"，布尔 true 匹配键 "True"。与 dictionary_file 互斥。 |
| `dictionary_file` | 非空字符串 | 可选 | 不读外部字典 | `"dictionaries/status.json"` | 填写相对全局配置目录的 JSON 文件路径。文件顶层须为对象，启动加载一次。多个任务可引用同一文件。 |
| `on_unmapped` | 字符串 | 可选 | error | `"default"` | 仅在非空输入未命中字典时生效。error 报 UNMAPPED_VALUE，keep 将原值传给下一步，default 使用配置的默认值。null 直接跳过查字典。 |
| `transforms` | 对象数组 | 可选 | [] | `[{"name": "trim"}, {"name": "lowercase"}]` | 按数组顺序串联转换，上一项输出作为下一项输入。uuid4 等一次性生成器必须放在最后。 |

三个独立映射可放在同一个 fields 数组中。旧编号 42 保留为整数，同时生成新主键。这里假定目标表具有这三列。

```json
[
  {"source": "legacy_no", "target": "asset_uid", "transforms": [{"name": "uuid4"}]},
  {"source": "legacy_no", "target": "legacy_no"},
  {"target": "source_type", "constant": "LEGACY_SYSTEM"}
]
```

合并地址。输入 ["浙江", null, "西湖区"] 得到“浙江 西湖区”。

```json
{
  "sources": ["province", "city", "district"],
  "target": "full_address",
  "transforms": [{"name": "concat", "params": {"separator": " ", "ignore_null": true}}]
}
```

外部字典文件 configs/dictionaries/status.json 的全部内容。

```json
{"0": false, "1": true}
```

在 fields 中使用上面的文件。源值 0 输出布尔 false，源值 9 将报错。

```json
{
  "source": "state",
  "target": "enabled",
  "dictionary_file": "dictionaries/status.json",
  "on_unmapped": "error"
}
```

- 普通列的处理顺序为取输入、查字典、依次转换、应用空值默认值、检查必填。遇到已保存的一次性生成字段时直接读取旧映射。
- 假设字典只包含键 "1"，on_unmapped 选 default，默认值设为 "unknown"，转换器使用 uppercase。源值为 9 时，默认值先进入转换器，输出 "UNKNOWN"。源值为 null 时，转换后再取默认值，输出 "unknown"。
- 例如 trim 将三个空格变成空字符串，default 不会替换它。示例中的 user_enrichment 会把空显示名改成用户名。

<a id="uuid"></a>
## 2. 自增编号、独立 UUID 与外键

`fields[].transforms[] / relations[]` · [返回目录](#index)

旧整数继续承担源主键和分页游标的职责。只对需要新标识的目标列添加 uuid4。引用已有实体的外键应读取父任务映射，不要再生成随机数。

任务 asset 的字段片段。asset_uid 是主键，public_uid 是另一个独立的唯一列。两个值都来自同一条源记录，但各自独立生成。

```json
{
  "fields": [
    {"source": "serial_no", "target": "asset_uid", "transforms": [{"name": "uuid4"}]},
    {
      "source": "serial_no",
      "target": "public_uid",
      "transforms": [{"name": "uuid4", "params": {"format": "hex"}}]
    }
  ]
}
```

子任务的关联片段。old_asset_no 存放父任务的旧 serial_no。两列分别读取父任务保存的两个标识。

```json
{
  "relations": [
    {
      "type": "id_mapping",
      "source": "old_asset_no",
      "target": "asset_id",
      "reference_task": "asset",
      "reference_field": "asset_uid"
    },
    {
      "type": "id_mapping",
      "source": "old_asset_no",
      "target": "public_key",
      "reference_task": "asset",
      "reference_field": "public_uid"
    }
  ]
}
```

- 第一例假设父任务的 record_key 为 ["serial_no"]，target.primary_key 为 ["asset_uid"]。public_uid 作为外键目标时需要唯一约束。两端列的长度和格式要一致。
- 旧值 0 会生成 UUID。输入为 null 时 uuid4 返回 null。需要给每行生成新标识时建议选非空且稳定的源主键作为输入。
- 同一 namespace、任务 ID、record_key 与目标列对应一个已提交的标识。不同记录即使输入值相同也独立生成。模拟生成的值不会保存。
- 映射与业务数据同批提交。重跑、重试和核对复用已保存的标识。写入前的 Hook 不能改写生成值。已有映射缺少新加的生成列时，更新或核对会报 MISSING_GENERATED_VALUE，需先规划回填。
- 生成草稿可多次传入 --uuid4-field 选择目标列。长度为 32 的文本列自动使用 hex。草稿需人工核对并去掉 draft 标志。
- 创建演示库后可执行 `uv run migrate --demo mapping generate --source-table old_user --target-table sys_user --uuid4-field id --output configs/mappings/user.draft.json`。输出路径必须是新文件。请根据实际情况补齐普通字段、关联和转换规则。
- 目标列已声明为数据库外键时，validate 会拒绝为它生成新 UUID。先为被引用的实体生成标识，再用 relations 读取。

<a id="transform"></a>
## 3. 配置转换顺序与参数

`fields[].transforms[]` · [返回目录](#index)

每一步是一个 JSON 对象。name 选择函数，params 按参数名传值。下表之后的转换器示例均为数组中的单个元素。

| 配置项 | 类型 | 必填条件 | 省略时 | 示例值 | 用法 |
| --- | --- | --- | --- | --- | --- |
| `name` | 非空字符串 | 必填 | 无 | `"split"` | 必须是已注册的转换器名，区分大小写。插件由 plugins/__init__.py 显式导入。 |
| `params` | 对象 | 可选 | {} | `{"separator": ",", "index": 1}` | 只传该转换器声明的参数。不要把 value 写进 params，输入由引擎提供。plan 检查参数名，实际取值需通过模拟验证。 |

字段链示例。源值 "120.1234,30.5678" 先拆出第二段，再按四位小数处理。

```json
{
  "source": "location",
  "target": "latitude",
  "transforms": [
    {"name": "split", "params": {"separator": ",", "index": 1}},
    {"name": "to_decimal", "params": {"scale": 4}}
  ]
}
```

- 除 concat 外，下列内置转换器和示例插件对 null 均返回 null。concat 需要可迭代的输入，建议与 sources 配合。
- normalize_phone 和 normalize_legacy_username 来自 plugins/user.py。其他名称由引擎注册。自定义转换器的参数取决于插件函数的签名。
- 新增转换器时，从 db_migrator.core.registry 导入 register_transform，按 plugins/user.py 的方式注册函数并在 plugins/__init__.py 中导入模块。函数的首个参数是输入值，其余关键字参数来自 params。
- 若自定义生成器使用 generate_once=True，结果会随 ID 映射保存，并可通过 reference_field 读取。此类转换必须位于最后一步，只应用于适合保存在元数据表中的标识。

[`uuid4`](#fn-uuid4) · [`trim`](#fn-trim) · [`lowercase`](#fn-lowercase) · [`uppercase`](#fn-uppercase) · [`concat`](#fn-concat) · [`split`](#fn-split) · [`to_int`](#fn-to_int) · [`to_decimal`](#fn-to_decimal) · [`to_bool`](#fn-to_bool) · [`parse_json`](#fn-parse_json) · [`parse_datetime`](#fn-parse_datetime) · [`normalize_phone`](#fn-normalize_phone) · [`normalize_legacy_username`](#fn-normalize_legacy_username) · [`to_datetime`](#fn-to_datetime)

<a id="fn-uuid4"></a>
### `uuid4`

任意非空值 → UUIDv4 字符串。每条记录、每个目标列独立生成。原生 UUID 列会按目标类型转换。

示例效果　`0 → 新 UUIDv4，例如 6ed4c7ac84ec49d48d91574b1e76cfc1`

```json
{"name": "uuid4", "params": {"format": "hex"}}
```

| 配置项 | 类型 | 必填条件 | 省略时 | 示例值 | 用法 |
| --- | --- | --- | --- | --- | --- |
| `format` | 字符串 | 可选 | canonical | `"hex"` | canonical 带连字符，需原生 UUID 或至少 36 位文本列。hex 为无连字符的 32 位文本，不能用于原生 UUID 列。 |

<a id="fn-trim"></a>
### `trim`

可转字符串的值 → 字符串。删除首尾空白，保留内部空白。

示例效果　`  Alice  → Alice`

```json
{"name": "trim"}
```

<a id="fn-lowercase"></a>
### `lowercase`

可转字符串的值 → 字符串。转小写。要去空格请在前面加 trim。

示例效果　`ABC → abc`

```json
{"name": "lowercase"}
```

<a id="fn-uppercase"></a>
### `uppercase`

可转字符串的值 → 字符串。转大写，数字不变。

示例效果　`ab9 → AB9`

```json
{"name": "uppercase"}
```

<a id="fn-concat"></a>
### `concat`

列表，通常由 sources 提供 → 字符串。按给定顺序连接元素，空字符串会保留。

示例效果　`["甲", null, "乙"] → 甲-乙`

```json
{"name": "concat", "params": {"separator": "-", "ignore_null": true}}
```

| 配置项 | 类型 | 必填条件 | 省略时 | 示例值 | 用法 |
| --- | --- | --- | --- | --- | --- |
| `separator` | 字符串 | 可选 | "" | `"-"` | 放在相邻元素之间的分隔符。 |
| `ignore_null` | 布尔值 | 可选 | true | `true` | true 跳过 null。false 会把 null 转成文本 None。 |

<a id="fn-split"></a>
### `split`

字符串 → 字符串。只取一段。分隔符不能为空，索引越界将导致转换失败。需要生成多行时使用 expand。

示例效果　`A,B → B`

```json
{"name": "split", "params": {"separator": ",", "index": 1}}
```

| 配置项 | 类型 | 必填条件 | 省略时 | 示例值 | 用法 |
| --- | --- | --- | --- | --- | --- |
| `separator` | 非空字符串 | 可选 | "," | `","` | 按完整分隔字符串切分。 |
| `index` | 整数 | 可选 | 0 | `1` | 从 0 开始计数，1 取第二段，-1 取最后一段。 |

<a id="fn-to_int"></a>
### `to_int`

整数、数字或整数字符串 → 整数。调用 int。小数型数字会向零截断，字符串 "1.2" 会失败。不要用来保留前导零。

示例效果　`"007" → 7`

```json
{"name": "to_int"}
```

<a id="fn-to_decimal"></a>
### `to_decimal`

数字或十进制字符串 → Decimal。先乘系数，再按小数位量化。拒绝非有限数。金额建议使用十进制字符串表达系数。

示例效果　`123 → 1.23`

```json
{"name": "to_decimal", "params": {"factor": "0.01", "scale": 2}}
```

| 配置项 | 类型 | 必填条件 | 省略时 | 示例值 | 用法 |
| --- | --- | --- | --- | --- | --- |
| `factor` | 十进制字符串或数字 | 可选 | "1" | `"0.01"` | 单位换算倍率，例如把分转成元。 |
| `scale` | 整数或 null | 可选 | null | `2` | 指定小数位数。省略时不量化，指定时使用当前 Decimal 上下文的舍入规则。 |

<a id="fn-to_bool"></a>
### `to_bool`

布尔、0、1 或相应字符串 → 布尔值。去除首尾空白并转小写。只接受 1、true、0、false 四种文本形式。其他编码请先用字典。

示例效果　`" False " → false`

```json
{"name": "to_bool"}
```

<a id="fn-parse_json"></a>
### `parse_json`

JSON 字符串或已解析的值 → JSON 对应的值。字符串按 JSON 解析，非字符串原样返回。非法 JSON 会失败。此转换仍输出一行。

示例效果　`"[1,2]" → [1,2]`

```json
{"name": "parse_json"}
```

<a id="fn-parse_datetime"></a>
### `parse_datetime`

时间字符串或 datetime → datetime。解析日期时间。已带时区的值保留原时区信息，再按需转换。

示例效果　`2026-01-01 08:00:00 → 2026-01-01 00:00:00+00:00`

```json
{
  "name": "parse_datetime",
  "params": {
    "format": "%Y-%m-%d %H:%M:%S",
    "source_timezone": "Asia/Shanghai",
    "target_timezone": "UTC"
  }
}
```

| 配置项 | 类型 | 必填条件 | 省略时 | 示例值 | 用法 |
| --- | --- | --- | --- | --- | --- |
| `format` | 字符串或 null | 可选 | null | `"%Y-%m-%d %H:%M:%S"` | 指定 Python strptime 格式。省略时按 ISO 格式解析。 |
| `source_timezone` | 时区名或 null | 可选 | null | `"Asia/Shanghai"` | 输入不含时区时附加此时区，已有时区时不覆盖。 |
| `target_timezone` | 时区名或 null | 可选 | null | `"UTC"` | 将带时区的时间换算到指定时区。输入无时区且缺少 source_timezone 时会报错。 |

<a id="fn-normalize_phone"></a>
### `normalize_phone`

可转字符串的值 → 字符串或 null。示例插件。去掉空白和半角连字符，清洗后为空则返回 null。不会验证号码是否合法。

示例效果　`" 010-123 " → "010123"`

```json
{"name": "normalize_phone"}
```

<a id="fn-normalize_legacy_username"></a>
### `normalize_legacy_username`

可转字符串的值 → 字符串。示例插件。去首尾空白、转小写，再追加到前缀后。

示例效果　`" Alice " → legacy_alice`

```json
{"name": "normalize_legacy_username", "params": {"prefix": "legacy_"}}
```

| 配置项 | 类型 | 必填条件 | 省略时 | 示例值 | 用法 |
| --- | --- | --- | --- | --- | --- |
| `prefix` | 字符串 | 可选 | "" | `"legacy_"` | 原样添加在清洗后的用户名之前。 |

<a id="fn-to_datetime"></a>
### `to_datetime`

时间字符串或 datetime → datetime。parse_datetime 的别名，使用相同参数、默认值和时区规则。

示例效果　`2026-01-01 08:00:00 → 2026-01-01 00:00:00+00:00`

```json
{
  "name": "to_datetime",
  "params": {
    "format": "%Y-%m-%d %H:%M:%S",
    "source_timezone": "Asia/Shanghai",
    "target_timezone": "UTC"
  }
}
```

| 配置项 | 类型 | 必填条件 | 省略时 | 示例值 | 用法 |
| --- | --- | --- | --- | --- | --- |
| `format` | 字符串或 null | 可选 | null | `"%Y-%m-%d %H:%M:%S"` | 指定 Python strptime 格式。省略时按 ISO 格式解析。 |
| `source_timezone` | 时区名或 null | 可选 | null | `"Asia/Shanghai"` | 输入不含时区时附加此时区，已有时区时不覆盖。 |
| `target_timezone` | 时区名或 null | 可选 | null | `"UTC"` | 将带时区的时间换算到指定时区。输入无时区且缺少 source_timezone 时会报错。 |

<a id="task"></a>
## 4. 任务文件顶层

`单个任务 JSON` · [返回目录](#index)

一个任务描述一种输出记录。一个源表可用于多个任务。把当前任务加入全局 tasks 数组后，使用任务 ID 选择和引用它。表中“示例”只展示该属性的值，各行可以来自不同任务。

| 配置项 | 类型 | 必填条件 | 省略时 | 示例值 | 用法 |
| --- | --- | --- | --- | --- | --- |
| `$schema` | 字符串 | 可选 | 无 | `"../../schemas/task.schema.json"` | 给编辑器提供任务配置提示。相对路径从当前任务文件计算。引擎按内置模型验证，不会下载这里的文件。 |
| `id` | 标识符 | 必填 | 无 | `"user"` | 必须与全局 tasks[].id 完全一致。用于依赖、映射、断点与 --task。修改 id会改变映射归属。 |
| `name` | 字符串 | 可选 | 空字符串 | `"用户迁移"` | 便于维护人员识别的名称。任务引用使用 id。 |
| `description` | 字符串 | 可选 | 空字符串 | `"排除已删除的用户"` | 记录数据范围、排除条件、单位换算等业务约定。 |
| `draft` | 布尔值 | 可选 | false | `true` | mapping generate 生成的草稿为 true。启用的任务若仍为草稿，加载会失败。核实所有列后改为 false 或删除本项。 |
| `depends_on` | 标识符数组 | 可选 | [] | `["department"]` | 列出当前任务所需的已启用前置任务。即时 ID 引用会自动补依赖，lookup 和插件涉及的依赖需主动声明。循环依赖会报错。 |
| `source` | 对象 | 必填 | 无 | `{"table": "old_user", "primary_key": ["user_id"]}` | 指定源表或查询、源行唯一键、分页游标和过滤条件。 |
| `target` | 对象 | 必填 | 无 | `{"table": "sys_user", "primary_key": ["id"]}` | 指定目标表、实际主键、写入方式及已有映射的处理方式。 |
| `fields` | 字段对象数组 | 可选 | [] | `[{"source": "user_name", "target": "username"}]` | 用于字段复制、重命名、常量、字典、转换和新标识生成。关联表可仅用 relations 赋值。 |
| `relations` | 关系对象数组 | 可选 | [] | `[{"type": "constant", "target": "tenant_id", "constant": 1}]` | 在普通字段与主键计算后补充关联列，支持 ID 映射、目标库查找、常量与插件。 |
| `expand` | 对象或 null | 可选 | 不展开 | `{"type": "split", "source": "role_ids", "output": "role_no"}` | 把一行中的列表展开为多行。使用时需要配套的 record_key。 |
| `record_key` | 非空列名数组 | 展开时必填 | source.primary_key | `["user_id", "role_no"]` | 标识每条输出对应的源记录。必须包含全部源主键及展开后的列。用稳定的源列，顺序也决定其他任务如何引用此键。 |
| `hooks` | 对象 | 可选 | 三个阶段均为空 | `{"after_transform": ["user_enrichment"]}` | 按阶段调用已注册函数对源行或目标行做处理。 |
| `validation` | 对象 | 可选 | 各项规则为空 | `{"not_null": ["username"]}` | 补充业务约束，并选择 verify 的比对列和汇总列。实际表约束仍然有效。 |
| `handler` | 非空字符串或 null | 可选 | 不调用 | `"save_profile"` | 填写 register_handler 注册名。普通写入完成后，按行在同一目标事务中调用 (connection, source, target)。示例名称需自行注册。 |
| `options` | 对象 | 可选 | 继承全局 defaults | `{"batch_size": 500}` | 仅覆盖当前任务显式填写的项。retry 内部也按项覆盖。max_workers 只能放在全局 defaults。 |

- 标识符最长 128 个字符，只含英文字母、数字、点、下划线或短横线。字段名和表名按数据库实际名称填写。
- 任务处理顺序为读源行、before_transform、展开、检查历史映射、字段转换、主键策略、即时关系、after_transform、校验、before_write、再校验、写入、handler。延迟关系在主任务执行完毕后回填。

<a id="source"></a>
## 5. 选择表、SQL 与游标

`source` · [返回目录](#index)

游标决定下一批从哪里开始，源主键决定哪条源记录被迁移。过滤后的主键与游标组合都应唯一且非空，迁移期间应保持稳定。

| 配置项 | 类型 | 必填条件 | 省略时 | 示例值 | 用法 |
| --- | --- | --- | --- | --- | --- |
| `type` | 字符串 | 可选 | table | `"sql"` | table 用 SQLAlchemy 反射单表，sql 读取独立查询文件。只填写该类型对应的一种来源。 |
| `table` | 非空字符串 | type 为 table 时必填 | 无 | `"old_user"` | 填写源库表名。type 为 sql 时不要设置。 |
| `sql_file` | 非空字符串 | type 为 sql 时必填 | 无 | `"sql/order.sql"` | 使用相对全局配置目录的路径。文件须以 SELECT 或 WITH 开始，能作为子查询，列别名不可重复。允许结尾一个分号，正文中不可有分号。 |
| `primary_key` | 非空列名数组 | 必填 | 无 | `["user_id"]` | 源表或 SQL 结果的唯一键。JOIN 导致一行变多行时，调整结果键或先聚合。默认也是 record_key。 |
| `cursor` | 非空列名数组 | 可选 | source.primary_key | `["create_time", "user_id"]` | 按给定列顺序升序分页，下一批从上一批末尾之后读取。例如时间可重复时追加唯一编号，建议建立对应索引。 |
| `filters` | 过滤对象数组 | 可选 | [] | `[{"field": "is_del", "operator": "eq", "value": 0}]` | 所有条件以 AND 组合。SQL 源也能筛选输出列。涉及 OR、关联或聚合时建议直接写 SQL。 |

表读取。仅迁移未删除的用户。

```json
{
  "type": "table",
  "table": "old_user",
  "primary_key": ["user_id"],
  "cursor": ["user_id"],
  "filters": [{"field": "is_del", "operator": "eq", "value": 0}]
}
```

SQL 读取。查询文件使用示例工程的 configs/sql/order.sql。

```json
{"type": "sql", "sql_file": "sql/order.sql", "primary_key": ["order_id"]}
```

- 断点只适合稳定的源快照或游标单调递增的追加数据。它不会追踪历史行的修改和删除。

<a id="filter"></a>
## 6. 过滤条件与 10 种运算符

`source.filters[]` · [返回目录](#index)

每个对象是一条条件。字段值按数据库列类型绑定。布尔、数字和字符串的写法要与源列一致。

| 配置项 | 类型 | 必填条件 | 省略时 | 示例值 | 用法 |
| --- | --- | --- | --- | --- | --- |
| `field` | 非空字符串 | 必填 | 无 | `"is_del"` | 使用源列或 SQL 返回的别名。过滤发生在展开之前，不能填写 expand.output 或目标列。 |
| `operator` | 字符串 | 必填 | 无 | `"eq"` | eq 等于，ne 不等于，gt 大于，ge 大于等于，lt 小于，le 小于等于。in 在列表内，not_in 不在列表内。is_null 为空，is_not_null 非空。 |
| `value` | JSON 值 | 除空值判断外必填 | 空值判断忽略此项 | `[0, 1]` | in 和 not_in 必须传数组。普通比较传单值。is_null 和 is_not_null 省略此项。 |

只读取指定状态且具有创建时间的记录。片段是 filters 数组的值。

```json
[
  {"field": "state", "operator": "in", "value": [0, 1]},
  {"field": "create_time", "operator": "is_not_null"},
  {"field": "user_id", "operator": "ge", "value": 1}
]
```

<a id="target"></a>
## 7. 写入方式与重复迁移

`target` · [返回目录](#index)

先判断源记录是否已有 ID 映射，再决定如何写目标行。write_mode 控制写入方式，on_existing_mapping 控制再次遇到同一源记录的行为。

| 配置项 | 类型 | 必填条件 | 省略时 | 示例值 | 用法 |
| --- | --- | --- | --- | --- | --- |
| `table` | 非空字符串 | 必填 | 无 | `"sys_user"` | 选择已建好的目标业务表。init 只创建迁移元数据表。MySQL 建议使用 InnoDB。 |
| `primary_key` | 非空列名数组 | 必填 | 无 | `["id"]` | 必须与目标表的实际主键列集合一致。每个键列都要有赋值来源。复合主键可分别用 fields 或 relations 生成。 |
| `write_mode` | 字符串 | 可选 | insert | `"upsert"` | insert 新增。update 按目标主键更新，目标行不存在时报错。upsert 按 conflict_keys 查询，命中则保留已有主键并更新，未命中则新增。 |
| `id_strategy` | 对象或 null | 可选 | 由字段或关系提供 | `{"type": "uuid4"}` | 只适用于单列目标主键。已经对该主键配置字段级 uuid4 时，省略此项。 |
| `conflict_keys` | 非空列名数组 | 仅 upsert 可用 | upsert 时为目标主键 | `["username"]` | 必须是已映射的主键或唯一约束列组，不能含数据库待生成的自增主键。冲突值不能为 null，批量匹配时同一批不得出现重复组合。 |
| `on_existing_mapping` | 字符串 | 可选 | skip | `"update"` | skip 跳过已映射记录。update 沿用已映射身份更新数据。error 遇到已有映射时报告 ALREADY_MAPPED。模拟与核对仍会重新计算字段。 |

目标库按唯一用户名匹配。首次插入时可用 fields 生成 UUID，已有映射时刷新其他字段。

```json
{
  "table": "sys_user",
  "primary_key": ["id"],
  "write_mode": "upsert",
  "conflict_keys": ["username"],
  "on_existing_mapping": "update"
}
```

- 若选择了 upsert 但未修改 on_existing_mapping 的默认值，已经建立映射的记录仍会跳过。希望同步修改时选 update，并从头 run 扫描。
- Upsert 命中已有业务键且本次源记录尚无映射时，已有的非空一次性标识会保留。目标主键发生冲突或原有映射指向其他行时，应先排查数据。
- 插入任务需要为没有数据库默认值的非空列提供映射。使用数据库自增主键时由引擎逐行获取真实返回值。

<a id="strategy"></a>
## 8. 单列主键的六种策略

`target.id_strategy` · [返回目录](#index)

按用途选择一种 type。单列主键也可直接在 fields 中赋值。复合主键请逐列配置。

| 配置项 | 类型 | 必填条件 | 省略时 | 示例值 | 用法 |
| --- | --- | --- | --- | --- | --- |
| `type` | 字符串 | 必填 | 无 | `"preserve"` | preserve 复制旧值，uuid4 生成随机 UUID，uuid5 从稳定输入生成确定性 UUID，database 由数据库分配，custom 调用生成器，lookup 复用目标已有主键。 |
| `source` | 非空字符串 | preserve 可选 | 首个源主键列 | `"user_id"` | 选择要复制的源列。用复合源键生成单列 ID 时不要误用第一列，先确认它能独立标识记录。 |
| `target` | 非空字符串 | 可选 | 唯一的目标主键列 | `"id"` | 显式填写时必须与 target.primary_key 唯一的列相同。普通列生成 UUID 请用字段转换器。 |
| `namespace` | UUID 字符串 | uuid5 可选 | 标准 UUID 命名空间 NAMESPACE_URL | `"b8e1820e-ff65-49b9-a8db-405b44ca30df"` | uuid5 的算法命名空间。区别于全局 namespace 的业务标识。跨次执行必须保持稳定。 |
| `source_fields` | 非空列名数组 | uuid5 可选 | record_key | `["role_id"]` | 组成 UUID5 的源字段。引擎还会加入全局 namespace 和任务 ID。所选字段必须稳定且能区分不同输出。 |
| `name` | 非空字符串 | custom 必填 | 无 | `"make_order_key"` | 填写 register_id 注册名。函数接收展开后的源记录副本并返回单个键值。请使用确定性函数，便于重复执行和核对。 |
| `match_fields` | 非空列名数组 | lookup 必填 | 无 | `["username"]` | 用 fields 已生成的目标业务字段按唯一键查找主键。不能依赖稍后才补的关系字段。找不到时报 ID_LOOKUP_FAILED。 |

下面六个对象分别对应六种策略。复制其中一个对象作为 id_strategy 的值。make_order_key 为需注册的示例插件名。

```json
[
  {"type": "preserve", "source": "user_id", "target": "id"},
  {"type": "uuid4"},
  {
    "type": "uuid5",
    "namespace": "b8e1820e-ff65-49b9-a8db-405b44ca30df",
    "source_fields": ["role_id"]
  },
  {"type": "database"},
  {"type": "custom", "name": "make_order_key"},
  {"type": "lookup", "match_fields": ["username"]}
]
```

- database 必须有自增或数据库默认值，不能配合 update。lookup 必须配合 update 或 upsert。uuid4 和 uuid5 的主键目标应为原生 UUID 或至少 36 位的文本列。

<a id="relation"></a>
## 9. 关联列与缺失策略

`relations[]` · [返回目录](#index)

同一个数组可以混用六种 type。id_mapping、self_reference、deferred 都按旧记录查找新 ID，lookup 在目标表查业务键，constant 写固定值，custom 调用已注册的 Python 函数。

| 配置项 | 类型 | 必填条件 | 省略时 | 示例值 | 用法 |
| --- | --- | --- | --- | --- | --- |
| `type` | 字符串 | 必填 | 无 | `"id_mapping"` | 决定可用配置项。每个对象只填写该类型的属性。constant 只接受 type、target 和 constant。 |
| `target` | 非空字符串 | 必填 | 无 | `"department_id"` | 当前任务要写入的目标表列。同名列不能在 fields 或其他关系中再次赋值。 |
| `required` | 布尔值 | 可选 | true | `false` | ID 或查找输入含 null 时，false 允许直接得到 null，true 交给缺失策略。非空输入找不到关联仍执行 on_missing。自定义关系按回调返回值判断。 |
| `on_missing` | 字符串 | 可选 | error | `"null"` | error 报 RELATION_NOT_FOUND，null 写入空值，default 写入指定默认值，skip_record 跳过当前输出并登记错误。延迟回填不能跳过已写入记录。 |
| `default` | 任意 JSON 值 | on_missing 为 default 时必填 | 无 | `1` | 填写可直接写入目标列的值，例如目标库中确实存在的默认部门编号。不会再通过旧 ID 映射。 |

允许源部门为空，但非空旧部门编号没有映射时仍要报错。

```json
{
  "type": "id_mapping",
  "source": "dept_id",
  "target": "department_id",
  "reference_task": "department",
  "required": false,
  "on_missing": "error"
}
```

- required 控制的是如何处理空输入，不会取消数据库的 NOT NULL 约束。若缺失策略或根节点可能返回 null，目标列必须能接收空值。
- 旧 ID 存在但映射表无此键时，required=false 也不能代替 on_missing。skip_record 与任务的 error_strategy 是两个独立设置。

<a id="reference"></a>
## 10. ID 映射、树结构和延迟回填

`relations[] · id_mapping / self_reference / deferred` · [返回目录](#index)

结合上一节的通用项填写。先用当前行的 source 值拼出父任务的 record_key，再从父任务已保存的目标键和生成字段中选取 reference_field。

| 配置项 | 类型 | 必填条件 | 省略时 | 示例值 | 用法 |
| --- | --- | --- | --- | --- | --- |
| `source` | 非空字符串或非空列名数组 | 必填 | 无 | `["tenant_no", "old_user_no"]` | 当前源行中的旧外键列。列数、顺序和值类型要与被引用任务的 record_key 对应。可使用展开后的列。例如字符串 "12" 与整数 12 是不同的键。 |
| `reference_task` | 任务 ID | 必填 | 无 | `"department"` | 填写已启用的父任务 ID。self_reference 必须引用当前任务自身。即时关联会自动添加执行依赖。 |
| `reference_field` | 非空字符串 | 复合目标主键时必填 | 单列时取父任务主键 | `"id"` | 选择父任务目标主键的一列，或该任务通过 generate_once 生成并保存的字段。普通业务列请改用 lookup。 |
| `root_values` | 数组 | 可选 | [] | `[0, null]` | 仅用于单列旧键。命中列表表示根节点，直接写 null，不触发缺失错误。不要把有效的旧编号误列为根。 |
| `phase` | 字符串 | 可选 | immediate | `"deferred"` | immediate 立即解析。deferred 首次写入 null，主任务完成后回填。type=deferred 强制延迟处理。 |

部门树的父行可能后出现。这里允许 0 和 null 表示根节点。

```json
{
  "type": "self_reference",
  "source": "parent_id",
  "target": "parent_id",
  "reference_task": "department",
  "root_values": [0, null],
  "phase": "deferred",
  "on_missing": "error"
}
```

父任务 account 按 ["tenant_id", "user_id"] 识别旧记录。当前行按同一顺序提供两个对应值。

```json
{
  "type": "id_mapping",
  "source": ["tenant_no", "old_user_no"],
  "target": "owner_uid",
  "reference_task": "account",
  "reference_field": "uid"
}
```

- 自关联通常要显式设 phase=deferred。保留立即自依赖会形成环。延迟关系不会自动加入即时依赖，也不能在 depends_on 中保留同一个循环。
- 回填要求目标列可空。若只执行单个延迟关联任务，请确保所需父映射已存在，或一并执行相关任务。遇到回填失败，先补全父映射再续迁。

<a id="lookup"></a>
## 11. 按目标表业务键查找

`relations[] · lookup` · [返回目录](#index)

在通用项之外，选择一种匹配写法。单列使用外层 source 和 lookup.match_field，复合匹配使用 lookup.conditions。查找使用源行的值，多个匹配条件同时成立才命中。

| 配置项 | 类型 | 必填条件 | 省略时 | 示例值 | 用法 |
| --- | --- | --- | --- | --- | --- |
| `source` | 非空字符串 | 单列查找必填 | 复合查找省略 | `"dept_code"` | 当前记录中的业务编码字段。不可和 conditions 同时配置。 |
| `lookup` | 对象 | 必填 | 无 | `{"table": "department", "match_field": "code", "return_field": "uid"}` | 描述在目标数据库的哪张表上匹配，以及返回哪一列。 |
| `on_multiple` | 字符串 | 可选 | error | `"error"` | 目前只支持 error。出现多个匹配时报告 MULTIPLE_MATCHES，应清理数据或增加匹配条件。 |
| `lookup.table` | 非空字符串 | 必填 | 无 | `"department"` | 要查询的目标表。依赖某个迁移任务写入此表时，在 depends_on 中明确声明。 |
| `lookup.match_field` | 非空字符串 | 单列查找必填 | 复合查找省略 | `"code"` | 目标查询表中与外层 source 值相等的列。匹配值应具有相同类型和一致的格式。 |
| `lookup.conditions` | 对象数组 | 复合查找必填 | [] | `[{"source": "tenant_no", "target": "tenant_id"}, {"source": "sku", "target": "code"}]` | 逐项描述联合匹配条件。非空时禁止同时设置外层 source 或 lookup.match_field。 |
| `lookup.conditions[].source` | 非空字符串 | 每个条件必填 | 无 | `"tenant_no"` | 当前源记录提供匹配值的列。 |
| `lookup.conditions[].target` | 非空字符串 | 每个条件必填 | 无 | `"tenant_id"` | lookup.table 上用于比较的列。外层 target 才是最终写入列。 |
| `lookup.return_field` | 非空字符串 | 必填 | 无 | `"uid"` | 命中后取该列的值，写入外层 target。通常选择唯一标识列。 |

单列匹配。使用旧部门代码查询目标部门的 uid。

```json
{
  "type": "lookup",
  "source": "dept_code",
  "target": "department_id",
  "lookup": {"table": "department", "match_field": "code", "return_field": "uid"},
  "on_missing": "error"
}
```

多租户 SKU 联合匹配。

```json
{
  "type": "lookup",
  "target": "product_id",
  "lookup": {
    "table": "product",
    "conditions": [{"source": "tenant_no", "target": "tenant_id"}, {"source": "sku", "target": "code"}],
    "return_field": "uid"
  },
  "on_multiple": "error"
}
```

<a id="other"></a>
## 12. 常量关系和自定义关系

`relations[] · constant / custom` · [返回目录](#index)

固定租户可以用 constant。关系需要额外业务计算时，使用 custom 和已注册的函数。

| 配置项 | 类型 | 必填条件 | 省略时 | 示例值 | 用法 |
| --- | --- | --- | --- | --- | --- |
| `constant` | 任意 JSON 值 | type 为 constant 时必填 | 无 | `1` | 固定写入外层 target。该类型没有 required、on_missing、default 等选项。 |
| `name` | 非空字符串 | type 为 custom 时必填 | 无 | `"resolve_owner"` | 由 register_relation 注册的函数名。接收展开后的源行副本及 params，返回单个目标字段值。 |
| `params` | 对象 | custom 可选 | {} | `{"prefix": "owner_"}` | 按函数的关键字参数传值。返回 null 且 required=true 时采用 on_missing。 |

固定租户。

```json
{"type": "constant", "target": "tenant_id", "constant": 1}
```

自定义关系示意。需先注册 resolve_owner。

```json
{
  "type": "custom",
  "target": "owner_code",
  "name": "resolve_owner",
  "params": {"prefix": "owner_"},
  "required": false
}
```

<a id="expand"></a>
## 13. 把一行展开为多条记录

`expand / record_key` · [返回目录](#index)

对原始值拆分或解析数组，依次去首尾空白、忽略空项、转换类型、去重。每个结果都保留原行并增加 output 列。原始值为 null 时输出零行。

| 配置项 | 类型 | 必填条件 | 省略时 | 示例值 | 用法 |
| --- | --- | --- | --- | --- | --- |
| `type` | 字符串 | 必填 | 无 | `"split"` | split 分割字符串，json 读取 JSON 数组字符串或已解析的数组。json 输入不是数组时会报错。 |
| `source` | 非空字符串 | 必填 | 无 | `"role_ids"` | 源表或 SQL 中存放多个值的列。输入由 before_transform 处理过。 |
| `output` | 非空字符串 | 必填 | 无 | `"legacy_role_id"` | 展开后的临时列名。不得覆盖源字段。将其加入任务根级 record_key，并在 fields 或 relations 里引用。 |
| `separator` | 非空字符串 | split 可选 | 逗号 "," | `","` | split 的分隔符。json 模式不使用。 |
| `trim` | 布尔值 | 可选 | true | `true` | 逐项清理字符串两端的空白，非字符串不受影响。 |
| `ignore_empty` | 布尔值 | 可选 | true | `true` | 跳过空字符串和 null。0 会保留。设为 false 时要保证后续转换能接受这些值。 |
| `distinct` | 布尔值 | 可选 | true | `true` | 仅在一条原始记录的展开结果内去重。设为 false 后重复项仍须形成不同的 record_key，否则被判定为重复记录。 |
| `cast` | 字符串或 null | 可选 | 保留元素类型 | `"int"` | int 转成整数，str 转成字符串。若父任务以整数为键，拆分字符串后要用 int，避免外键失配。 |

复制到任务顶层。"1, 2,2," 得到两条记录，legacy_role_id 分别为整数 1 和 2。

```json
{
  "expand": {
    "type": "split",
    "source": "role_ids",
    "separator": ",",
    "output": "legacy_role_id",
    "trim": true,
    "ignore_empty": true,
    "distinct": true,
    "cast": "int"
  },
  "record_key": ["user_id", "legacy_role_id"],
  "relations": [
    {
      "type": "id_mapping",
      "source": "user_id",
      "target": "user_id",
      "reference_task": "user",
      "on_missing": "error"
    },
    {
      "type": "id_mapping",
      "source": "legacy_role_id",
      "target": "role_id",
      "reference_task": "role",
      "on_missing": "error"
    }
  ]
}
```

源值为 ["A", "B"] 或等价 JSON 文本时，可直接展开为两个字符串标签。

```json
{
  "expand": {"type": "json", "source": "tags", "output": "tag", "cast": "str"},
  "record_key": ["item_id", "tag"]
}
```

- 游标按原始行推进，成功数按实际输出计数。因此两个用户展开成三行角色关联是正常结果。不要把展开列放入 source.cursor。

<a id="hooks"></a>
## 14. 钩子与写入处理器

`hooks / handler` · [返回目录](#index)

三个钩子数组按声明顺序执行。每个函数接收一个字典，可原地修改并返回 None，也可返回替换字典。示例工程仅预注册了 user_enrichment。其他示例插件名需要自行实现。

| 配置项 | 类型 | 必填条件 | 省略时 | 示例值 | 用法 |
| --- | --- | --- | --- | --- | --- |
| `before_transform` | 非空名称组成的数组 | 可选 | [] | `["clean_source"]` | 在展开前处理原始行。不得改变源主键。引擎会在 Hook 运行前检查已声明的源列是否存在。 |
| `after_transform` | 非空名称组成的数组 | 可选 | [] | `["user_enrichment"]` | 字段映射和即时关系解析完成后处理目标行。内置示例要求有 display_name 和 username 两列，显示名为空字符串时使用用户名。 |
| `before_write` | 非空名称组成的数组 | 可选 | [] | `["check_target"]` | 在第一次记录校验后运行，修改后再次校验。不得移除映射列或改写已生成的一次性标识。 |

项目用户任务的配置。

```json
{"before_transform": [], "after_transform": ["user_enrichment"], "before_write": []}
```

- handler 是任务顶层的单个字符串。它在目标写入之后、提交之前执行，可以写附表，不应自行提交或回滚。dry-run 和 verify 都不会调用它。
- 使用 db_migrator.core.registry 中的 register_hook 注册函数，并在 plugins/__init__.py 中导入模块。钩子、转换器及校验器在模拟和核对时也可能执行，请避免外部副作用。

<a id="validation"></a>
## 15. 写入检查与迁移核对

`validation` · [返回目录](#index)

前 3 项在记录生成期间检查，后 2 项供 verify 比对使用。字段名均指目标列。

| 配置项 | 类型 | 必填条件 | 省略时 | 示例值 | 用法 |
| --- | --- | --- | --- | --- | --- |
| `not_null` | 列名数组 | 可选 | [] | `["username"]` | 指定不能为 null 的列，也可以覆盖数据库允许为空的列。此检查不会拒绝空字符串，或为缺失的值自动填充数据库默认值。 |
| `max_length` | 列名到正整数的对象 | 可选 | {} | `{"username": 100, "phone": 30}` | 限制文本字符数或字节串长度。与表中长度限制同时存在时取较小值。超过限制报 TOO_LONG，不会截断。 |
| `validators` | 非空名称组成的数组 | 可选 | [] | `["valid_user"]` | 调用 register_validator 注册的函数，接收目标行副本。返回 False 判失败。valid_user 为待实现的名称。 |
| `compare_fields` | 非空列名数组或 null | 可选 | 所有映射输出列 | `["username", "enabled"]` | verify 重新转换源记录后，仅对这些目标列计算规范化摘要并比较。仍会检查主键映射、数量、错误和外键。 |
| `sum_fields` | 列名数组 | 可选 | [] | `["amount"]` | 对可转换为 Decimal 的映射字段分别累计预期值与目标值，空值按 0 计。请先统一货币单位。 |

用户任务的字段限制和关键列核对。

```json
{
  "not_null": ["username"],
  "max_length": {"username": 100, "phone": 30},
  "compare_fields": ["username", "enabled", "department_id"]
}
```

订单任务将分转为元，再核对金额合计。示例库的两笔有效订单合计为 3.69。

```json
{
  "fields": [
    {
      "source": "amount_cents",
      "target": "amount",
      "transforms": [{"name": "to_decimal", "params": {"factor": "0.01", "scale": 2}}]
    }
  ],
  "validation": {"sum_fields": ["amount"]}
}
```

- verify --sample 100 只限制每个任务前 100 条找到的记录进行字段比对。记录数量、金额和外键仍会完整检查。外键扫描覆盖目标整表。

<a id="migration"></a>
## 16. 全局文件与路径规则

`migration.json` · [返回目录](#index)

默认入口为 configs/migration.json。可通过环境变量 MIGRATION_CONFIG 或全局参数 --config 切换。任务文件、SQL 和字典的路径都相对于这个文件所在目录，不得跳到目录之外。数据库连接单独放在 .env。

| 配置项 | 类型 | 必填条件 | 省略时 | 示例值 | 用法 |
| --- | --- | --- | --- | --- | --- |
| `$schema` | 字符串 | 可选 | 无 | `"schemas/migration.schema.json"` | 给编辑器提供全局配置提示。与任务文件一样，只按当前文件位置解析编辑器相对路径。 |
| `name` | 非空字符串 | 必填 | 无 | `"legacy_to_v2"` | 迁移方案的显示名称，见 plan 输出。修改显示名不会自动建立新映射空间。 |
| `version` | 字符串 | 可选 | "1.0" | `"1.0"` | 维护者标注的配置版本。请用字符串。断点校验使用配置内容摘要，不能只靠修改此值管理断点。 |
| `namespace` | 标识符 | 必填 | 无 | `"legacy_v1_to_v2"` | 隔离不同源系统与版本的 ID 映射、错误和断点。同一次迁移的重跑和续跑必须沿用原值。更换后不会自动清理目标业务数据。 |
| `description` | 字符串 | 可选 | 空字符串 | `"旧系统升级到第二版"` | 说明本次迁移范围和前提，供维护人员阅读。 |
| `defaults` | 对象 | 可选 | 内置执行默认值 | `{"batch_size": 500, "max_workers": 1}` | 提供所有任务共享的运行参数。允许任务通过 options 覆盖，max_workers 除外。 |
| `metadata` | 对象 | 可选 | 目标库，前缀 _migration_ | `{"storage": "target", "table_prefix": "_migration_"}` | 配置迁移状态表的位置和表名前缀。已有任务不要随意切换前缀，否则原映射与断点将不可见。 |
| `tasks` | 非空对象数组 | 必填 | 无 | `[{"id": "department", "file": "mappings/system/department.json", "enabled": true}]` | 登记任务文件。至少启用一项。按依赖调度，数组顺序不构成依赖。 |

以下完整全局配置引用仓库现有的五个任务。

```json
{
  "$schema": "schemas/migration.schema.json",
  "name": "legacy_to_v2",
  "version": "1.0",
  "namespace": "legacy_v1_to_v2",
  "description": "旧版本数据库迁移到新版本数据库",
  "defaults": {
    "max_workers": 1,
    "batch_size": 1000,
    "transaction_scope": "batch",
    "error_strategy": "stop",
    "max_errors": 100,
    "enable_checkpoint": true
  },
  "metadata": {"storage": "target", "table_prefix": "_migration_"},
  "tasks": [
    {"id": "department", "file": "mappings/system/department.json", "enabled": true},
    {"id": "role", "file": "mappings/system/role.json", "enabled": true},
    {"id": "user", "file": "mappings/system/user.json", "enabled": true},
    {"id": "user_role", "file": "mappings/system/user_role.json", "enabled": true},
    {"id": "order", "file": "mappings/business/order.json", "enabled": true}
  ]
}
```

- 字段名拼错、多写未定义属性、同一对象包含重复 JSON 键都会导致加载失败。布尔值使用 true 或 false，数字不加引号。JSON 中不能写注释或尾随逗号。

<a id="tasks"></a>
## 17. 登记任务文件

`migration.json → tasks[]` · [返回目录](#index)

每个任务对应一个文件。新增任务时先创建文件，再将一项追加到 tasks 数组。只有已启用的任务才会加载和参加依赖分析。

| 配置项 | 类型 | 必填条件 | 省略时 | 示例值 | 用法 |
| --- | --- | --- | --- | --- | --- |
| `id` | 标识符 | 必填 | 无 | `"user"` | 必须与任务文件的 id 一致。全局注册表不允许重复 ID，大小写不同也算重复。 |
| `file` | 非空字符串 | 必填 | 无 | `"mappings/system/user.json"` | 指向任务 JSON。路径相对全局配置目录，不能用项目根目录再次拼接 configs。 |
| `enabled` | 布尔值 | 可选 | true | `true` | false 禁用任务。其他启用任务不可依赖或引用已禁用的任务。 |

在此示例中，启用 user 之前还要登记并启用其依赖 department。

```json
{"id": "user", "file": "mappings/system/user.json", "enabled": true}
```

<a id="metadata"></a>
## 18. 迁移状态表

`migration.json → metadata` · [返回目录](#index)

目标表、映射和进度同批提交。元数据含实际键值，需限制访问。目标业务表应提前创建，初始化只负责元数据表。

| 配置项 | 类型 | 必填条件 | 省略时 | 示例值 | 用法 |
| --- | --- | --- | --- | --- | --- |
| `storage` | 字符串 | 可选 | target | `"target"` | 当前仅支持 target，元数据与迁移结果同库。 |
| `table_prefix` | 字符串 | 可选 | _migration_ | `"_migration_"` | 长度 1 到 40，以英文字母或下划线开头，后续允许英文字母、数字、下划线。前缀直接拼接表名，建议以下划线结尾。 |

- 表名后缀为 run、task、batch、checkpoint、id_mapping、deferred_relation、error、undo。分别记录运行、任务、批次、断点、标识映射、待回填关系、错误、撤销校验摘要。

<a id="options"></a>
## 19. 批次、并发、失败处理和撤销

`migration.json → defaults / 任务 → options` · [返回目录](#index)

本节列出内置默认值。任务没有填写的项继承全局 defaults，显式值优先。相同的键适用于两处，只有 max_workers 例外。

| 配置项 | 类型 | 必填条件 | 省略时 | 示例值 | 用法 |
| --- | --- | --- | --- | --- | --- |
| `batch_size` | 正整数 | 可选 | 1000 | `500` | 每批读取的原始行数。大字段或单行展开量较大时可调小。开启断点后每个已提交批次记录一次进度。 |
| `transaction_scope` | 字符串 | 可选 | batch | `"batch"` | 当前只支持 batch。每批独立提交，失败时保留已提交批次。延迟关系另分批更新。 |
| `error_strategy` | 字符串 | 可选 | stop | `"quarantine"` | stop 遇错停止并回滚本批。skip_record 与 quarantine 对可隔离的记录错误使用行级保存点并标明策略，两者均将失败信息写入错误表，不复制整行。 |
| `max_errors` | 正整数 | 可选 | 100 | `20` | 每个任务本次执行累计失败数的上限。每批结束后检查，达到或超过即停止。stop 仍会在首次报错时停止。 |
| `enable_checkpoint` | 布尔值 | 可选 | true | `true` | 保存已提交批次的末尾游标与累计统计。关闭后 resume 会从头扫描该任务，已保存的 ID 映射仍按重复策略处理。 |
| `enable_rollback` | 布尔值 | 可选 | false | `true` | 启用纯新增场景的撤销摘要。要求 insert、已有映射选择 skip、无 handler 且无延迟关系。撤销整个运行要求所有参与任务都事先开启。 |
| `retry` | 对象 | 可选 | 不自动重试 | `{"times": 2, "interval_seconds": 3}` | 仅对引擎识别的死锁、序列化冲突、锁等待等临时事务错误重试。字段错误、关系缺失和约束冲突需修复后手动处理。 |
| `relation_lookup_batch_size` | 正整数 | 可选 | 500 | `250` | 一次预取 ID 映射或 lookup 业务键的数量上限。引擎还可能按参数数量拆分查询。 |
| `enable_bulk_insert` | 布尔值 | 可选 | true | `true` | 兼容的新增记录可合并插入。依赖数据库返回主键、逐行隔离错误或更新时仍可能逐行执行。 |
| `max_workers` | 1 到 10 的整数 | 仅 defaults 可填 | 1 | `2` | 允许同一依赖层的独立任务并行。模拟和 SQLite 目标使用单线程。同层任务有 Handler 或共享目标表时该层串行。 |

全局 defaults 示例。这里设置一次额外重试。

```json
{
  "batch_size": 1000,
  "transaction_scope": "batch",
  "error_strategy": "stop",
  "max_errors": 100,
  "enable_checkpoint": true,
  "enable_rollback": false,
  "retry": {"times": 1, "interval_seconds": 3},
  "relation_lookup_batch_size": 500,
  "enable_bulk_insert": true,
  "max_workers": 2
}
```

任务 options 示例。该任务每批 200 行，额外重试两次，间隔沿用上例的 3 秒。

```json
{"batch_size": 200, "error_strategy": "quarantine", "max_errors": 20, "retry": {"times": 2}}
```

- 错误表使用源主键摘要定位失败记录。批量写入遇到约束冲突且无法精确定位单行时，整批涉及的源键都可能被标记为待重试。
- 撤销时先用 rollback --run-id ID 预览。只有额外给出 --apply 才会实际删除。仅最近一次完成的 run 可撤销，并检查配置、未解决错误、待回填关系、级联动作和行摘要。示例工程默认未开启。

<a id="retry"></a>
## 20. 设置自动重试

`defaults.retry / options.retry` · [返回目录](#index)

两个配置项分别继承。自动重试针对目标批次与回填操作。CLI 的 retry --task 命令负责重读失败源记录，是另外一种恢复方式。

| 配置项 | 类型 | 必填条件 | 省略时 | 示例值 | 用法 |
| --- | --- | --- | --- | --- | --- |
| `times` | 非负整数 | 可选 | 0 | `2` | 首次失败后允许的额外尝试次数。2 表示最多执行 3 次，0 关闭自动重试。 |
| `interval_seconds` | 非负数 | 可选 | 1 | `2.5` | 相邻重试之间等待的秒数，可使用小数。0 表示立即重试。 |

<a id="faq"></a>
## 常见问题

| 提示或错误码 | 处理方法 |
| --- | --- |
| 目标字段重复赋值 | 检查 fields[].target、relations[].target 和 target.id_strategy。一个目标列只能指定一个赋值来源。 |
| UNMAPPED_VALUE | 检查输入的原始类型和字典键。若允许未知编码，明确选择 keep 或 default，同时为 default 提供值。 |
| TRANSFORM_FAILED | 按顺序检查每一步输入和参数，尤其是 split 的下标、日期格式、时区和数字单位。 |
| REQUIRED / NOT_NULL | 检查输入、字典结果、转换结果和默认值。前者来自配置的必填检查，后者表示空值违反目标列约束。 |
| TOO_LONG | 比较转换后长度、validation.max_length 和数据库列长度。若写入 32 位 UUID 文本列，请给 uuid4 配置 format=hex。 |
| RELATION_NOT_FOUND | 核对父任务是否已运行、源外键的类型和顺序是否匹配父任务 record_key，以及 reference_field 是否正确。 |
| MULTIPLE_MATCHES | 目标查找返回多行。检查重复值，或在 lookup.conditions 增加租户编号等限定条件。 |
| DUPLICATE_RECORD_KEY | 确认 record_key 能区分每一行输出，展开后应包括 expand.output。检查源查询是否重复以及 distinct 是否符合预期。 |
| ALREADY_MAPPED | 源记录已有映射，当前策略为 error。先确认是跳过已有行还是更新已有行，再设置 on_existing_mapping。 |
| MISSING_GENERATED_VALUE | 已有映射缺少目前配置的生成字段。恢复原字段定义，或先核对目标数据并设计映射回填，避免为同一实体重新生成 ID。 |
| DATABASE_CONSTRAINT | 检查目标表的唯一性、外键和数据类型约束。模拟执行无法覆盖真实写入时的全部数据库约束。 |
| 配置已改变，不能从原断点恢复 | resume 会比对全局配置、已加载的任务、字典、SQL 和插件内容。恢复匹配的版本后再续跑。若要使用新规则，先评估历史映射与重复写入策略，再用 run 重新扫描。 |

<a id="files"></a>
## 示例文件

- [全局入口](../configs/migration.json)　`configs/migration.json`
- [部门树与延迟回填](../configs/mappings/system/department.json)　`configs/mappings/system/department.json`
- [确定性 UUID5](../configs/mappings/system/role.json)　`configs/mappings/system/role.json`
- [用户与字段级 UUIDv4](../configs/mappings/system/user.json)　`configs/mappings/system/user.json`
- [展开与复合键](../configs/mappings/system/user_role.json)　`configs/mappings/system/user_role.json`
- [订单与金额换算](../configs/mappings/business/order.json)　`configs/mappings/business/order.json`
- [订单源查询](../configs/sql/order.sql)　`configs/sql/order.sql`
- [状态字典](../configs/dictionaries/status.json)　`configs/dictionaries/status.json`
- [任务 JSON Schema](../configs/schemas/task.schema.json)　`configs/schemas/task.schema.json`
- [全局 JSON Schema](../configs/schemas/migration.schema.json)　`configs/schemas/migration.schema.json`
- [连接参数模板](../.env.example)　`.env.example`
- [示例转换器和钩子](../plugins/user.py)　`plugins/user.py`

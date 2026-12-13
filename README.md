# db-migrator

用 JSON 描述迁移任务，用 Python 插件处理项目规则。支持 MySQL、PostgreSQL 和 SQLite。Python 3.12+，使用 uv 管理依赖。

## 启动可视化工作台

安装 uv 后，在 Windows 双击 [start-ui.cmd](start-ui.cmd) 打开工作台。也可以从项目根目录用终端启动。首次使用建议先体验 SQLite 演示模式。

```powershell
uv run --locked migrate --demo ui
```

使用自己的数据库时运行 `uv run --locked migrate ui`。界面按 **连接数据库 → 配置任务 → 字段映射 → 关联关系 → 校验与执行** 引导操作。UI 与终端读写同一套 JSON，迁移共用同一个引擎。界面仅监听本机，无需安装 Node.js。

[查看工作台操作指南](docs/ui.md) · [部门名称转 ID 示例](docs/ui.md#lookup) · [查看字段配置手册](docs/field-config.md)

在「字段映射」画布中，从源字段拖线到目标字段即可配置不同名的列。旧库存名称、新库存 ID 时，选择「查表取值」，指定目标库中的关联表、匹配列和返回列。映射关系保存为标准任务 JSON，终端可直接执行。

![字段映射工作台](docs/images/ui-fields.png)

## 字段配置手册

查看 [逐项使用说明](docs/field-config.md) 或 [结构化 JSON 手册](docs/field-config.json)。每项都列出类型、必填条件、省略时的行为、示例值和用法。首次配置可从 [完整用户任务](configs/mappings/system/user.json) 开始。

- [单列映射、默认值和字典](docs/field-config.md#fields)
- [自增编号转 UUIDv4、多个独立标识和外键复用](docs/field-config.md#uuid)
- [转换器及参数](docs/field-config.md#transform)
- [全局配置与任务登记](docs/field-config.md#migration)

维护手册时编辑 `docs/field-config.json`，再执行 `uv run python scripts/render_field_guide.py` 同步阅读版。

## 在本地演练

从项目根目录执行。已有 `demo/legacy.sqlite` 和 `demo/target.sqlite` 时跳过创建示例库的命令，工具不会覆盖现有库。

```powershell
uv sync --locked
uv run migrate demo
uv run migrate --demo plan
uv run migrate --demo validate
uv run migrate --demo run --dry-run
uv run migrate --demo run
uv run migrate --demo verify
uv run migrate --demo status
uv run migrate --demo report --format json
```

`--demo` 固定使用本地 SQLite 文件，不使用环境中的数据库地址。示例配置位于 [configs/migration.json](configs/migration.json)。首次执行预期写入 11 条记录，第二次全量执行应跳过已映射记录。`verify` 重新计算预期值，每个任务都应显示 `"ok": true`。

| 任务 | 输入与输出 | 验证重点 |
|---|---|---|
| [department](configs/mappings/system/department.json) | 2 个部门 → 2 行 | 子部门的主键排在父部门之前，第二阶段回填父级 |
| [role](configs/mappings/system/role.json) | 2 个角色 → 2 行 | UUID5 稳定生成 |
| [user](configs/mappings/system/user.json) | 3 个用户 → 2 行 | 过滤已删除记录，字典、插件、UUID4、部门外键 |
| [user_role](configs/mappings/system/user_role.json) | 2 个用户 → 3 行 | 拆分、去重、复合键、Upsert |
| [order](configs/mappings/business/order.json) | 3 笔订单 → 2 行 | SQL JOIN 过滤，数据库自增键，分转元后合计 3.69 |

## 连接自己的数据库

1. 将 [.env.example](.env.example) 复制为 `.env` 并填入连接信息。完整的 `SOURCE_DB_URL`、`TARGET_DB_URL` 优先于独立连接参数。驱动名或 URL 中的 `mysql` 和 `postgresql` 分别使用项目自带的 `mysql+pymysql` 和 `postgresql+psycopg`。显式指定的驱动和端口保持不变。同一 MySQL 实例上的两个库可以共用端口，分别填写数据库名即可。建议源库使用只读账号，目标库使用独立的迁移账号。
2. 在目标库预先创建业务表和约束。`init` 和正式执行只自动创建缺少的迁移元数据表。MySQL 请用 InnoDB。用自己的任务替换示例，为每套源系统与目标版本分配独立的 `namespace`。同一个目标库和命名空间只运行一个迁移进程。
3. 在测试副本中完成演练与核对。正式运行前备份目标库，使用稳定的源快照或停写窗口。全局选项 `--config 路径`、`--demo` 放在子命令之前。也可以用 `MIGRATION_CONFIG` 指定全局配置。

```powershell
uv run migrate db-check
uv run migrate schema inspect --source
uv run migrate schema inspect --target
uv run migrate schema diff --source-table old_user --target-table sys_user
uv run migrate mapping generate --source-table old_user --target-table sys_user --output configs/mappings/user.draft.json
uv run migrate plan
uv run migrate validate
uv run migrate run --dry-run
uv run migrate init
uv run migrate run --task user_role --with-dependencies
uv run migrate verify --task user_role
```

生成器按字段名、相似度、主键与注释提供候选映射。生成文件默认 `draft=true`，不可运行。核实未映射字段、类型、主键、关系和业务规则，修改任务 ID 并移除草稿标记，再将任务加入全局文件。使用 `uv run migrate schema export` 更新 [JSON Schema](configs/schemas/)。

## 配置任务

每个 `tasks[]` 引用一个任务文件。任务文件、外部字典和 SQL 文件都以全局 JSON 所在目录为根。未声明字段、重复 JSON 键、重复任务、循环依赖、缺少转换器会被拒绝。`plan` 离线执行，`validate` 还会检查实际表、必填列、游标和冲突键。SQL 查询或没有唯一索引的键可能需要全表检查。

下面的任务保留旧主键，合并两个源字段。全局配置需添加 `{"id":"contact","file":"mappings/contact.json"}`。

```json
{
  "id": "contact",
  "source": {
    "type": "table", "table": "old_contact",
    "primary_key": ["contact_id"], "cursor": ["created_at", "contact_id"]
  },
  "target": {
    "table": "contact", "primary_key": ["id"],
    "id_strategy": {"type": "preserve", "source": "contact_id"}
  },
  "fields": [
    {"sources": ["province", "address"], "target": "address",
     "transforms": [{"name": "concat", "params": {"separator": " "}}]},
    {"target": "source_type", "constant": "legacy"}
  ],
  "options": {"batch_size": 500, "error_strategy": "stop"}
}
```

- `source.type` 可以是 `table` 或 `sql`。查询使用单条可作为子查询的 SELECT / WITH，参见 [order.sql](configs/sql/order.sql)。只使用经过审查的 SQL 和插件。游标默认为源主键，要求稳定、非空、组合唯一，建议建索引。过滤器支持 `eq/ne/gt/ge/lt/le/in/not_in/is_null/is_not_null`。
- 字段输入从 `source`、`sources`、`constant` 中选一个。按字典、转换器、默认值、必填检查的顺序处理。`0`、`false`、空字符串不会被当成 null。未知字典值可选择 `error/default/keep`。内置函数见 [transformers.py](src/db_migrator/transformers.py)，金额转换用 Decimal。
- 主键支持 `preserve/uuid4/uuid5/database/lookup/custom`。单列主键可用 `id_strategy`，复合主键逐列映射。`database` 逐行获取真实主键，`lookup` 用 `match_fields` 指定映射后的业务唯一键。写入支持 `insert/update/upsert`，Upsert 按唯一冲突键批量查询后写入，保留已有主键。并发外部写入可能导致唯一键冲突。
- `id_mapping` 引用其他任务时自动加入即时依赖。复合源键按被引用任务的 `record_key` 顺序提供 `source` 数组，复合目标键用 `reference_field` 选择列。字符串和整数键不同，拆分数字 ID 时请设 `cast=int`。`lookup` 按唯一业务列或 `conditions` 批量查找，多个匹配会报错。也支持 `constant`、`custom`。循环引用使用 `phase=deferred`，占位列必须可空。
- `expand.type` 支持 `split` 和 `json` 数组，`record_key` 必须包含源主键与展开列。断点跟踪源记录，映射和成功计数按展开后的输出记录计算。
- `defaults.max_workers` 默认为 1。调高后 MySQL 和 PostgreSQL 可并行处理同一层的独立任务。请显式填写业务依赖，特别是 lookup 涉及的先后顺序。SQLite 目标、模拟、共享目标表或带 Handler 的同层任务串行处理。

### 自增 ID 转 UUIDv4

在需要生成标识的目标字段上配置 `uuid4`。源主键与游标继续使用旧库的整数列。以下任务从同一个旧编号生成两个不同的 UUID，同时原样保留一份旧编号。

```json
{
  "id": "asset",
  "source": {"table": "legacy_asset", "primary_key": ["serial_no"]},
  "target": {"table": "asset", "primary_key": ["asset_uid"]},
  "fields": [
    {"source": "serial_no", "target": "asset_uid", "transforms": [{"name": "uuid4"}]},
    {"source": "serial_no", "target": "public_uid",
     "transforms": [{"name": "uuid4", "params": {"format": "hex"}}]},
    {"source": "serial_no", "target": "legacy_no"}
  ]
}
```

- 默认生成带连字符的 36 位 UUIDv4 字符串，支持原生 UUID 列和足够长的文本列。`format=hex` 输出 32 位十六进制字符串。源值为 `0` 时正常生成，为 `null` 时保留空值。生成器放在该字段转换链的最后。
- 生成规则适用于单列主键、复合主键中的某列和普通标识列。旧的 `target.id_strategy` 继续支持单列主键，两处不能同时给同一列赋值。示例见 [用户字段规则](configs/mappings/system/user.json) 和 [部门主键策略](configs/mappings/system/department.json)。
- 首次写入时，生成值与主键一起保存到 `_migration_id_mapping.target_key`。映射按命名空间、任务、`record_key` 和目标列区分。重跑、续迁、更新和核对复用已提交的值。相同输入值出现在不同记录时会独立生成。模拟不会保留新生成的 UUID。按业务键 Upsert 命中已有记录时，保留该记录非空的标识。
- 要让子表引用同一个 UUID，请将子表中的旧编号配置为 `relations` 的输入。下例中 `old_asset_no` 对应父任务的 `serial_no`，`reference_field` 显式选择父任务生成的非主键列。引用单列主键 `asset_uid` 时可省略 `reference_field`。请为作为外键目标的列建立唯一约束。

```json
{
  "type": "id_mapping",
  "source": "old_asset_no",
  "target": "asset_public_uid",
  "reference_task": "asset",
  "reference_field": "public_uid"
}
```

生成映射草稿时可重复指定目标列。只为明确选中的列添加 UUIDv4 规则，长度为 32 的文本列自动使用 `hex`。

```powershell
uv run migrate mapping generate --source-table legacy_asset --target-table asset --uuid4-field asset_uid --uuid4-field public_uid --output configs/mappings/asset.draft.json
```

## 断点、错误和核对

| 命令 | 行为 |
|---|---|
| `run --dry-run` | 读取并转换，内存模拟 ID 映射，仅显示样本字段类型。不写目标业务或元数据，不执行写入 Handler。无法验证触发器、数据库分配值与所有约束。大数据量时注意内存占用。 |
| `run [--task user]` | 从头扫描选定任务，默认跳过已有映射。需要刷新时配置 `on_existing_mapping=update`。单选不自动重跑前置任务，附加 `--with-dependencies` 可包含它们。 |
| `resume [--task user]` | 从最后提交的游标后开始。配置、SQL、外部字典或项目插件变化会阻止复用旧断点。也可用于只追加、游标单调递增的源。不会捕获旧行修改或删除。 |
| `retry --task user` | 按失败源主键摘要重新扫描源，处理未解决的记录，不推进正常断点。修复并重试后，仍需 `resume` 完成先前中断的其余批次。 |
| `verify [--task user] [--sample 100]` | 逐批重新映射，比对目标主键、映射数、字段摘要、金额合计、未解决错误和待回填关系。默认全量，sample 仅限制每个任务前 N 条的字段比对。`validation.compare_fields` 选择核对字段，`sum_fields` 指定汇总列。外键扫描覆盖目标整表，其余核对以命名空间内的映射为准。 |
| `status`、`report --format json` | 默认显示最近一次运行，可带 `--run-id`。报告存入 `reports/`，日志位于 `logs/`。任务计数仅反映本次执行，待处理错误与关系统计覆盖整个命名空间。 |

每批业务行、ID 映射、错误隔离、批次审计和断点共用事务。已提交的批次在后续失败时保留。默认 `stop`，失败批次回滚；批量约束冲突无法确定单行时，把涉及的源键全部标记为待重试。`skip_record` 和 `quarantine` 使用行级保存点，按策略标记在 `_migration_error` 中，达到 `max_errors` 后停止。`retry.times` 与 `retry.interval_seconds` 控制死锁、锁等待等可重试事务错误。连接中断后先检查已提交的断点，再续迁。

默认表前缀为 `_migration_`。错误表只保留源主键摘要、阶段、字段、错误码等，隔离不复制原始行。映射表和断点会保存实际键值，需要控制访问与保留期限。退出码 0 表示命令完成，1 表示执行错误，2 表示部分失败、核对失败或 CLI 参数错误。正式迁移的验收以 `verify` 结果为准。

**可选撤销**。只有事先对本次全部任务开启 `options.enable_rollback=true`，且均为普通 insert、跳过已映射记录、无 Handler 和延迟关系时可用。`rollback --run-id ID` 默认预览，附加 `--apply` 才在单个事务中逆序删除本次新增行、映射与断点。仅允许最近一次完成的 run，检查配置、行摘要与级联关系。请在隔离环境验证，避免并发写入及有副作用的触发器。大规模迁移、覆盖更新和复杂业务补偿请使用备份恢复方案。

## 插件与测试

在 [plugins/](plugins/) 下编写模块，并在 `plugins/__init__.py` 中显式导入。装饰器由 `db_migrator.core.registry` 提供。JSON 只引用已注册名称，示例见 [user.py](plugins/user.py)。

| 装饰器 | 回调约定 |
|---|---|
| `register_transform` | `(value, **params)` 返回转换值。自定义标识生成器可用 `@register_transform("my_code", generate_once=True)` 持久化生成值，避免重复调用。仅用于可保存到映射表的非敏感标识。 |
| `register_hook` | `(record)` 原地修改或返回新字典。支持 before_transform、after_transform、before_write，写前修改后再次校验 |
| `register_validator` | `(record)` 返回 False 或抛出异常表示失败 |
| `register_relation`、`register_id` | 分别用 `(source, **params)`、`(source)` 生成关系值或主键 |
| `register_handler` | `(connection, source, target)` 在同一事务内追加业务表写入，不能自行提交或回滚 |

转换器、Hook 和校验器应保持确定性，无外部副作用，模拟和核对都会执行。Handler 追加写入的业务表需自行核对。

```powershell
uv run pytest -q
uv run ruff check src tests plugins scripts
uv run ruff format --check src tests plugins scripts
uv run mypy src
uv run python scripts/benchmark.py --rows 1000000
```

性能脚本使用临时 SQLite 库，执行保留主键、字符串清洗、批量写入、映射持久化和全量字段核对，退出时清理临时数据。

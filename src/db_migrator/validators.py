from dataclasses import dataclass

import sqlalchemy as sa

from .core import registry
from .extractors import source_query
from .mappers.field import RecordError
from .schemas.mapping import Task
from .schemas.relation import CustomRelation, IdRelation, LookupRelation
from .transformers import check_uuid_column


@dataclass
class Binding:
    task: Task
    query: sa.Select
    target: sa.Table
    lookups: dict[str, sa.Table]
    generated: set[str]


def unique_keys(table):
    keys = [
        set(c.columns.keys())
        for c in table.constraints
        if isinstance(c, (sa.PrimaryKeyConstraint, sa.UniqueConstraint))
    ]
    keys.extend(
        set(i.columns.keys())
        for i in table.indexes
        if i.unique
        and not any(k.endswith("_where") and v is not None for k, v in i.dialect_kwargs.items())
    )
    return [k for k in keys if k]


def check_columns(task, columns, names):
    if missing := set(names) - set(columns.keys()):
        raise ValueError(f"{task.id} 字段不存在 {sorted(missing)}")


def validate_source(conn, task, query):
    spec = task.source
    cols = query.selected_columns
    names = [*spec.primary_key, *spec.cursor]
    if task.expand:
        names.append(task.expand.source)
        if task.expand.output in cols:
            raise ValueError(f"{task.id} 展开字段覆盖源字段")
    check_columns(task, cols, names)
    table = query.get_final_froms()[0]
    keys = unique_keys(table) if spec.table else []
    # SQL joins and unindexed cursors require a real uniqueness check before pagination.
    for group in dict.fromkeys([tuple(spec.primary_key), tuple(spec.cursor)]):
        group_cols = [cols[k] for k in group]
        if not any(key.issubset(group) for key in keys):
            duplicate = (
                query.with_only_columns(*group_cols)
                .group_by(*group_cols)
                .having(sa.func.count() > 1)
                .limit(1)
            )
            if conn.execute(duplicate).first():
                raise ValueError(f"{task.id} 主键或游标不唯一 {group}")
        nullable = [col.is_(None) for col in group_cols if getattr(col, "nullable", True)]
        if nullable and conn.execute(query.where(sa.or_(*nullable)).limit(1)).first():
            raise ValueError(f"{task.id} 主键或游标存在空值 {group}")


def bind(source, target, plan, task):
    if task.options.enable_rollback and (
        task.target.write_mode != "insert"
        or task.target.on_existing_mapping != "skip"
        or task.handler
        or task.deferred
    ):
        raise ValueError(f"{task.id} 安全撤销仅支持没有 Handler 和延迟关系的纯新增任务")
    query = source_query(source, task, plan.queries.get(task.id))
    validate_source(source, task, query)
    metadata = sa.MetaData()
    table = sa.Table(task.target.table, metadata, autoload_with=target)
    if set(task.target.primary_key) != set(table.primary_key.columns.keys()):
        raise ValueError(f"{task.id} 目标主键与表结构不符")
    if table.dialect_options["mysql"].get("engine", "InnoDB").lower() not in {
        "innodb",
        "ndbcluster",
    }:
        raise ValueError(f"{task.id} 目标表必须支持事务")
    inputs = set(task.record_key)
    outputs = {x.target for x in [*task.fields, *task.relations]}
    lookups = {}
    for field in task.fields:
        if field.source:
            inputs.add(field.source)
        inputs.update(field.sources or [])
    strategy = task.target.id_strategy
    if strategy:
        pk = task.target.primary_key[0]
        outputs.add(pk)
        if strategy.type == "preserve":
            inputs.add(strategy.source or task.source.primary_key[0])
        inputs.update(strategy.source_fields or [])
        if strategy.type.startswith("uuid"):
            check_uuid_column(table.c[pk])
        if strategy.type == "database":
            if table.autoincrement_column is not table.c[pk] and table.c[pk].server_default is None:
                raise ValueError(f"{task.id} 数据库主键缺少自增或默认值")
            if pk in (task.target.conflict_keys or []):
                raise ValueError(f"{task.id} 自增主键不能作为新记录的冲突键")
        if strategy.type == "lookup" and (
            set(strategy.match_fields) not in unique_keys(table)
            or not set(strategy.match_fields) <= outputs - {pk}
        ):
            raise ValueError(f"{task.id} lookup 需映射唯一键")
    for rel in task.relations:
        if isinstance(rel, IdRelation):
            inputs.update(rel.sources)
        elif isinstance(rel, LookupRelation):
            other = sa.Table(rel.lookup.table, metadata, autoload_with=target)
            lookups[rel.target] = other
            inputs.update(s for s, t in rel.pairs)
            check_columns(task, other.c, [rel.lookup.return_field, *(t for s, t in rel.pairs)])
    if task.expand:
        inputs.discard(task.expand.output)
    check_columns(task, query.selected_columns, inputs)
    rules = task.validation
    check_columns(
        task,
        table.c,
        outputs.union(
            rules.not_null, rules.max_length, rules.compare_fields or [], rules.sum_fields
        ),
    )
    if not set(task.target.primary_key) <= outputs:
        raise ValueError(f"{task.id} 未映射目标主键")
    if not set(rules.compare_fields or []).union(rules.sum_fields) <= outputs:
        raise ValueError(f"{task.id} 核对字段必须配置映射")
    if (conflict := task.target.conflict_keys) and (
        set(conflict) not in unique_keys(table) or not set(conflict) <= outputs
    ):
        raise ValueError(f"{task.id} conflict_keys 需对应已映射的唯一约束")
    for field in task.fields:
        registry.transform_registry.validate_field(field)
        for step in field.transforms:
            if check := registry.transform_registry.target_checks.get(step.name):
                check(table.c[field.target], **step.params)
        if (
            field.source
            and field.source in query.selected_columns
            and not (field.transforms or field.dictionary)
        ):
            old = query.selected_columns[field.source].type
            new = table.c[field.target].type
            if (
                isinstance(old, sa.Numeric | sa.Integer)
                and isinstance(new, sa.Date | sa.DateTime | sa.Uuid)
            ) or (
                isinstance(old, sa.Date | sa.DateTime) and isinstance(new, sa.Numeric | sa.Integer)
            ):
                raise ValueError(f"{task.id}.{field.target} 类型不兼容，需要转换器")
    for col in table.c:
        if (
            not col.nullable
            and not col.server_default
            and col.name not in outputs
            and task.target.write_mode != "update"
        ):
            raise ValueError(f"{task.id} 缺少非空字段 {col.name}")
    for r in task.relations:
        if (
            isinstance(r, (IdRelation, LookupRelation, CustomRelation))
            and (r in task.deferred or r.on_missing == "null")
            and not table.c[r.target].nullable
        ):
            raise ValueError(f"{task.id}.{r.target} 不能使用 NULL 占位")
    generated = registry.transform_registry.generated_fields(task.fields)
    for name in generated:
        if table.c[name].foreign_keys:
            raise ValueError(f"{task.id}.{name} 是外键，请通过 relations 引用已生成的值")
    return Binding(task, query, table, lookups, generated)


def validate_record(binding, row):
    task = binding.task
    rules = task.validation
    required = set(rules.not_null) | {f.target for f in task.fields if f.required}
    for key in required:
        if row.get(key) is None:
            raise RecordError("REQUIRED", key, "validation")
    for key, value in row.items():
        if key not in binding.target.c:
            raise RecordError("UNKNOWN_FIELD", stage="validation")
        col = binding.target.c[key]
        if value is None and not col.nullable:
            raise RecordError("NOT_NULL", key, "validation")
        limits = [
            limit
            for limit in (rules.max_length.get(key), getattr(col.type, "length", None))
            if limit
        ]
        if limits and isinstance(value, (str, bytes)) and len(value) > min(limits):
            raise RecordError("TOO_LONG", key, "validation")
    for name in rules.validators:
        if registry.validators.execute(name, row.copy()) is False:
            raise RecordError("INVALID", name, "validation")

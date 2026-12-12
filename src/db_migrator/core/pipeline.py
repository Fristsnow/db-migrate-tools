import json
from dataclasses import dataclass, field
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5

import sqlalchemy as sa

from db_migrator.database.keys import fingerprint, match, pick, serialize_key, typed
from db_migrator.mappers.field import FieldMapper, RecordError
from db_migrator.validators import validate_record

from . import registry


@dataclass
class Item:
    source_hash: str
    source_key: dict
    digest: str
    raw: dict
    existing: dict | None = None
    data: dict = field(default_factory=dict)
    pending: dict = field(default_factory=dict)
    key: dict = field(default_factory=dict)
    generated: dict = field(default_factory=dict)

    @property
    def mapped_values(self):
        # An upsert can resolve to a pre-existing primary key after transformation.
        return self.generated | self.key if self.generated else self.key


def apply_hooks(names, row):
    for name in names:
        result = registry.hooks.execute(name, row)
        if result is not None:
            row = result
    return row


def expand(spec, row):
    if not spec:
        return [row]
    original = row[spec.source]
    if original is None:
        return []
    if spec.type == "split":
        parts = str(original).split(spec.separator)
    else:
        parts = json.loads(original) if isinstance(original, str) else original
        if not isinstance(parts, list):
            raise ValueError("需要数组")
    seen = set()
    rows = []
    for value in parts:
        if spec.trim and isinstance(value, str):
            value = value.strip()
        if spec.ignore_empty and value in ("", None):
            continue
        if spec.cast:
            value = {"int": int, "str": str}[spec.cast](value)
        key = serialize_key(value)
        if spec.distinct and key in seen:
            continue
        seen.add(key)
        rows.append({**row, spec.output: value})
    return rows


class Pipeline:
    def __init__(self, binding, resolver, verify=False):
        self.binding = binding
        self.task = binding.task
        self.resolver = resolver
        self.verify = verify
        self.mapper = FieldMapper()

    def prepare(self, conn, rows, fail, skip):
        task = self.task
        items = []
        seen = set()
        for source in rows:
            key = pick(source, task.source.primary_key)
            source_hash = fingerprint(key)
            try:
                raw = apply_hooks(task.hooks.before_transform, source.copy())
                if pick(raw, task.source.primary_key) != key:
                    raise ValueError("Hook 修改了源主键")
                expanded = expand(task.expand, raw)
                for row in expanded:
                    source_key = pick(row, task.record_key)
                    digest = fingerprint(source_key)
                    if digest in seen:
                        raise RecordError("DUPLICATE_RECORD_KEY")
                    seen.add(digest)
                    items.append(Item(source_hash, source_key, digest, row))
            except (ValueError, TypeError, KeyError, IndexError, ArithmeticError) as exc:
                fail(
                    source_hash,
                    exc
                    if isinstance(exc, RecordError)
                    else RecordError("EXPAND_FAILED", stage="expand"),
                )
        mappings = self.resolver.mappings(conn, task.id, (it.digest for it in items))
        active = []
        for item in items:
            item.existing = mappings.get(item.digest)
            if item.existing and not self.verify and not self.resolver.simulate:
                if task.target.on_existing_mapping == "skip":
                    skip()
                    continue
                if task.target.on_existing_mapping == "error":
                    fail(item.source_hash, RecordError("ALREADY_MAPPED"))
                    continue
            active.append(item)
        cache = self.resolver.preload(conn, self.binding, [it.raw for it in active], self.verify)
        results = []
        for item in active:
            try:
                self.transform(conn, item, cache)
                results.append(item)
            except RecordError as exc:
                fail(item.source_hash, exc)
            except Exception as exc:
                if isinstance(exc, sa.exc.SQLAlchemyError):
                    raise
                fail(item.source_hash, RecordError("INVALID_RECORD", stage="transform"))
        return results

    def generate(self, conn, item):
        task = self.task
        spec = task.target.id_strategy
        pk = task.target.primary_key[0]
        if item.existing and (
            spec.type in ("uuid4", "database")
            or (task.target.write_mode == "upsert" and pk not in task.target.conflict_keys)
        ):
            return item.existing[pk]
        match spec.type:
            case "preserve":
                return item.raw[spec.source or task.source.primary_key[0]]
            case "uuid4":
                return str(uuid4())
            case "uuid5":
                namespace = UUID(spec.namespace) if spec.namespace else NAMESPACE_URL
                values = pick(item.raw, spec.source_fields or task.record_key)
                return str(
                    uuid5(
                        namespace,
                        serialize_key([self.resolver.plan.config.namespace, task.id, values]),
                    )
                )
            case "custom":
                return registry.generators.execute(spec.name, item.raw.copy())
            case "lookup":
                table = self.binding.target
                where = match(table, pick(item.data, spec.match_fields))
                value = conn.scalar(sa.select(table.c[pk]).where(where))
                if value is None:
                    raise RecordError("ID_LOOKUP_FAILED", pk)
                return value
            case "database":
                if self.resolver.simulate or self.verify:
                    col = self.binding.target.c[pk]
                    return (
                        -int(item.digest[:7], 16) - 1
                        if isinstance(col.type, sa.Integer)
                        else str(uuid4())
                    )
                return None

    def transform(self, conn, item, cache):
        task = self.task
        table = self.binding.target
        generated = self.binding.generated
        item.data = self.mapper.map_record(
            item.raw, task.fields, existing=item.existing, generated=generated
        )
        if generated:
            item.generated = pick(item.data, generated)
        if strategy := task.target.id_strategy:
            value = self.generate(conn, item)
            if value is not None or strategy.type != "database":
                item.data[task.target.primary_key[0]] = value
        for rel in task.relations:
            item.data[rel.target] = self.resolver.resolve(
                rel, item.raw, cache, item.pending, self.verify
            )
        item.data = apply_hooks(task.hooks.after_transform, item.data)
        validate_record(self.binding, item.data)
        if task.hooks.before_write:
            item.data = apply_hooks(task.hooks.before_write, item.data)
            validate_record(self.binding, item.data)
        if not {f.target for f in task.fields + task.relations} <= item.data.keys():
            raise RecordError("HOOK_REMOVED_FIELD")
        for name, value in item.generated.items():
            if item.data[name] != value:
                raise RecordError("GENERATED_FIELD_CHANGED", name, "validation")
        for key, value in item.data.items():
            item.data[key] = typed(table.c[key], value)
        if generated:
            item.generated = pick(item.data, generated)
        if not (
            strategy
            and strategy.type == "database"
            and not item.existing
            and not self.verify
            and not self.resolver.simulate
        ):
            item.key = pick(item.data, task.target.primary_key)
            if item.existing and serialize_key(item.key) != serialize_key(
                pick(item.existing, task.target.primary_key)
            ):
                raise RecordError("PRIMARY_KEY_CHANGED")

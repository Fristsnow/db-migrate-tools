from typing import Any, Literal
from uuid import UUID

from pydantic import Field, PositiveInt, model_validator

from .field import FieldMapping, Keys, Model, Name
from .migration import Identifier, Options
from .relation import IdRelation, RelationMapping


class Filter(Model):
    field: Name
    operator: Literal["eq", "ne", "gt", "ge", "lt", "le", "in", "not_in", "is_null", "is_not_null"]
    value: Any = None

    @model_validator(mode="after")
    def operand(self):
        if self.operator not in ("is_null", "is_not_null") and "value" not in self.model_fields_set:
            raise ValueError("筛选条件缺少 value")
        if self.operator in ("in", "not_in") and not isinstance(self.value, list):
            raise ValueError("in / not_in 需要数组")
        return self


class Source(Model):
    type: Literal["table", "sql"] = "table"
    table: Name | None = None
    sql_file: Name | None = None
    primary_key: Keys
    cursor: Keys | None = None
    filters: list[Filter] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_source(self):
        if bool(self.table) != (self.type == "table") or bool(self.sql_file) != (
            self.type == "sql"
        ):
            raise ValueError("源类型与 table / sql_file 不匹配")
        self.cursor = self.cursor or self.primary_key
        return self


class IdStrategy(Model):
    type: Literal["preserve", "uuid4", "uuid5", "database", "custom", "lookup"]
    source: Name | None = None
    target: Name | None = None
    namespace: str | None = None
    source_fields: Keys | None = None
    name: Name | None = None
    match_fields: Keys | None = None

    @model_validator(mode="after")
    def validate_id(self):
        if self.type == "uuid5" and self.namespace:
            UUID(self.namespace)
        if self.type == "custom" and not self.name:
            raise ValueError("自定义主键缺少 name")
        if self.type == "lookup" and not self.match_fields:
            raise ValueError("查找主键缺少 match_fields（映射后的唯一键）")
        return self


class Target(Model):
    table: Name
    primary_key: Keys
    write_mode: Literal["insert", "update", "upsert"] = "insert"
    id_strategy: IdStrategy | None = None
    conflict_keys: Keys | None = None
    on_existing_mapping: Literal["skip", "update", "error"] = "skip"

    @model_validator(mode="after")
    def validate_target(self):
        if self.id_strategy:
            if len(self.primary_key) != 1 or self.id_strategy.target not in (
                None,
                self.primary_key[0],
            ):
                raise ValueError("id_strategy 只能生成单列目标主键")
            if self.id_strategy.type == "database" and self.write_mode == "update":
                raise ValueError("update 不能生成数据库主键")
            if self.id_strategy.type == "lookup" and self.write_mode == "insert":
                raise ValueError("lookup 主键需使用 update / upsert")
        if self.write_mode != "upsert" and self.conflict_keys:
            raise ValueError("conflict_keys 仅供 upsert 使用")
        if self.write_mode == "upsert":
            self.conflict_keys = self.conflict_keys or self.primary_key
        return self


class Expand(Model):
    type: Literal["split", "json"]
    source: Name
    output: Name
    separator: Name = ","
    trim: bool = True
    ignore_empty: bool = True
    distinct: bool = True
    cast: Literal["int", "str"] | None = None


class Hooks(Model):
    before_transform: list[Name] = Field(default_factory=list)
    after_transform: list[Name] = Field(default_factory=list)
    before_write: list[Name] = Field(default_factory=list)


class Validation(Model):
    not_null: list[Name] = Field(default_factory=list)
    max_length: dict[Name, PositiveInt] = Field(default_factory=dict)
    validators: list[Name] = Field(default_factory=list)
    compare_fields: Keys | None = None
    sum_fields: list[Name] = Field(default_factory=list)


class Task(Model):
    schema_uri: str | None = Field(default=None, alias="$schema")
    id: Identifier
    name: str = ""
    description: str = ""
    draft: bool = False
    depends_on: list[Identifier] = Field(default_factory=list)
    source: Source
    target: Target
    fields: list[FieldMapping] = Field(default_factory=list)
    relations: list[RelationMapping] = Field(default_factory=list)
    expand: Expand | None = None
    record_key: Keys | None = None
    hooks: Hooks = Hooks()
    validation: Validation = Validation()
    handler: Name | None = None
    options: Options = Options()

    @model_validator(mode="after")
    def check_keys(self):
        self.record_key = self.record_key or self.source.primary_key
        required = set(self.source.primary_key)
        if self.expand:
            required.add(self.expand.output)
        if not required.issubset(self.record_key):
            raise ValueError("record_key 必须包含源主键与展开字段")
        for keys in (
            self.source.primary_key,
            self.source.cursor,
            self.target.primary_key,
            self.record_key,
            self.target.conflict_keys or [],
        ):
            if len(set(keys)) != len(keys):
                raise ValueError("键中有重复字段")
        names = [x.target for x in self.fields + self.relations]
        if self.target.id_strategy:
            names.extend(self.target.primary_key)
        if len(set(names)) != len(names):
            raise ValueError("目标字段重复赋值")
        return self

    @property
    def deferred(self):
        return [r for r in self.relations if isinstance(r, IdRelation) and r.phase == "deferred"]

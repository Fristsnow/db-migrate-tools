from typing import Annotated, Any, Literal

from pydantic import Field, model_validator

from .field import Keys, Model, Name


class Condition(Model):
    source: Name
    target: Name


class Lookup(Model):
    table: Name
    match_field: Name | None = None
    conditions: list[Condition] = Field(default_factory=list)
    return_field: Name


class Relation(Model):
    target: Name
    required: bool = True
    on_missing: Literal["error", "null", "default", "skip_record"] = "error"
    default: Any = None

    @model_validator(mode="after")
    def missing(self):
        if self.on_missing == "default" and "default" not in self.model_fields_set:
            raise ValueError("缺少关系默认值")
        return self


class IdRelation(Relation):
    type: Literal["id_mapping", "self_reference", "deferred"]
    source: Name | Keys
    reference_task: Name
    reference_field: Name | None = None
    root_values: list[Any] = Field(default_factory=list)
    phase: Literal["immediate", "deferred"] = "immediate"

    @model_validator(mode="after")
    def deferred(self):
        if self.type == "deferred":
            self.phase = "deferred"
        if self.phase == "deferred" and self.on_missing == "skip_record":
            raise ValueError("回填时无法跳过已提交的记录")
        return self

    @property
    def sources(self):
        return [self.source] if isinstance(self.source, str) else self.source


class LookupRelation(Relation):
    type: Literal["lookup"]
    source: Name | None = None
    lookup: Lookup
    on_multiple: Literal["error"] = "error"

    @model_validator(mode="after")
    def matches(self):
        if self.lookup.conditions:
            if self.source or self.lookup.match_field:
                raise ValueError("复合查找只能配置 conditions")
        elif not self.source or not self.lookup.match_field:
            raise ValueError("查找缺少 source 或 match_field")
        return self

    @property
    def pairs(self):
        if self.lookup.conditions:
            return [(x.source, x.target) for x in self.lookup.conditions]
        return [(self.source, self.lookup.match_field)]


class ConstantRelation(Model):
    type: Literal["constant"]
    target: Name
    constant: Any


class CustomRelation(Relation):
    type: Literal["custom"]
    name: Name
    params: dict[str, Any] = Field(default_factory=dict)


RelationMapping = Annotated[
    IdRelation | LookupRelation | ConstantRelation | CustomRelation, Field(discriminator="type")
]

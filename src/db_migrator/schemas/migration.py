from typing import Annotated, Literal

from pydantic import Field, NonNegativeInt, PositiveInt, model_validator

from .field import Model, Name

Identifier = Annotated[str, Field(pattern=r"^[a-zA-Z0-9_.-]+$", max_length=128)]


class Retry(Model):
    times: NonNegativeInt = 0
    interval_seconds: float = Field(default=1, ge=0)


class Options(Model):
    batch_size: PositiveInt = 1000
    transaction_scope: Literal["batch"] = "batch"
    error_strategy: Literal["stop", "skip_record", "quarantine"] = "stop"
    max_errors: PositiveInt = 100
    enable_checkpoint: bool = True
    enable_rollback: bool = False
    retry: Retry = Retry()
    relation_lookup_batch_size: PositiveInt = 500
    enable_bulk_insert: bool = True


class Defaults(Options):
    max_workers: int = Field(default=1, ge=1, le=10)


class Metadata(Model):
    storage: Literal["target"] = "target"
    table_prefix: str = Field(default="_migration_", pattern=r"^[a-zA-Z_][a-zA-Z0-9_]{0,39}$")


class TaskRef(Model):
    id: Identifier
    file: Name
    enabled: bool = True


class Migration(Model):
    schema_uri: str | None = Field(default=None, alias="$schema")
    name: Name
    version: str = "1.0"
    namespace: Identifier
    description: str = ""
    defaults: Defaults = Defaults()
    metadata: Metadata = Metadata()
    tasks: list[TaskRef] = Field(min_length=1)

    @model_validator(mode="after")
    def unique(self):
        if len({r.id.casefold() for r in self.tasks}) != len(self.tasks):
            raise ValueError("任务 ID 重复")
        if not any(r.enabled for r in self.tasks):
            raise ValueError("没有启用的任务")
        return self

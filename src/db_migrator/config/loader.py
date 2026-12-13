import json
import re
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

from db_migrator.core import registry
from db_migrator.core.dependency import DependencyResolver
from db_migrator.schemas.mapping import Task
from db_migrator.schemas.migration import Migration
from db_migrator.schemas.relation import CustomRelation, IdRelation


@dataclass
class Plan:
    config: Migration
    tasks: dict[str, Task]
    queries: dict[str, str]
    digest: str

    def select(self, task=None, with_dependencies=False):
        if not task:
            return list(self.tasks.values())
        if task not in self.tasks:
            raise ValueError(f"任务不存在或未启用 {task}")
        names = {task}
        if with_dependencies:
            for item in reversed(self.tasks.values()):
                if item.id in names:
                    names.update(item.depends_on)
        return [item for item in self.tasks.values() if item.id in names]


def validate_plugins(task):
    for field in task.fields:
        registry.transform_registry.validate_field(field)
    for name in task.hooks.before_transform + task.hooks.after_transform + task.hooks.before_write:
        registry.hooks.check(name, None)
    for name in task.validation.validators:
        registry.validators.check(name, None)
    for rel in task.relations:
        if isinstance(rel, CustomRelation):
            registry.relations.check(rel.name, None, **rel.params)
    if task.handler:
        registry.handlers.check(task.handler, None, None, None)
    if (strategy := task.target.id_strategy) and strategy.type == "custom":
        registry.generators.check(strategy.name, None)


def unique_pairs(pairs):
    result = {}
    for name, value in pairs:
        if name in result:
            raise ValueError(f"重复 JSON 键 {name}")
        result[name] = value
    return result


def load_plan(path: Path | str, *, drafts: dict[Path, str] | None = None) -> Plan:
    """Validate the exact text of pending UI edits before replacing any files."""
    import plugins

    path = Path(path).resolve()
    digest = sha256()
    for module in sorted(Path(plugins.__file__).parent.rglob("*.py")):
        digest.update(sha256(module.read_bytes()).digest())

    def read(filename, sql=False):
        file = (path.parent / filename).resolve()
        if not file.is_relative_to(path.parent):
            raise ValueError(f"引用文件超出配置目录 {filename}")
        data = drafts[file] if drafts and file in drafts else file.read_text(encoding="utf-8-sig")
        digest.update(sha256(data.encode()).digest())
        if sql:
            return data
        try:
            return json.loads(data, object_pairs_hook=unique_pairs)
        except ValueError as exc:
            raise ValueError(f"{filename} JSON 错误 {exc}") from exc

    config = Migration.model_validate(read(path.name))
    tasks = {}
    queries = {}
    for ref in config.tasks:
        if not ref.enabled:
            continue
        raw = read(ref.file)
        task = Task.model_validate(raw)
        if task.id != ref.id or task.draft:
            raise ValueError(f"{ref.file} 未审核草稿或任务 ID 不匹配")
        task.options = config.defaults.model_copy(
            update=task.options.model_dump(exclude_unset=True, exclude={"retry"})
        )
        if "retry" in raw.get("options", {}):
            task.options.retry = config.defaults.retry.model_copy(update=raw["options"]["retry"])
        for field in task.fields:
            if field.dictionary_file:
                values = read(field.dictionary_file)
                if not isinstance(values, dict):
                    raise ValueError(f"字典必须为 JSON 对象 {field.dictionary_file}")
                field.dictionary = values
        if task.source.sql_file:
            sql = read(task.source.sql_file, True).strip().removesuffix(";")
            if not re.match(r"(?i)^(select|with)\b", sql) or ";" in sql:
                raise ValueError(f"{task.id} 仅支持单条 SELECT 查询")
            queries[task.id] = sql
        validate_plugins(task)
        tasks[task.id] = task

    for task in tasks.values():
        for rel in task.relations:
            if not isinstance(rel, IdRelation):
                continue
            ref_task = tasks.get(rel.reference_task)
            if not ref_task or len(rel.sources) != len(ref_task.record_key or []):
                raise ValueError(f"{task.id}.{rel.target} 引用无效或引用键列数不匹配")
            if rel.type == "self_reference" and ref_task != task:
                raise ValueError(f"{task.id} 自关联必须引用自身")
            pk = ref_task.target.primary_key
            if not rel.reference_field and len(pk) == 1:
                rel.reference_field = pk[0]
            generated = registry.transform_registry.generated_fields(ref_task.fields)
            if rel.reference_field not in pk and rel.reference_field not in generated:
                raise ValueError(f"{task.id} 需指定有效的 reference_field")
            if rel.phase == "immediate" and ref_task.id not in task.depends_on:
                task.depends_on.append(ref_task.id)
    order = DependencyResolver().resolve({k: v.depends_on for k, v in tasks.items()})
    return Plan(config, {name: tasks[name] for name in order}, queries, digest.hexdigest())

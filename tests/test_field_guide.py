import json
from inspect import signature
from pathlib import Path

from db_migrator.core.registry import transform_registry
from db_migrator.schemas.field import TransformConfig
from db_migrator.schemas.mapping import Task
from db_migrator.schemas.migration import Migration

ROOT = Path(__file__).resolve().parents[1]
BOOK = json.loads((ROOT / "docs/field-config.json").read_text(encoding="utf-8"))
SECTIONS = {s["id"]: s for s in BOOK["章节"]}


def keys(section):
    return set(SECTIONS[section]["配置项"])


def test_guide_covers_config_models():
    expected = {
        "Task": keys("task"),
        "Source": keys("source"),
        "Filter": keys("filter"),
        "Target": keys("target"),
        "IdStrategy": keys("strategy"),
        "FieldMapping": keys("fields"),
        "TransformConfig": keys("transform"),
        "Expand": keys("expand"),
        "Hooks": keys("hooks"),
        "Validation": keys("validation"),
        "Migration": keys("migration"),
        "TaskRef": keys("tasks"),
        "Metadata": keys("metadata"),
        "Defaults": keys("options"),
        "Options": keys("options") - {"max_workers"},
        "Retry": keys("retry"),
        "IdRelation": keys("relation") | keys("reference"),
        "ConstantRelation": {"type", "target", "constant"},
        "CustomRelation": keys("relation") | (keys("other") - {"constant"}),
        "LookupRelation": keys("relation") | {k for k in keys("lookup") if "." not in k},
        "Lookup": {k.split(".")[1] for k in keys("lookup") if k.count(".") == 1},
        "Condition": {k.split(".")[2] for k in keys("lookup") if k.count(".") == 2},
    }
    assert "constant" in keys("other")
    actual = {}
    for model in (Task, Migration):
        schema = model.model_json_schema()
        actual[model.__name__] = set(schema["properties"])
        for name, child in schema["$defs"].items():
            actual[name] = set(child["properties"])
    assert actual == expected
    for section in SECTIONS.values():
        for item in section.get("配置项", {}).values():
            assert {"类型", "必填条件", "省略时", "用法", "示例"} <= item.keys()


def test_guide_examples_and_transform_parameters(plan):
    quick = BOOK["快速上手"]
    assert quick["完整任务"] == json.loads((ROOT / quick["完整任务路径"]).read_text("utf-8"))
    assert SECTIONS["migration"]["示例"][0]["配置"] == json.loads(
        (ROOT / "configs/migration.json").read_text("utf-8")
    )
    transforms = SECTIONS["transform"]["转换器"]
    assert transforms.keys() == transform_registry.functions.keys()
    for name, info in transforms.items():
        step = TransformConfig.model_validate(info["配置"])
        assert step.name == name
        transform_registry.check(name, None, **step.params)
        params = list(signature(transform_registry.get(name)).parameters)[1:]
        assert set(params) == info["参数"].keys()
        for param in info["参数"].values():
            assert {"类型", "必填条件", "省略时", "用法", "示例"} <= param.keys()

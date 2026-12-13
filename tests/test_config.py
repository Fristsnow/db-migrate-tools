import json
from datetime import datetime
from decimal import Decimal
from uuid import UUID

import pytest
from pydantic import ValidationError
from sqlalchemy import text

from db_migrator.config.loader import load_plan
from db_migrator.config.settings import SourceDatabaseSettings, TargetDatabaseSettings
from db_migrator.core.dependency import DependencyResolver
from db_migrator.core.registry import transform_registry
from db_migrator.database.engine import engine
from db_migrator.database.keys import serialize_key
from db_migrator.mappers.field import FieldMapper, RecordError
from db_migrator.schemas.field import FieldMapping


@pytest.mark.parametrize(
    "options",
    [
        {},
        {"source": "a", "constant": None},
        {"source": "x", "unknown": 1},
        {"source": "a", "dictionary": {}, "dictionary_file": "map.json"},
        {"source": "a", "on_unmapped": "default"},
        {"sources": []},
        {"source": "a", "required": "false"},
    ],
)
def test_invalid_field(options):
    with pytest.raises(ValidationError):
        FieldMapping(target="b", **options)


def test_fields(plan):
    fields = [
        FieldMapping(source="flag", target="flag", default=True),
        FieldMapping(source="zero", target="zero", default=42),
        FieldMapping(constant=None, target="missing", default="ok"),
        FieldMapping(
            sources=["x", "y", "z"],
            target="full",
            transforms=[{"name": "concat", "params": {"separator": "-"}}],
        ),
        FieldMapping(
            source="gps",
            target="lon",
            transforms=[{"name": "split", "params": {"index": 1}}, {"name": "to_decimal"}],
        ),
    ]
    mapped = FieldMapper().map_record(
        {"flag": False, "zero": 0, "x": "X", "y": None, "z": "Z", "gps": "2,4.3"}, fields
    )
    assert mapped == {
        "flag": False,
        "zero": 0,
        "missing": "ok",
        "full": "X-Z",
        "lon": Decimal("4.3"),
    }
    with pytest.raises(RecordError, match="UNMAPPED_VALUE"):
        FieldMapper().map_record({"state": 9}, [plan.tasks["user"].fields[4]])
    dt = transform_registry.execute(
        "parse_datetime",
        "2024-02-01 08:00:00",
        format="%Y-%m-%d %H:%M:%S",
        source_timezone="Asia/Shanghai",
        target_timezone="UTC",
    )
    assert dt.hour == 0
    assert (
        transform_registry.execute("normalize_legacy_username", " Foo ", prefix="old_") == "old_foo"
    )


def test_keys_and_secrets():
    big = "1234567890123456789012345678901234567890"
    assert serialize_key(Decimal(big + ".000")) == '"' + big + '"'
    assert transform_registry.execute("to_decimal", big, factor="0.01", scale=2) == Decimal(
        big[:-2] + "." + big[-2:]
    )
    assert (
        serialize_key({"b": Decimal("2.10"), "a": datetime(2025, 1, 1), "c": UUID(int=0)})
        == '{"a":"2025-01-01T00:00:00","b":"2.1","c":"00000000-0000-0000-0000-000000000000"}'
    )
    settings = TargetDatabaseSettings(
        url=None, driver="mysql+pymysql", username="user", database="demo", password="test@password"
    )
    assert settings.build_url().password == "test@password"
    assert "test@password" not in str(settings.build_url())


@pytest.mark.parametrize("settings", [SourceDatabaseSettings, TargetDatabaseSettings])
@pytest.mark.parametrize(
    ("short", "driver"),
    [("mysql", "mysql+pymysql"), ("postgresql", "postgresql+psycopg")],
)
def test_default_drivers_for_fields_and_urls(settings, short, driver):
    separate = settings(
        _env_file=None, url=None, driver=short, database="example", port=3310
    ).build_url()
    complete = settings(
        _env_file=None,
        url=f"{short}://test:a%40b@localhost:3310/example?option=value",
    ).build_url()
    assert separate.drivername == complete.drivername == driver
    assert separate.port == complete.port == 3310
    assert complete.password == "a@b" and complete.query["option"] == "value"
    db = engine(separate)
    try:
        assert db.dialect.driver == driver.split("+")[1]
    finally:
        db.dispose()


def test_custom_driver_is_preserved_and_missing_module_is_actionable(monkeypatch):
    url = TargetDatabaseSettings(
        _env_file=None, url="mysql+mysqldb://test:secret@localhost/db"
    ).build_url()
    assert url.drivername == "mysql+mysqldb"

    def missing(*args, **kwargs):
        raise ModuleNotFoundError("secret", name="MySQLdb")

    monkeypatch.setattr("sqlalchemy.create_engine", missing)
    with pytest.raises(ValueError, match=r"目标库.*MySQLdb.*mysql\+pymysql") as error:
        engine(url)
    assert "secret" not in str(error.value)


def test_graph(plan):
    resolver = DependencyResolver()
    assert resolver.resolve({"b": ["a"], "a": []}) == ["a", "b"]
    assert [x.id for x in plan.select("user_role", True)] == [
        "department",
        "role",
        "user",
        "user_role",
    ]
    with pytest.raises(ValueError, match="未定义"):
        resolver.resolve({"a": ["b"]})
    with pytest.raises(ValueError, match="循环"):
        resolver.resolve({"a": ["b"], "b": ["a"]})


def test_invalid_config(tmp_path):
    path = tmp_path / "migration.json"
    path.write_text(
        json.dumps({"name": "a", "namespace": "test", "tasks": [{"id": "t", "file": "t.json"}]})
    )
    data = {
        "id": "t",
        "source": {"table": "a", "primary_key": ["id"]},
        "target": {"table": "b", "primary_key": ["id"]},
        "fields": [{"source": "id", "target": "id", "transforms": [{"name": "unknown"}]}],
    }
    (tmp_path / "t.json").write_text(json.dumps(data))
    with pytest.raises(ValueError, match="未注册"):
        load_plan(path)
    data["draft"] = True
    (tmp_path / "t.json").write_text(json.dumps(data))
    with pytest.raises(ValueError, match="草稿"):
        load_plan(path)


def test_join_uniqueness_and_required_field(manager):
    task = manager.plan.tasks["order"]
    manager.plan.queries["order"] += " UNION ALL " + manager.plan.queries["order"]
    with pytest.raises(ValueError, match="不唯一"):
        manager.validate([task])
    task = manager.plan.tasks["user"]
    task.fields = task.fields[1:]
    with pytest.raises(ValueError, match="缺少非空"):
        manager.validate([task])
    with manager.source.begin() as conn:
        conn.execute(text("UPDATE old_user SET state=NULL"))
    task.source.cursor = ["state"]
    with pytest.raises(ValueError, match="不唯一|空值"):
        manager.validate([task])

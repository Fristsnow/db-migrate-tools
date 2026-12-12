import json
from uuid import UUID, uuid4

import pytest
import sqlalchemy as sa

from db_migrator.analyzer import compare
from db_migrator.config.loader import load_plan
from db_migrator.core.manager import MigrationManager
from db_migrator.core.registry import register_transform, transform_registry
from db_migrator.core.rollback import rollback_run
from db_migrator.mappers.field import RecordError
from db_migrator.reporting import verify_task
from db_migrator.schemas.field import FieldMapping
from db_migrator.schemas.mapping import Task


def generated(target, source="serial_no", **params):
    return {"source": source, "target": target, "transforms": [{"name": "uuid4", "params": params}]}


@pytest.fixture
def assets(manager, tmp_path):
    with manager.source.begin() as conn:
        conn.exec_driver_sql("CREATE TABLE legacy_asset(serial_no INTEGER PRIMARY KEY, label TEXT)")
        conn.exec_driver_sql("INSERT INTO legacy_asset VALUES (0,'A'), (1,'B')")
    with manager.target.begin() as conn:
        conn.exec_driver_sql("""CREATE TABLE asset (
            asset_uid VARCHAR(36) PRIMARY KEY, public_uid VARCHAR(32) UNIQUE NOT NULL,
            legacy_no INTEGER UNIQUE NOT NULL, label TEXT)""")
        conn.exec_driver_sql("""CREATE TABLE link (
            serial_no INTEGER PRIMARY KEY, asset_key VARCHAR(36) REFERENCES asset(asset_uid),
            public_key VARCHAR(32) REFERENCES asset(public_uid))""")
    asset = {
        "id": "asset",
        "source": {"table": "legacy_asset", "primary_key": ["serial_no"]},
        "target": {"table": "asset", "primary_key": ["asset_uid"], "on_existing_mapping": "update"},
        "fields": [
            generated("asset_uid"),
            generated("public_uid", format="hex"),
            {"source": "serial_no", "target": "legacy_no"},
            {"source": "label", "target": "label"},
        ],
    }
    link = {
        "id": "link",
        "source": asset["source"],
        "target": {"table": "link", "primary_key": ["serial_no"]},
        "fields": [{"source": "serial_no", "target": "serial_no"}],
        "relations": [
            {
                "type": "id_mapping",
                "source": "serial_no",
                "target": "asset_key",
                "reference_task": "asset",
            },
            {
                "type": "id_mapping",
                "source": "serial_no",
                "target": "public_key",
                "reference_task": "asset",
                "reference_field": "public_uid",
            },
        ],
    }
    refs = []
    for task in (link, asset):
        path = tmp_path / (task["id"] + ".json")
        path.write_text(json.dumps(task))
        refs.append({"id": task["id"], "file": path.name})
    config = tmp_path / "global.json"
    config.write_text(
        json.dumps(
            {"name": "test", "namespace": "test", "tasks": refs, "defaults": {"batch_size": 1}}
        )
    )
    return MigrationManager(manager.source, manager.target, load_plan(config))


def read_assets(manager):
    with manager.target.connect() as conn:
        return conn.exec_driver_sql(
            "SELECT asset_uid,public_uid,legacy_no FROM asset ORDER BY legacy_no"
        ).all()


def test_independent_ids_relations_resume_and_verify(assets):
    tasks = assets.plan.select("link", True)
    assert [t.id for t in tasks] == ["asset", "link"]
    assert assets.execute(tasks, "dry-run")["status"] == "completed"
    assert not read_assets(assets)
    assert not sa.inspect(assets.target).has_table(assets.repo.mapping.name)
    assets.execute(tasks)
    first = read_assets(assets)
    assert [row.legacy_no for row in first] == [0, 1]
    ids = {UUID(value) for row in first for value in (row.asset_uid, row.public_uid)}
    assert len(ids) == 4 and all(identifier.version == 4 for identifier in ids)
    assert all(len(row.asset_uid) == 36 and len(row.public_uid) == 32 for row in first)
    with assets.target.connect() as conn:
        assert (
            conn.exec_driver_sql(
                "SELECT asset_key,public_key,serial_no FROM link ORDER BY serial_no"
            ).all()
            == first
        )
        keys = [
            json.loads(k)
            for k in conn.scalars(
                sa.select(assets.repo.mapping.c.target_key).where(
                    assets.repo.mapping.c.task_id == "asset"
                )
            )
        ]
        assert all(set(k) == {"asset_uid", "public_uid"} for k in keys)
    with assets.source.begin() as conn:
        conn.exec_driver_sql("UPDATE legacy_asset SET label='changed' WHERE serial_no=0")
    assets.execute(tasks)
    assert read_assets(assets) == first
    with assets.source.begin() as conn:
        conn.exec_driver_sql("INSERT INTO legacy_asset VALUES (2,'C')")
    assets.execute(tasks, "resume")
    assert read_assets(assets)[:2] == first
    assert len(read_assets(assets)) == 3
    assert all(verify_task(assets, b)["ok"] for b in assets.validate(tasks))


def test_composite_key_and_legacy_id_strategy(manager):
    with manager.target.begin() as conn:
        conn.exec_driver_sql(
            "CREATE TABLE pairs(tenant INTEGER, member TEXT, PRIMARY KEY(tenant,member))"
        )
        conn.exec_driver_sql(
            "CREATE TABLE profiles(row_no INTEGER PRIMARY KEY, public_id TEXT UNIQUE)"
        )
    for table, pk, fields, strategy in (
        (
            "pairs",
            ["tenant", "member"],
            [{"constant": 3, "target": "tenant"}, generated("member", "role_id")],
            None,
        ),
        ("profiles", ["row_no"], [generated("public_id", "role_id")], {"type": "database"}),
    ):
        task = Task.model_validate(
            {
                "id": table,
                "source": {"table": "old_role", "primary_key": ["role_id"]},
                "target": {
                    "table": table,
                    "primary_key": pk,
                    "id_strategy": strategy,
                    "on_existing_mapping": "update",
                },
                "fields": fields,
            }
        )
        manager.plan.tasks[table] = task
        manager.execute([task])
        with manager.target.connect() as conn:
            original = conn.exec_driver_sql(f"SELECT * FROM {table} ORDER BY 2").all()
        assert len(original) == 2 and all(UUID(row[1]).version == 4 for row in original)
        manager.execute([task])
        assert verify_task(manager, manager.validate([task])[0])["ok"]
        with manager.target.connect() as conn:
            assert original == conn.exec_driver_sql(f"SELECT * FROM {table} ORDER BY 2").all()


def test_upsert_preserves_existing_identifiers(assets):
    task = assets.plan.tasks["asset"]
    task.target.write_mode = "upsert"
    task.target.conflict_keys = ["legacy_no"]
    existing = (str(uuid4()), uuid4().hex, 0)
    with assets.target.begin() as conn:
        conn.exec_driver_sql(
            "INSERT INTO asset(asset_uid,public_uid,legacy_no) VALUES (?,?,?)", existing
        )
    assets.execute([task])
    assets.execute([task])
    assert read_assets(assets)[0] == existing
    assert verify_task(assets, assets.validate([task])[0])["ok"]
    with assets.target.begin() as conn:
        conn.exec_driver_sql("UPDATE asset SET public_uid=? WHERE legacy_no=0", (uuid4().hex,))
    assert verify_task(assets, assets.validate([task])[0])["mismatches"] == 1


def test_uuid_fields_survive_retry_and_rollback(assets):
    task = assets.plan.tasks["asset"]
    task.target.on_existing_mapping = "skip"
    task.options.enable_rollback = True
    with assets.target.begin() as conn:
        conn.exec_driver_sql(
            "CREATE TRIGGER fail_insert BEFORE INSERT ON asset WHEN NEW.legacy_no=1 BEGIN SELECT RAISE(ABORT, 'retry'); END"
        )
    with pytest.raises(RecordError, match="DATABASE_CONSTRAINT"):
        assets.execute([task])
    first = read_assets(assets)
    assert len(first) == 1
    with assets.target.begin() as conn:
        conn.exec_driver_sql("DROP TRIGGER fail_insert")
    assets.execute([task], "retry")
    assert read_assets(assets)[:1] == first
    assert verify_task(assets, assets.validate([task])[0])["ok"]
    with assets.source.begin() as conn:
        conn.exec_driver_sql("INSERT INTO legacy_asset VALUES (2,'C')")
    run = assets.execute([task])
    assert rollback_run(assets, run["run_id"], apply=True)["rows"] == {"asset": 1}
    assert len(read_assets(assets)) == 2


def test_invalid_generation_is_rejected(assets):
    task = assets.plan.tasks["asset"]
    task.fields[1] = FieldMapping.model_validate(generated("public_uid"))
    with pytest.raises(ValueError, match="36"):
        assets.validate([task])
    task.fields[1] = FieldMapping.model_validate(generated("public_uid", format="hex"))
    task.fields[2] = FieldMapping.model_validate(generated("legacy_no"))
    with pytest.raises(ValueError, match="UUID"):
        assets.validate([task])
    link = assets.plan.tasks["link"]
    link.relations = []
    link.fields.append(FieldMapping.model_validate(generated("asset_key")))
    with pytest.raises(ValueError, match="外键"):
        assets.validate([link])


def test_compact_draft_and_deferred_reference(assets):
    _, draft = compare(
        assets.source, assets.target, "legacy_asset", "asset", uuid4_fields=["public_uid"]
    )
    selected = [f for f in draft["fields"] if "transforms" in f]
    assert len(selected) == 1 and selected[0]["target"] == "public_uid"
    assert selected[0]["transforms"] == [{"name": "uuid4", "params": {"format": "hex"}}]
    asset, link = assets.plan.select()
    link.relations[1].phase = "deferred"
    assets.execute([asset, link], "dry-run")
    assets.execute([asset, link])
    assert verify_task(assets, assets.validate([link])[0])["ok"]


def test_registered_generator_runs_once_per_output(assets, monkeypatch):
    monkeypatch.setattr(transform_registry, "functions", transform_registry.functions.copy())
    monkeypatch.setattr(
        transform_registry, "generate_once", transform_registry.generate_once.copy()
    )
    calls = []

    @register_transform("external_identifier", generate_once=True)
    def external_identifier(value, *, prefix):
        calls.append(value)
        return prefix + str(value)

    task = assets.plan.tasks["asset"]
    task.fields[1] = FieldMapping(
        source="serial_no",
        target="public_uid",
        transforms=[{"name": "external_identifier", "params": {"prefix": "asset-"}}],
    )
    assets.execute([task])
    assets.execute([task])
    assert verify_task(assets, assets.validate([task])[0])["ok"]
    assert calls == [0, 1]
    assert [r.public_uid for r in read_assets(assets)] == ["asset-0", "asset-1"]

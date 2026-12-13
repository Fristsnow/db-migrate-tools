import json

import pytest
import sqlalchemy as sa

from db_migrator.core import registry
from db_migrator.database.engine import engine
from db_migrator.mappers.field import RecordError
from db_migrator.reporting import verify_task
from db_migrator.schemas.mapping import Task
from db_migrator.schemas.relation import LookupRelation


def scalar(db, sql):
    with db.connect() as c:
        return c.scalar(sa.text(sql))


def edit(db, sql):
    with db.begin() as c:
        c.exec_driver_sql(sql)


def test_full_cycle(manager):
    tasks = manager.plan.select()
    for task in tasks:
        task.options.batch_size = 1
    tables = sa.inspect(manager.target).get_table_names()
    result = manager.execute(tasks, "dry-run")
    assert result["tasks"]["user_role"]["success_count"] == 3
    assert sa.inspect(manager.target).get_table_names() == tables
    assert scalar(manager.target, "SELECT count(*) FROM sys_department") == 0
    result = manager.execute(tasks)
    assert result["status"] == "completed"
    assert scalar(manager.target, "SELECT count(*) FROM _migration_id_mapping") == 11
    assert (
        scalar(
            manager.target,
            "SELECT p.name FROM sys_department c JOIN sys_department p ON c.parent_id=p.id",
        )
        == "总部"
    )
    assert (
        scalar(manager.target, "SELECT count(*) FROM sys_user WHERE enabled=0 AND username='test2'")
        == 1
    )
    assert scalar(manager.target, "SELECT count(*) FROM _migration_batch") == 10
    assert all(verify_task(manager, b)["ok"] for b in manager.validate(tasks))
    result = manager.execute(tasks)
    assert sum(r["skipped_count"] for r in result["tasks"].values()) == 11
    edit(manager.target, "UPDATE sales_order SET amount=0")
    check = verify_task(manager, manager.validate([tasks[-1]])[0])
    assert not check["ok"] and check["mismatches"] == 2
    assert check["sums"]["amount"]["expected"] == "3.69"


def test_atomic_batch_and_resume(manager, monkeypatch):
    task = manager.plan.tasks["department"]
    task.options.batch_size = 1
    repo = manager.repo
    original = repo.commit_page

    def interrupt(*args):
        original(*args)
        if args[4] == {"dept_id": 2}:
            raise RuntimeError("interrupted")

    monkeypatch.setattr(repo, "commit_page", interrupt)
    with pytest.raises(RuntimeError, match="interrupted"):
        manager.execute([task])
    assert scalar(manager.target, "SELECT count(*) FROM sys_department") == 1
    assert scalar(manager.target, "SELECT count(*) FROM _migration_id_mapping") == 1
    assert scalar(manager.target, "SELECT count(*) FROM _migration_deferred_relation") == 1
    with manager.target.connect() as conn:
        assert json.loads(repo.get_checkpoint(conn, task.id)["last_cursor"]) == {"dept_id": 1}
    monkeypatch.setattr(repo, "commit_page", original)
    digest = manager.plan.digest
    manager.plan.digest = "changed"
    with pytest.raises(ValueError, match="配置已改变"):
        manager.execute([task], "resume")
    manager.plan.digest = digest
    manager.execute([task], "resume")
    assert verify_task(manager, manager.validate([task])[0])["ok"]
    edit(manager.source, "INSERT INTO old_dept VALUES(3,'test',1)")
    manager.execute([task], "resume")
    assert scalar(manager.target, "SELECT count(*) FROM sys_department") == 3


@pytest.mark.parametrize("strategy", ["quarantine", "skip_record"])
def test_isolate_and_retry(manager, strategy):
    task = manager.plan.tasks["user"]
    task.options.error_strategy = strategy
    edit(manager.source, "UPDATE old_user SET user_name='test1' WHERE user_id=2")
    result = manager.execute(manager.plan.select("user", True))
    assert result["status"] == "partial"
    assert result["tasks"]["user"]["failed_count"] == 1
    assert scalar(manager.target, "SELECT count(*) FROM sys_user") == 1
    assert scalar(manager.target, "SELECT strategy FROM _migration_error") == strategy
    assert (
        scalar(manager.target, "SELECT count(*) FROM _migration_id_mapping WHERE task_id='user'")
        == 1
    )
    edit(manager.source, "UPDATE old_user SET user_name='test2' WHERE user_id=2")
    result = manager.execute([task], "retry")
    assert result["tasks"]["user"]["read_count"] == 1
    assert scalar(manager.target, "SELECT count(*) FROM _migration_error WHERE NOT resolved") == 0
    assert verify_task(manager, manager.validate([task])[0])["ok"]


def test_stop_and_retry_expansion(manager):
    tasks = manager.plan.select("user_role", True)
    edit(manager.source, "UPDATE old_user SET role_ids='1,999' WHERE user_id=1")
    with pytest.raises(RecordError, match="RELATION_NOT_FOUND"):
        manager.execute(tasks)
    assert scalar(manager.target, "SELECT count(*) FROM sys_user_role") == 0
    assert scalar(manager.target, "SELECT count(*) FROM _migration_error WHERE NOT resolved") == 1
    edit(manager.source, "UPDATE old_user SET role_ids='1,2' WHERE user_id=1")
    manager.execute(tasks, "resume")
    assert all(verify_task(manager, b)["ok"] for b in manager.validate(tasks))


def test_hook_revalidation_and_handler_transaction(manager, monkeypatch):
    task = manager.plan.tasks["role"]
    task.hooks.before_write = ["invalidate"]
    monkeypatch.setitem(registry.hooks.functions, "invalidate", lambda row: row.update(name=None))
    with pytest.raises(RecordError, match="NOT_NULL"):
        manager.execute([task])
    task.hooks.before_write = []

    def handler(conn, raw, row):
        conn.exec_driver_sql("INSERT INTO audit VALUES (1)")
        raise RuntimeError("failed handler")

    monkeypatch.setitem(registry.handlers.functions, "audit", handler)
    task.handler = "audit"
    edit(manager.target, "CREATE TABLE audit(id INTEGER)")
    with pytest.raises(RuntimeError):
        manager.execute([task])
    assert scalar(manager.target, "SELECT count(*) FROM audit") == 0
    assert scalar(manager.target, "SELECT count(*) FROM sys_role") == 0


def test_name_lookup_rejects_ambiguous_and_missing_names(manager):
    user = manager.plan.tasks["user"]
    user.relations = [
        LookupRelation(
            type="lookup",
            target="department_id",
            source="dept_name",
            lookup={"table": "sys_department", "match_field": "name", "return_field": "id"},
        )
    ]
    manager.execute(manager.plan.select("department"))
    edit(manager.target, "UPDATE sys_department SET name='开发组'")
    with pytest.raises(RecordError, match="MULTIPLE_MATCHES"):
        manager.execute([user], mode="dry-run")
    edit(manager.target, "UPDATE sys_department SET name='其他' WHERE parent_id IS NULL")
    with pytest.raises(RecordError, match="RELATION_NOT_FOUND"):
        manager.execute([user], mode="dry-run")
    assert scalar(manager.target, "SELECT COUNT(*) FROM sys_user") == 0
    user.relations[0].on_missing = "null"
    manager.execute([user])
    assert (
        scalar(manager.target, "SELECT department_id FROM sys_user WHERE username='test2'") is None
    )
    assert (
        scalar(
            manager.target,
            "SELECT name FROM sys_user u JOIN sys_department d ON u.department_id=d.id "
            "WHERE u.username='test1'",
        )
        == "开发组"
    )


def test_lookup_and_update(manager):
    task = manager.plan.tasks["user"]
    task.relations = [
        LookupRelation(
            type="lookup",
            target="department_id",
            lookup={
                "table": "codebook",
                "conditions": [
                    {"source": "dept_id", "target": "old_id"},
                    {"source": "state", "target": "state"},
                ],
                "return_field": "id",
            },
        )
    ]
    manager.execute(manager.plan.select("department"))
    edit(
        manager.target,
        "CREATE TABLE codebook AS SELECT id, 1 AS old_id, 1 AS state FROM sys_department WHERE parent_id IS NOT NULL UNION ALL SELECT id,2,0 FROM sys_department WHERE parent_id IS NULL",
    )
    manager.execute([task])
    edit(manager.source, "UPDATE old_user SET user_name='new' WHERE user_id=2")
    task.target.on_existing_mapping = "update"
    manager.execute([task])
    assert scalar(manager.target, "SELECT count(*) FROM sys_user WHERE username='new'") == 1
    assert verify_task(manager, manager.validate([task])[0])["ok"]


def test_composite_and_upsert(manager):
    edit(manager.source, "CREATE TABLE src(a INTEGER,b INTEGER,name TEXT, PRIMARY KEY(a,b))")
    edit(manager.source, "INSERT INTO src VALUES (1,2,'b'),(1,1,'a'),(2,1,'c')")
    edit(
        manager.target,
        "CREATE TABLE dst(id INTEGER PRIMARY KEY,a INTEGER,b INTEGER,name TEXT, UNIQUE(a,b))",
    )
    edit(manager.target, "INSERT INTO dst VALUES (99,1,1,'old')")
    task = Task.model_validate(
        {
            "id": "test",
            "source": {"table": "src", "primary_key": ["a", "b"]},
            "target": {
                "table": "dst",
                "primary_key": ["id"],
                "write_mode": "upsert",
                "id_strategy": {"type": "database"},
                "conflict_keys": ["a", "b"],
            },
            "fields": [{"source": k, "target": k} for k in ("a", "b", "name")],
            "options": {"batch_size": 1},
        }
    )
    manager.plan.tasks[task.id] = task
    manager.execute([task])
    assert scalar(manager.target, "SELECT name FROM dst WHERE id=99") == "a"
    assert scalar(manager.target, "SELECT count(*) FROM dst") == 3
    assert verify_task(manager, manager.validate([task])[0])["ok"]


def test_read_only_source(manager):
    src = engine(manager.source.url, True)
    try:
        with pytest.raises(sa.exc.OperationalError):
            edit(src, "DELETE FROM old_user")
    finally:
        src.dispose()

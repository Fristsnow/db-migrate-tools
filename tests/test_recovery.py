import pytest
import sqlalchemy as sa

from db_migrator.core.rollback import rollback_run
from db_migrator.mappers.field import RecordError
from db_migrator.reporting import verify_task


def test_rollback_preview_and_drift(manager):
    role = manager.plan.tasks["role"]
    role.options.enable_rollback = True
    run = manager.execute([role])
    assert rollback_run(manager, run["run_id"]) == {"applied": False, "rows": {"role": 2}}
    with manager.target.begin() as conn:
        conn.exec_driver_sql("UPDATE sys_role SET name='changed' WHERE name='成员'")
    with pytest.raises(ValueError, match="已更改"):
        rollback_run(manager, run["run_id"], True)
    with manager.target.begin() as conn:
        assert conn.scalar(sa.text("SELECT count(*) FROM sys_role")) == 2
        conn.exec_driver_sql("UPDATE sys_role SET name='成员' WHERE name='changed'")
    rollback_run(manager, run["run_id"], True)
    with manager.target.connect() as conn:
        for table in ("sys_role", "_migration_id_mapping", "_migration_checkpoint"):
            assert conn.scalar(sa.text(f"SELECT count(*) FROM {table}")) == 0
    with pytest.raises(ValueError):
        rollback_run(manager, run["run_id"], True)


def test_rollback_disabled(manager):
    run = manager.execute(manager.plan.select())
    with pytest.raises(ValueError, match="撤销保护"):
        rollback_run(manager, run["run_id"], True)


def test_pending_relations_survive_failure(manager):
    tasks = manager.plan.select("department")
    with manager.source.begin() as conn:
        conn.exec_driver_sql("UPDATE old_dept SET parent_id=3 WHERE dept_id=1")
    with pytest.raises(RecordError, match="RELATION_NOT_FOUND"):
        manager.execute(tasks)
    with manager.target.connect() as conn:
        report = manager.repo.report(conn)
        assert report["pending_relations"] == 1
        assert report["tasks"][0]["status"] == "failed"
    with manager.source.begin() as conn:
        conn.exec_driver_sql("INSERT INTO old_dept VALUES (3,'parent',2)")
    result = manager.execute(tasks, "resume")
    assert result["tasks"]["department"]["read_count"] == 1
    assert verify_task(manager, manager.validate(tasks)[0])["ok"]


def test_bulk_failure_retry(manager):
    with manager.source.begin() as conn:
        conn.exec_driver_sql("UPDATE old_user SET user_name='test1' WHERE user_id=2")
    with pytest.raises(RecordError, match="DATABASE_CONSTRAINT"):
        manager.execute(manager.plan.select("user", True))
    with manager.target.connect() as conn:
        assert len(manager.repo.pending_errors(conn, "user")) == 2
        assert conn.scalar(sa.text("SELECT count(*) FROM sys_user")) == 0
    with manager.source.begin() as conn:
        conn.exec_driver_sql("UPDATE old_user SET user_name='test2' WHERE user_id=2")
    manager.execute(manager.plan.select("user"), "retry")
    assert verify_task(manager, manager.validate(manager.plan.select("user"))[0])["ok"]

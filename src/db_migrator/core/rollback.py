"""Opt-in compensation for a recent, insert-only migration."""

import json

import sqlalchemy as sa

from db_migrator.database.keys import fetch_rows, fingerprint, match, typed


def snapshot(conn, repo, binding, run_id, items):
    names = binding.task.target.primary_key
    keys = {tuple(item.key[name] for name in names): item.digest for item in items}
    rows = []
    for row in fetch_rows(conn, binding.target, names, keys):
        digest = keys[tuple(row[k] for k in names)]
        rows.append(
            {
                **repo.scope(binding.task.id),
                "run_id": run_id,
                "source_hash": digest,
                "row_hash": fingerprint(dict(row)),
            }
        )
    if len(rows) != len(items):
        raise ValueError("无法生成完整的撤销校验记录")
    conn.execute(repo.undo.insert(), rows)


def rollback_run(manager, run_id, apply=False):
    repo = manager.repo
    result = {}
    with manager.target.begin() as conn:
        latest = repo.report(conn)
        if latest["run_id"] != run_id or latest["status"] != "completed" or latest["mode"] != "run":
            raise ValueError("只允许撤销最近一次完整 run")
        if (
            latest["config_hash"] != manager.plan.digest
            or latest["open_errors"]
            or latest["pending_relations"]
        ):
            raise ValueError("配置已变更或有未解决的错误和关联")
        stats = {row["task_id"]: row for row in latest["tasks"]}
        tasks = [t for t in reversed(manager.plan.select()) if t.id in stats]
        if not tasks or any(not t.options.enable_rollback for t in tasks):
            raise ValueError("本次运行未对全部任务开启撤销保护")
        inspector = sa.inspect(conn)
        affected = {task.target.table for task in tasks}
        for table in inspector.get_table_names():
            for fk in inspector.get_foreign_keys(table):
                action = fk.get("options", {}).get("ondelete", "NO ACTION")
                if fk["referred_table"] in affected and action.upper() not in (
                    "NO ACTION",
                    "RESTRICT",
                ):
                    raise ValueError(f"{table} 存在级联操作，拒绝自动撤销")
        for task in tasks:
            table = sa.Table(task.target.table, sa.MetaData(), autoload_with=conn)
            m, u = repo.mapping, repo.undo
            keys = ["namespace", "task_id", "source_hash", "run_id"]
            join = m.join(u, sa.and_(*(m.c[k] == u.c[k] for k in keys)))
            where = sa.and_(repo.where(m, task.id), m.c.run_id == run_id)
            query = sa.select(m.c.target_key, u.c.row_hash).select_from(join).where(where)
            n = 0
            for target_key, expected in conn.execute(query):
                mapped = json.loads(target_key)
                key = {
                    name: typed(table.c[name], mapped.get(name)) for name in task.target.primary_key
                }
                if (
                    not key
                    or set(key) != set(table.primary_key.columns.keys())
                    or None in key.values()
                ):
                    raise ValueError("主键与当前表结构不一致，拒绝撤销")
                condition = match(table, key)
                row = (
                    conn.execute(table.select().where(condition).with_for_update())
                    .mappings()
                    .one_or_none()
                )
                if row is None or fingerprint(dict(row)) != expected:
                    raise ValueError(f"{task.id} 目标记录已更改或丢失，拒绝撤销")
                if apply and conn.execute(table.delete().where(condition)).rowcount != 1:
                    raise ValueError("目标删除数量不符")
                n += 1
            if n != stats[task.id]["success_count"]:
                raise ValueError("撤销记录数量不符")
            result[task.id] = n
            if apply:
                conn.execute(m.delete().where(where))
                cp = repo.checkpoint
                conn.execute(cp.delete().where(repo.where(cp, task.id), cp.c.run_id == run_id))
        if apply:
            for t in (repo.task, repo.run):
                conn.execute(t.update().where(t.c.run_id == run_id).values(status="rolled_back"))
    return {"applied": apply, "rows": result}

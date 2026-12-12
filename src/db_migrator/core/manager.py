from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from functools import partial
from graphlib import TopologicalSorter
from uuid import uuid4

import sqlalchemy as sa
from loguru import logger

from db_migrator.relations import Resolver
from db_migrator.repositories import Repository
from db_migrator.validators import bind

from .executor import Executor, retry_operation


def schedule(bindings, workers, action):
    if workers == 1:
        return dict(map(action, bindings))
    selected = {b.task.id: b for b in bindings}
    graph = TopologicalSorter(
        {name: set(b.task.depends_on) & selected.keys() for name, b in selected.items()}
    )
    graph.prepare()
    results = {}
    with ThreadPoolExecutor(max_workers=workers) as pool:
        while graph.is_active():
            ready = graph.get_ready()
            group = [selected[name] for name in ready]
            # Handlers can touch arbitrary tables. Never parallelize them or shared targets.
            if any(b.task.handler for b in group) or len({b.target.name for b in group}) != len(
                group
            ):
                results.update(map(action, group))
            else:
                results.update(pool.map(action, group))
            graph.done(*ready)
    return results


class MigrationManager:
    def __init__(self, source, target, plan):
        self.source = source
        self.target = target
        self.plan = plan
        self.repo = Repository(plan.config)

    def init(self):
        self.repo.metadata.create_all(self.target)

    def validate(self, tasks):
        with self.source.connect() as src, self.target.connect() as dst:
            return [bind(src, dst, self.plan, task) for task in tasks]

    def execute(self, tasks, mode="run", progress=lambda *_: None):
        bindings = self.validate(tasks)
        run_id = uuid4().hex
        simulate = mode == "dry-run"
        repo = self.repo
        resolver = Resolver(
            self.plan,
            repo,
            simulate,
            sa.inspect(self.target).has_table(repo.mapping.name) if simulate else True,
        )
        if not simulate:
            self.init()
            with self.target.begin() as conn:
                if mode == "resume":
                    for task in tasks:
                        checkpoint = repo.get_checkpoint(conn, task.id)
                        if checkpoint and checkpoint["config_hash"] != self.plan.digest:
                            raise ValueError(f"{task.id} 配置已改变，不能从原断点恢复")
                conn.execute(
                    repo.run.insert().values(
                        run_id=run_id,
                        namespace=repo.namespace,
                        status="running",
                        mode=mode,
                        config_hash=self.plan.digest,
                    )
                )
        logger.info("{} {} 开始", run_id, mode)
        status = "failed"

        def process(binding):
            executor = Executor(self.target, binding, resolver, run_id, mode, progress)
            with self.source.connect() as conn:
                stats = executor.execute(conn)
            task = binding.task
            result = asdict(stats)
            if executor.sample:
                result["sample_types"] = executor.sample
            if not simulate:
                with self.target.begin() as conn:
                    repo.update_task(
                        conn,
                        task,
                        run_id,
                        "pending"
                        if task.deferred
                        else ("partial" if stats.failed_count else "completed"),
                        asdict(stats),
                    )
            logger.info("{} {} {}", run_id, task.id, stats)
            return task.id, result

        try:
            workers = self.plan.config.defaults.max_workers
            if simulate or self.target.dialect.name == "sqlite":
                workers = 1
            results = schedule(bindings, workers, process)
            for binding in bindings:
                task = binding.task
                if task.deferred:
                    try:
                        retry_operation(
                            task.options.retry, partial(resolver.backfill, self.target, binding)
                        )
                    except Exception:
                        if not simulate:
                            with self.target.begin() as conn:
                                repo.update_task(conn, task, run_id, "failed", results[task.id])
                        raise
                    if not simulate:
                        with self.target.begin() as conn:
                            counts = results[task.id]
                            repo.update_task(
                                conn,
                                task,
                                run_id,
                                "partial" if counts["failed_count"] else "completed",
                                counts,
                            )
            status = "partial" if any(r["failed_count"] for r in results.values()) else "completed"
            return {"run_id": run_id, "mode": mode, "status": status, "tasks": results}
        finally:
            logger.info("{} {} {}", run_id, mode, status)
            if not simulate:
                with self.target.begin() as conn:
                    conn.execute(
                        repo.run.update().where(repo.run.c.run_id == run_id).values(status=status)
                    )

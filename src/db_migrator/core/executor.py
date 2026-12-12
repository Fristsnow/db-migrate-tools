import json
from dataclasses import asdict, dataclass
from functools import partial
from time import sleep

import sqlalchemy as sa
from loguru import logger

from db_migrator.database.keys import fingerprint, pick
from db_migrator.extractors import read_page
from db_migrator.loaders import upsert_keys, write
from db_migrator.mappers.field import RecordError, SkipRecord

from .pipeline import Pipeline
from .rollback import snapshot


@dataclass
class Counts:
    read_count: int = 0
    success_count: int = 0
    skipped_count: int = 0
    failed_count: int = 0

    def plus(self, other):
        return Counts(**{k: v + getattr(other, k) for k, v in asdict(self).items()})


def transient(exc):
    original = exc.orig
    return (
        getattr(original, "sqlstate", None) in {"40P01", "40001", "55P03"}
        or (original.args and original.args[0] in (1205, 1213))
        or getattr(original, "sqlite_errorcode", None) in (5, 6)
    )


def retry_operation(retry, action):
    for attempt in range(retry.times + 1):
        try:
            return action()
        except sa.exc.OperationalError as exc:
            if attempt == retry.times or not transient(exc):
                raise
            logger.warning("数据库事务重试 {}", attempt + 1)
            sleep(retry.interval_seconds)


class Executor:
    def __init__(self, engine, binding, resolver, run_id, mode, progress):
        self.engine = engine
        self.binding = binding
        self.task = binding.task
        self.resolver = resolver
        self.repo = resolver.repo
        self.pipeline = Pipeline(binding, resolver)
        self.run_id = run_id
        self.mode = mode
        self.counts = Counts()
        self.progress = progress
        self.sample = None
        self.failures = []
        self.previous = Counts()

    def execute(self, source):
        task = self.task
        opts = task.options
        cursor = None
        retry_keys = None
        if not self.resolver.simulate:
            with self.engine.begin() as conn:
                if self.mode == "retry":
                    retry_keys = self.repo.pending_errors(conn, task.id)
                elif self.mode == "resume" and opts.enable_checkpoint:
                    if saved := self.repo.get_checkpoint(conn, task.id):
                        cursor = json.loads(saved["last_cursor"])
                        self.previous = Counts(**{k: saved[k] for k in asdict(self.counts)})
                else:
                    t = self.repo.checkpoint
                    conn.execute(t.delete().where(self.repo.where(t, task.id)))
                conn.execute(
                    self.repo.task.insert().values(
                        **self.repo.scope(task.id),
                        run_id=self.run_id,
                        status="running",
                        **asdict(self.counts),
                    )
                )
        try:
            while retry_keys is None or retry_keys:
                rows = read_page(source, self.binding.query, task, cursor)
                if not rows:
                    break
                cursor = pick(rows[-1], task.source.cursor)
                if retry_keys is not None:
                    rows = [
                        r
                        for r in rows
                        if fingerprint(pick(r, task.source.primary_key)) in retry_keys
                    ]
                    if not rows:
                        continue
                    retry_keys.difference_update(
                        fingerprint(pick(r, task.source.primary_key)) for r in rows
                    )
                self.counts = retry_operation(
                    opts.retry,
                    partial(self.batch, rows, None if retry_keys is not None else cursor),
                )
                self.progress(task.id, self.counts, self.sample)
                if self.counts.failed_count >= opts.max_errors:
                    raise ValueError(f"{task.id} 达到 max_errors")
            if retry_keys:
                raise ValueError(f"{task.id} 有 {len(retry_keys)} 条失败源记录已不存在或被过滤")
        except Exception:
            if not self.resolver.simulate:
                with self.engine.begin() as conn:
                    self.counts.failed_count += len(self.failures)
                    self.repo.update_task(conn, task, self.run_id, "failed", asdict(self.counts))
                    for failure in self.failures:
                        self.repo.record_error(conn, task, self.run_id, *failure)
            raise
        return self.counts

    def batch(self, rows, cursor):
        task = self.task
        opts = task.options
        delta = Counts(read_count=len(rows))
        errors = []

        def skip():
            delta.skipped_count += 1

        def fail(source_hash, exc):
            if isinstance(exc, SkipRecord):
                skip()
            elif opts.error_strategy == "stop":
                self.failures.append((source_hash, exc))
                raise exc
            else:
                delta.failed_count += 1
            errors.append((source_hash, exc))

        simulate = self.resolver.simulate
        with self.engine.connect() if simulate else self.engine.begin() as conn:
            items = self.pipeline.prepare(conn, rows, fail, skip)
            if simulate:
                if self.binding.generated and task.target.write_mode == "upsert":
                    upsert_keys(conn, self.binding, items)
                self.resolver.remember(task, items)
                if self.sample is None and items:
                    self.sample = {
                        k: type(v).__name__ if v is not None else None
                        for k, v in items[0].data.items()
                    }
            elif opts.error_strategy == "stop":
                try:
                    write(conn, self.binding, items)
                    self.repo.save(conn, task, self.run_id, items)
                except (sa.exc.IntegrityError, sa.exc.DataError, RecordError) as exc:
                    # A failed executemany does not reliably identify the violating row.
                    # Record every affected source key so a retry can reconstruct the batch.
                    error = (
                        exc
                        if isinstance(exc, RecordError)
                        else RecordError("DATABASE_CONSTRAINT", stage="write")
                    )
                    self.failures.extend((key, error) for key in {i.source_hash for i in items})
                    raise error from None
            else:
                successful = []
                for item in items:
                    try:
                        with conn.begin_nested():
                            write(conn, self.binding, [item])
                            self.repo.save(conn, task, self.run_id, [item])
                        successful.append(item)
                    except (sa.exc.IntegrityError, sa.exc.DataError, RecordError) as exc:
                        fail(
                            item.source_hash,
                            exc
                            if isinstance(exc, RecordError)
                            else RecordError("DATABASE_CONSTRAINT", stage="write"),
                        )
                items = successful
            delta.success_count = len(items)
            counts = self.counts.plus(delta)
            if not simulate:
                if opts.enable_rollback and items:
                    snapshot(conn, self.repo, self.binding, self.run_id, items)
                t = self.repo.error
                hashes = [fingerprint(pick(r, task.source.primary_key)) for r in rows]
                for i in range(0, len(hashes), 500):
                    conn.execute(
                        t.update()
                        .where(
                            self.repo.where(t, task.id),
                            ~t.c.resolved,
                            t.c.source_hash.in_(hashes[i : i + 500]),
                        )
                        .values(resolved=True)
                    )
                for source_hash, error in errors:
                    self.repo.record_error(conn, task, self.run_id, source_hash, error)
                self.repo.commit_page(
                    conn,
                    task,
                    self.run_id,
                    self.resolver.plan.digest,
                    cursor,
                    asdict(counts),
                    asdict(delta),
                    asdict(self.previous.plus(counts)),
                )
            return counts

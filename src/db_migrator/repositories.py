"""Target-side migration state. All mutations accept the caller's transaction."""

import json
from datetime import UTC, datetime
from itertools import batched

import sqlalchemy as sa
from sqlalchemy.dialects.mysql import DATETIME

from .database.keys import match, serialize_key

TIMESTAMP = sa.DateTime(timezone=True).with_variant(DATETIME(fsp=6), "mysql")


def now():
    return datetime.now(UTC)


def string(name, length=128, pk=False):
    return sa.Column(name, sa.String(length), primary_key=pk, nullable=False)


def scope():
    return [string("namespace", pk=True), string("task_id", pk=True)]


def counters():
    return [
        sa.Column(k, sa.BigInteger, nullable=False)
        for k in ("read_count", "success_count", "skipped_count", "failed_count")
    ]


def stamp(name="updated_at"):
    return sa.Column(name, TIMESTAMP, default=now, onupdate=now)


class Repository:
    def __init__(self, config):
        self.namespace = config.namespace
        self.metadata = sa.MetaData()

        def table(name, *columns):
            return sa.Table(
                config.metadata.table_prefix + name, self.metadata, *columns, mysql_engine="InnoDB"
            )

        self.run = table(
            "run",
            string("run_id", pk=True),
            string("namespace"),
            string("status"),
            string("mode"),
            string("config_hash"),
            sa.Column("started_at", TIMESTAMP, default=now),
            stamp(),
        )
        self.task = table(
            "task", *scope(), string("run_id", pk=True), string("status"), *counters(), stamp()
        )
        self.mapping = table(
            "id_mapping",
            *scope(),
            string("source_hash", 64, True),
            sa.Column("source_key", sa.Text, nullable=False),
            sa.Column("target_key", sa.Text, nullable=False),
            string("run_id"),
            stamp(),
        )
        self.checkpoint = table(
            "checkpoint",
            *scope(),
            string("run_id"),
            string("config_hash"),
            sa.Column("last_cursor", sa.Text),
            *counters(),
            stamp(),
        )
        self.error = table(
            "error",
            sa.Column("id", sa.Integer, primary_key=True),
            string("namespace"),
            string("task_id"),
            string("run_id"),
            string("source_hash", 64),
            string("stage"),
            string("error_code"),
            sa.Column("field", sa.String(255)),
            string("strategy"),
            sa.Column("resolved", sa.Boolean, default=False),
            stamp(),
        )
        self.deferred = table(
            "deferred_relation",
            *scope(),
            string("source_hash", 64, True),
            string("field", 128, True),
            sa.Column("target_key", sa.Text, nullable=False),
            string("reference_hash", 64),
            string("run_id"),
        )
        self.batch = table(
            "batch",
            sa.Column("id", sa.Integer, primary_key=True),
            string("namespace"),
            string("task_id"),
            string("run_id"),
            *counters(),
            stamp(),
        )
        self.undo = table(
            "undo",
            *scope(),
            string("run_id", pk=True),
            string("source_hash", 64, True),
            string("row_hash", 64),
        )

    def where(self, table, task_id):
        return match(table, self.scope(task_id))

    def scope(self, task_id):
        return {"namespace": self.namespace, "task_id": task_id}

    def get_checkpoint(self, conn, task_id):
        t = self.checkpoint
        return conn.execute(t.select().where(self.where(t, task_id))).mappings().first()

    def mappings(self, conn, task_id, hashes, size=500):
        t = self.mapping
        found = {}
        for group in batched(set(hashes), min(size, 900)):
            stmt = sa.select(t.c.source_hash, t.c.target_key).where(
                self.where(t, task_id), t.c.source_hash.in_(group)
            )
            found.update((k, json.loads(v)) for k, v in conn.execute(stmt))
        return found

    def pending_errors(self, conn, task_id):
        t = self.error
        return set(
            conn.scalars(sa.select(t.c.source_hash).where(self.where(t, task_id), ~t.c.resolved))
        )

    def record_error(self, conn, task, run_id, source_hash, error):
        conn.execute(
            self.error.insert().values(
                **self.scope(task.id),
                run_id=run_id,
                source_hash=source_hash,
                stage=error.stage,
                error_code=error.code,
                field=error.field,
                strategy=task.options.error_strategy,
            )
        )

    def save(self, conn, task, run_id, items):
        if not items:
            return
        rows = []
        pending = []
        t = self.deferred
        for item in items:
            base = dict(**self.scope(task.id), source_hash=item.digest, run_id=run_id)
            if not item.existing:
                rows.append(
                    dict(
                        **base,
                        source_key=serialize_key(item.source_key),
                        target_key=serialize_key(item.mapped_values),
                    )
                )
            elif task.deferred:
                conn.execute(
                    t.delete().where(self.where(t, task.id), t.c.source_hash == item.digest)
                )
            for field, reference in item.pending.items():
                pending.append(
                    dict(
                        **base,
                        field=field,
                        reference_hash=reference,
                        target_key=serialize_key(item.key),
                    )
                )
        if rows:
            conn.execute(self.mapping.insert(), rows)
        if pending:
            conn.execute(t.insert(), pending)

    def commit_page(self, conn, task, run_id, digest, cursor, counts, delta, cumulative):
        scope = self.scope(task.id)
        conn.execute(self.batch.insert().values(**scope, run_id=run_id, **delta))
        self.update_task(conn, task, run_id, "running", counts)
        if task.options.enable_checkpoint and cursor is not None:
            t = self.checkpoint
            conn.execute(t.delete().where(self.where(t, task.id)))
            conn.execute(
                t.insert().values(
                    **scope,
                    run_id=run_id,
                    config_hash=digest,
                    last_cursor=serialize_key(cursor),
                    **cumulative,
                )
            )

    def update_task(self, conn, task, run_id, status, counts):
        t = self.task
        conn.execute(
            t.update()
            .where(self.where(t, task.id), t.c.run_id == run_id)
            .values(status=status, **counts)
        )

    def report(self, conn, run_id=None):
        t = self.run
        query = t.select().where(t.c.namespace == self.namespace)
        if run_id:
            query = query.where(t.c.run_id == run_id)
        run = (
            conn.execute(query.order_by(t.c.started_at.desc(), t.c.run_id.desc()).limit(1))
            .mappings()
            .first()
        )
        if not run:
            raise ValueError("没有运行记录")
        tasks = conn.execute(
            self.task.select().where(self.task.c.run_id == run["run_id"])
        ).mappings()
        result = dict(run)
        result["tasks"] = [dict(row) for row in tasks]
        result["open_errors"] = conn.scalar(
            sa.select(sa.func.count())
            .select_from(self.error)
            .where(self.error.c.namespace == self.namespace, ~self.error.c.resolved)
        )
        result["pending_relations"] = conn.scalar(
            sa.select(sa.func.count())
            .select_from(self.deferred)
            .where(self.deferred.c.namespace == self.namespace)
        )
        return result

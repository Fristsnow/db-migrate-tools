"""Exercise keyset reads, bulk writes, persisted mappings and full verification on SQLite."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

from sqlalchemy import URL, text

from db_migrator.config.loader import Plan
from db_migrator.core.manager import MigrationManager
from db_migrator.database.engine import engine
from db_migrator.reporting import verify_task
from db_migrator.schemas.mapping import Task
from db_migrator.schemas.migration import Migration


def benchmark(size: int):
    config = Migration.model_validate(
        {
            "name": "benchmark",
            "namespace": "benchmark",
            "tasks": [{"id": "item", "file": "benchmark"}],
        }
    )
    task = Task.model_validate(
        {
            "id": "item",
            "source": {"table": "legacy", "primary_key": ["id"]},
            "target": {
                "table": "items",
                "primary_key": ["id"],
                "id_strategy": {"type": "preserve"},
            },
            "fields": [{"source": "label", "target": "label", "transforms": [{"name": "trim"}]}],
        }
    )
    plan = Plan(config, {"item": task}, {}, "benchmark")
    with TemporaryDirectory() as directory:
        src, dst = (
            engine(URL.create("sqlite", database=str(Path(directory) / name)))
            for name in ("a", "b")
        )
        try:
            with src.begin() as conn:
                conn.exec_driver_sql("CREATE TABLE legacy (id INTEGER PRIMARY KEY, label TEXT)")
                conn.execute(
                    text(
                        "WITH RECURSIVE ids(x) AS (SELECT 1 UNION ALL SELECT x+1 FROM ids WHERE x<:n) INSERT INTO legacy SELECT x, ' Item ' || x || ' ' FROM ids"
                    ),
                    {"n": size},
                )
            with dst.begin() as conn:
                conn.exec_driver_sql(
                    "CREATE TABLE items (id INTEGER PRIMARY KEY, label TEXT NOT NULL)"
                )
            manager = MigrationManager(src, dst, plan)
            start = perf_counter()
            result = manager.execute([task])
            elapsed = perf_counter() - start
            print(f"{size:,} rows in {elapsed:.2f}s ({size / elapsed:,.0f} rows/s)", flush=True)
            assert result["tasks"]["item"]["success_count"] == size
            report = verify_task(manager, manager.validate([task])[0])
            print(report, flush=True)
            assert report["ok"] and report["checked"] == size
        finally:
            src.dispose()
            dst.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--rows", type=int, default=100000)
    args = parser.parse_args()
    if args.rows <= 0:
        parser.error("--rows must be positive")
    benchmark(args.rows)

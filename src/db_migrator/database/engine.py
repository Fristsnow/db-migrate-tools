from contextlib import contextmanager

import sqlalchemy as sa

from db_migrator.config.settings import (
    DEFAULT_DRIVERS,
    SourceDatabaseSettings,
    TargetDatabaseSettings,
)


def engine(url, source=False):
    try:
        db = sa.create_engine(url, pool_pre_ping=True, pool_recycle=1800, hide_parameters=True)
    except (ModuleNotFoundError, sa.exc.NoSuchModuleError) as exc:
        side = "源库" if source else "目标库"
        driver = sa.engine.make_url(url).drivername
        recommended = DEFAULT_DRIVERS.get(driver.split("+")[0])
        missing = exc.name if isinstance(exc, ModuleNotFoundError) else None
        reason = f"缺少模块 {missing}" if missing else "无法加载数据库驱动"
        fix = (
            f"请将连接驱动设为 {recommended}"
            if recommended and driver != recommended
            else "请运行 uv sync --locked 并检查驱动配置"
        )
        raise ValueError(f"{side} {driver} {reason}，{fix}") from None
    if db.dialect.name == "sqlite":

        @sa.event.listens_for(db, "connect")
        def configure(conn, record):
            conn.execute("PRAGMA foreign_keys=ON")
            if source:
                conn.execute("PRAGMA query_only=ON")
            # Explicit BEGIN keeps SAVEPOINT releases inside the outer transaction.
            conn.isolation_level = None

        @sa.event.listens_for(db, "begin")
        def begin(conn):
            conn.exec_driver_sql("BEGIN")
    elif source and db.dialect.name in ("mysql", "postgresql"):

        @sa.event.listens_for(db, "begin")
        def read_only(conn):
            conn.exec_driver_sql(
                "START TRANSACTION READ ONLY"
                if db.dialect.name == "mysql"
                else "SET TRANSACTION READ ONLY"
            )

    return db


@contextmanager
def databases(urls=None):
    source = engine(urls[0] if urls else SourceDatabaseSettings().build_url(), True)
    try:
        target = engine(urls[1] if urls else TargetDatabaseSettings().build_url())
        try:
            yield source, target
        finally:
            target.dispose()
    finally:
        source.dispose()

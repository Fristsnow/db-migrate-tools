from contextlib import contextmanager

import sqlalchemy as sa

from db_migrator.config.settings import SourceDatabaseSettings, TargetDatabaseSettings


def engine(url, source=False):
    db = sa.create_engine(url, pool_pre_ping=True, pool_recycle=1800, hide_parameters=True)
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

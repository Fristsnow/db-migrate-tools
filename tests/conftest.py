from pathlib import Path

import pytest
import sqlalchemy as sa

from db_migrator.config.loader import load_plan
from db_migrator.core.manager import MigrationManager
from db_migrator.database.engine import engine
from db_migrator.demo import populate

CONFIG = Path(__file__).resolve().parents[1] / "configs/migration.json"


@pytest.fixture
def plan():
    return load_plan(CONFIG)


@pytest.fixture
def manager(tmp_path, plan):
    dbs = [
        engine(sa.URL.create("sqlite", database=str(tmp_path / name)))
        for name in ("old.sqlite", "new.sqlite")
    ]
    try:
        populate(*dbs)
        yield MigrationManager(*dbs, plan)
    finally:
        for db in dbs:
            db.dispose()

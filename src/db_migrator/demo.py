"""Small isolated fixture with a child before its parent and a deleted user."""

from datetime import datetime
from pathlib import Path

import sqlalchemy as sa

from .database.engine import engine


def demo_urls(directory=Path("demo")):
    return [
        sa.URL.create("sqlite", database=str((directory / name).resolve()))
        for name in ("legacy.sqlite", "target.sqlite")
    ]


def create_demo(directory=Path("demo")):
    directory.mkdir(exist_ok=True, parents=True)
    urls = demo_urls(directory)
    if any(Path(url.database).exists() for url in urls):
        raise ValueError("示例库已存在，请直接使用 --demo 执行命令")
    src, dst = map(engine, urls)
    try:
        populate(src, dst)
    finally:
        src.dispose()
        dst.dispose()


def populate(source, target):
    old = sa.MetaData()
    new = sa.MetaData()
    col = sa.Column
    integer = sa.Integer
    string = sa.String(100)
    uid = sa.Uuid().with_variant(sa.String(36), "mysql", "sqlite")
    dept = sa.Table(
        "old_dept",
        old,
        col("dept_id", integer, primary_key=True),
        col("dept_name", string),
        col("parent_id", integer),
    )
    role = sa.Table(
        "old_role", old, col("role_id", integer, primary_key=True), col("role_name", string)
    )
    user = sa.Table(
        "old_user",
        old,
        col("user_id", integer, primary_key=True),
        col("user_name", string),
        col("real_name", string),
        col("dept_id", integer),
        col("sex", integer),
        col("state", integer),
        col("mobile", string),
        col("create_time", sa.DateTime),
        col("role_ids", string),
        col("is_del", integer),
        col("dept_name", string),
    )
    order = sa.Table(
        "old_order",
        old,
        col("order_id", integer, primary_key=True),
        col("user_id", integer),
        col("amount_cents", integer),
    )
    sa.Table(
        "sys_department",
        new,
        col("id", uid, primary_key=True),
        col("name", string, nullable=False),
        col("parent_id", uid, sa.ForeignKey("sys_department.id")),
    )
    sa.Table("sys_role", new, col("id", uid, primary_key=True), col("name", string, nullable=False))
    sa.Table(
        "sys_user",
        new,
        col("id", uid, primary_key=True),
        col("username", string, unique=True, nullable=False),
        col("display_name", string),
        col("department_id", uid, sa.ForeignKey("sys_department.id")),
        col("gender", string),
        col("enabled", sa.Boolean),
        col("phone", sa.String(30)),
        col("source_type", string),
        col("created_at", sa.DateTime),
    )
    sa.Table(
        "sys_user_role",
        new,
        col("user_id", uid, sa.ForeignKey("sys_user.id"), primary_key=True),
        col("role_id", uid, sa.ForeignKey("sys_role.id"), primary_key=True),
    )
    sa.Table(
        "sales_order",
        new,
        col("id", integer, primary_key=True),
        col("user_id", uid, sa.ForeignKey("sys_user.id"), nullable=False),
        col("amount", sa.Numeric(18, 2), nullable=False),
    )
    old.create_all(source)
    new.create_all(target)
    with source.begin() as conn:
        conn.execute(
            dept.insert(),
            [
                {"dept_id": 1, "dept_name": "开发组", "parent_id": 2},
                {"dept_id": 2, "dept_name": "总部", "parent_id": 0},
            ],
        )
        conn.execute(
            role.insert(),
            [{"role_id": 1, "role_name": "管理员"}, {"role_id": 2, "role_name": "成员"}],
        )
        conn.execute(
            user.insert(),
            [
                {
                    "user_id": i,
                    "user_name": f" test{i} ",
                    "real_name": None,
                    "dept_id": i,
                    "sex": i % 2,
                    "state": i % 2,
                    "mobile": " 000-000 ",
                    "create_time": datetime(2024, 1, i),
                    "role_ids": "1, 2,2," if i == 1 else "2",
                    "is_del": int(i == 3),
                    "dept_name": {1: "开发组", 2: "总部"}.get(i),
                }
                for i in (1, 2, 3)
            ],
        )
        conn.execute(
            order.insert(),
            [{"order_id": i, "user_id": i, "amount_cents": i * 123} for i in (1, 2, 3)],
        )

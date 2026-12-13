"""Bridge the editor, database introspection and the existing migration manager."""

import inspect
import json
import re
from copy import deepcopy
from dataclasses import asdict
from pathlib import Path
from threading import RLock, Thread
from uuid import uuid4

import sqlalchemy as sa
from pydantic import TypeAdapter, ValidationError

from db_migrator import analyzer
from db_migrator.config.loader import load_plan
from db_migrator.config.settings import SourceDatabaseSettings, TargetDatabaseSettings, driver_name
from db_migrator.core.manager import MigrationManager
from db_migrator.core.registry import transform_registry
from db_migrator.database.engine import databases
from db_migrator.demo import create_demo, demo_urls
from db_migrator.reporting import verify_task
from db_migrator.schemas.field import FieldMapping
from db_migrator.schemas.mapping import Task
from db_migrator.schemas.migration import Migration
from db_migrator.schemas.relation import RelationMapping

from .workspace import Workspace


def message(error):
    if isinstance(error, ValidationError):
        return " / ".join(
            ".".join(map(str, e["loc"])) + " " + e["msg"]
            for e in error.errors(include_input=False)[:5]
        )
    if isinstance(error, sa.exc.SQLAlchemyError):
        return f"数据库错误 {type(error).__name__}，请检查连接、表结构和约束"
    if isinstance(error, (ValueError, FileNotFoundError)):
        return str(error)
    return f"操作失败 {type(error).__name__}，请检查配置及文件权限"


def session_url(info):
    driver = driver_name(info["driver"])
    name = info["database"].strip()
    if not name:
        raise ValueError("请填写数据库名或路径")
    if driver == "sqlite":
        return sa.URL.create(driver, database=str(Path(name).resolve()))
    if driver not in ("mysql+pymysql", "postgresql+psycopg"):
        raise ValueError("请选择支持的数据库类型")
    return sa.URL.create(
        driver,
        info["username"],
        info.get("password") or None,
        info["host"],
        int(info["port"]),
        name,
    )


def describe(url):
    return {"driver": url.drivername, "host": url.host, "port": url.port, "database": url.database}


def columns(db, table):
    if not table:
        return []
    inspector = sa.inspect(db)
    keys = inspector.get_pk_constraint(table)["constrained_columns"]
    refs = {
        k: fk["referred_table"]
        for fk in inspector.get_foreign_keys(table)
        for k in fk["constrained_columns"]
    }
    return [
        {
            "name": c["name"],
            "type": str(c["type"]),
            "nullable": c["nullable"],
            "pk": c["name"] in keys,
            "parent": refs.get(c["name"]),
        }
        for c in inspector.get_columns(table)
    ]


def transforms():
    import plugins  # noqa: F401 - load the same explicitly registered plugins as the CLI

    return {
        name: {
            "once": name in transform_registry.generate_once,
            "params": {
                p.name: p.default if p.default is not inspect.Parameter.empty else None
                for p in list(inspect.signature(fn).parameters.values())[1:]
            },
        }
        for name, fn in transform_registry.functions.items()
    }


class Studio:
    def __init__(self, path, demo):
        self.workspace = Workspace(path)
        self.initial = self.workspace
        self.projects = self.initial.root / "projects"
        self.demo = demo
        self.lock = RLock()
        self.job_lock = RLock()
        self.job: dict = {}
        self.urls = None
        self.connection = None
        self.preview = None
        self.mode = "demo" if demo else "env"

    def project(self, name):
        if not name:
            return self.initial
        if not re.fullmatch(r"[a-zA-Z0-9_-]{1,60}", name):
            raise ValueError("方案目录名请使用 1 至 60 个英文字母、数字、短横线或下划线")
        folder = self.projects / name
        if folder.resolve() != folder:
            raise ValueError("方案目录不能包含符号链接")
        return Workspace(folder / "migration.json")

    def settings(self):
        if self.demo:
            return demo_urls()
        try:
            return [SourceDatabaseSettings().build_url(), TargetDatabaseSettings().build_url()]
        except (ValueError, sa.exc.ArgumentError):
            raise ValueError("请在 .env 中配置两个数据库，或在连接页填写本次连接") from None

    def connect(self, body):
        # A failed switch must never leave an earlier destination ready for writes.
        self.urls = None
        self.connection = None
        self.preview = None
        if self.demo:
            if body.get("create"):
                create_demo()
            urls = self.settings()
        elif body.get("session"):
            urls = [session_url(body["session"][k]) for k in ("source", "target")]
        else:
            urls = self.settings()
        for url in urls:
            if url.get_backend_name() == "sqlite" and not Path(url.database or "").is_file():
                raise ValueError("找不到 SQLite 数据库文件，请检查路径或先创建演示库")
        with databases(urls) as engines:
            catalog = []
            for side, db in zip(("源库", "目标库"), engines, strict=True):
                try:
                    tables = sa.inspect(db).get_table_names()
                except sa.exc.OperationalError as error:
                    code = error.orig.args[0] if getattr(error.orig, "args", ()) else None
                    hint = "请检查服务、端口、数据库名称和账号权限"
                    if db.dialect.name == "mysql":
                        hint = {
                            1044: "当前账号无权访问该数据库",
                            1045: "请检查用户名、密码和登录权限",
                            1049: "请检查数据库名称是否存在",
                            2003: "请检查 MySQL 服务、主机地址和端口",
                        }.get(code, hint)
                    raise ValueError(f"{side}连接失败，{hint}") from None
                catalog.append(dict(**describe(db.url), tables=tables))
        self.urls = urls
        self.connection = uuid4().hex
        self.mode = "demo" if self.demo else ("session" if body.get("session") else "env")
        return {"catalog": catalog, "connection": self.connection, "mode": self.mode}

    def dispatch(self, action, body):
        if action == "progress":
            with self.job_lock:
                if self.job and self.job["id"] != body.get("id"):
                    raise ValueError("运行记录已更新，请查看最近报告")
                return deepcopy(self.job)
        with self.lock:
            if action == "open":
                try:
                    endpoints = [describe(url) for url in self.settings()]
                except ValueError:
                    endpoints = []
                return {
                    "doc": self.workspace.read(),
                    "demo": self.demo,
                    "create": self.demo and not any(Path(u.database).exists() for u in demo_urls()),
                    "endpoints": endpoints,
                    "transforms": transforms(),
                }
            if self.job.get("running"):
                raise ValueError("任务执行中，请等待本次操作完成")
            if action == "projects":
                names = []
                if self.projects.is_dir() and self.projects.resolve() == self.projects:
                    names = sorted(
                        p.name
                        for p in self.projects.iterdir()
                        if p.resolve() == p and (p / "migration.json").is_file()
                    )
                return {"initial": str(self.initial.path), "names": names}
            if action == "switch":
                project = self.project(body["name"])
                if body.get("create") and project.path.exists():
                    raise ValueError("方案目录已存在，请换一个名称")
                data = project.read()
                if body["name"] and not project.path.exists():
                    data["config"].update(name=body["name"], namespace=body["name"])
                self.workspace = project
                self.preview = None
                return data
            if action == "check-json":
                Migration.model_validate(body["config"])
                for task in body["tasks"]:
                    if task is not None:
                        Task.model_validate(task)
                return {}
            if action == "check-field":
                transform_registry.validate_field(FieldMapping.model_validate(body))
                return {}
            if action == "check-relation":
                TypeAdapter(RelationMapping).validate_python(body)
                return {}
            if action == "save":
                data = self.workspace.save(body)
                self.preview = None
                return data
            if action == "connect":
                return self.connect(body)
            if not self.urls or body.get("connection") != self.connection:
                raise ValueError("连接已变化，请回到第一步重新连接数据库")
            if action in ("columns", "compare"):
                with databases(self.urls) as (src, dst):
                    if action == "columns":
                        return {
                            "source": columns(src, body.get("source")),
                            "target": columns(dst, body.get("target")),
                        }
                    return analyzer.compare(src, dst, body["source"], body["target"])[0]
            if action == "start":
                return self.start(body)
            raise ValueError("未知操作")

    def start(self, body):
        mode = body["mode"]
        if mode not in ("validate", "dry-run", "run", "resume", "retry", "verify", "status"):
            raise ValueError("未知执行方式")
        self.workspace.current(body["version"])
        plan = load_plan(self.workspace.path)
        task = body.get("task")
        deps = bool(body.get("dependencies") and task and mode != "retry")
        if mode == "retry" and not task:
            raise ValueError("重试时请选择单个任务")
        tasks = plan.select(task, deps)
        scope = (self.connection, plan.digest, tuple(t.id for t in tasks))
        if mode in ("run", "resume", "retry"):
            if not self.preview or self.preview != (scope, body.get("confirmation")):
                raise ValueError("请对相同连接、配置和任务范围先进行试运行，再确认写入")
            self.preview = None
        if mode in ("dry-run", "validate"):
            self.preview = None
        with self.job_lock:
            self.job = {
                "id": uuid4().hex,
                "running": True,
                "mode": mode,
                "counts": {},
                "plan": [
                    {
                        "id": t.id,
                        "table": t.target.table,
                        "deferred": [r.target for r in t.deferred],
                    }
                    for t in tasks
                ],
            }
            initial = deepcopy(self.job)
        Thread(target=self.work, args=(plan, tasks, mode, scope), daemon=False).start()
        return initial

    def work(self, plan, tasks, mode, scope):
        def progress(name, counts, sample):
            with self.job_lock:
                self.job["counts"][name] = asdict(counts)

        update = {}
        try:
            with databases(self.urls) as (src, dst):
                manager = MigrationManager(src, dst, plan)
                result: dict
                if mode == "validate":
                    manager.validate(tasks)
                    result = {"status": "completed"}
                elif mode == "status":
                    with dst.connect() as conn:
                        if not sa.inspect(conn).has_table(manager.repo.run.name):
                            raise ValueError("尚无正式迁移记录")
                        result = manager.repo.report(conn)
                elif mode == "verify":
                    checks = {b.task.id: verify_task(manager, b) for b in manager.validate(tasks)}
                    result = {
                        "checks": checks,
                        "status": "completed"
                        if all(c["ok"] for c in checks.values())
                        else "partial",
                    }
                else:
                    result = manager.execute(tasks, mode, progress)
                    if mode == "dry-run" and result["status"] == "completed":
                        update["confirmation"] = uuid4().hex
                update["result"] = json.loads(json.dumps(result, default=str))
        except Exception as exc:  # noqa: BLE001 - report a terminal state even for plugin errors
            update = {"error": message(exc)}
        with self.lock, self.job_lock:
            if "confirmation" in update:
                self.preview = (scope, update["confirmation"])
            self.job.update(update, running=False)

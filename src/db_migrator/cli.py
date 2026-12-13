import json
import sys
from contextlib import contextmanager
from functools import wraps
from pathlib import Path
from typing import Annotated, Literal

import sqlalchemy as sa
import typer
from loguru import logger
from pydantic import ValidationError
from rich.console import Console
from rich.progress import Progress, SpinnerColumn, TextColumn

from . import analyzer
from .config.loader import load_plan
from .config.settings import Settings
from .core.manager import MigrationManager
from .core.rollback import rollback_run
from .database.engine import databases, engine
from .demo import create_demo, demo_urls
from .reporting import verify_task
from .schemas.mapping import Task
from .schemas.migration import Migration

app = typer.Typer(
    no_args_is_help=True, pretty_exceptions_enable=False, help="配置驱动的数据库迁移工具"
)
schema = typer.Typer(no_args_is_help=True)
mapping = typer.Typer(no_args_is_help=True)
app.add_typer(schema, name="schema", help="检查数据库结构与字段差异")
app.add_typer(mapping, name="mapping", help="生成待审核映射")
console = Console(stderr=True, markup=False)


def dump(value):
    return json.dumps(value, ensure_ascii=False, indent=2, default=str)


def guarded(func):
    @wraps(func)
    def wrapped(*args, **kwargs):
        try:
            return func(*args, **kwargs)
        except typer.Exit:
            raise
        except Exception as exc:  # noqa: BLE001 - never print unsanitized DB/plugin tracebacks
            if isinstance(exc, ValidationError):
                message = " / ".join(
                    ".".join(map(str, detail["loc"])) + " " + detail["msg"]
                    for detail in exc.errors()
                )
            elif isinstance(exc, sa.exc.NoSuchTableError):
                message = f"表不存在 {exc}"
            elif isinstance(exc, sa.exc.SQLAlchemyError):
                message = (
                    f"数据库错误 {type(exc).__name__}，请检查连接、表结构、约束和元数据初始化状态"
                )
            elif isinstance(exc, (ValueError, OSError)):
                message = str(exc)
            else:
                message = f"运行失败 {type(exc).__name__}"
            console.print(f"错误  {message}", style="red")
            raise typer.Exit(1) from None

    return wrapped


@app.callback()
@guarded
def main(
    ctx: typer.Context,
    config: Annotated[
        Path | None, typer.Option("--config", "-c", help="全局 JSON 配置路径")
    ] = None,
    demo: Annotated[bool, typer.Option("--demo", help="仅使用 demo 目录的示例 SQLite 库")] = False,
):
    settings = Settings()
    if config:
        settings.migration_config = config
    elif demo:
        settings.migration_config = Path("configs/migration.json")
    ctx.obj = (settings, demo)


@contextmanager
def connections(ctx):
    _, demo = ctx.obj
    if not demo:
        with databases() as pair:
            yield pair
    else:
        a, b = demo_urls()
        if not all(Path(url.database).is_file() for url in (a, b)):
            raise ValueError("请先执行 migrate demo")
        source = engine(a, True)
        target = engine(b)
        try:
            yield source, target
        finally:
            source.dispose()
            target.dispose()


@contextmanager
def manager(ctx):
    plan = load_plan(ctx.obj[0].migration_config)
    with connections(ctx) as (source, target):
        yield MigrationManager(source, target, plan)


@app.command()
@guarded
def ui(
    ctx: typer.Context,
    port: Annotated[int, typer.Option(min=0, max=65535, help="本地端口，0 自动分配")] = 8765,
    no_open: Annotated[bool, typer.Option("--no-open", help="不自动启动浏览器")] = False,
):
    """在本机打开可视化迁移工作台，使用与终端相同的配置和迁移引擎。"""
    from .ui.server import serve

    settings, demo_mode = ctx.obj
    serve(settings.migration_config, demo_mode, port, not no_open)


@app.command()
@guarded
def demo():
    """在 demo 目录创建两个独立的示例数据库。"""
    create_demo()
    typer.echo("示例已创建，执行 uv run migrate --demo run --dry-run")


@app.command("db-check")
@guarded
def db_check(ctx: typer.Context):
    """检查两个数据库连接。"""
    with connections(ctx) as pair:
        for side, db in zip(("Source", "Target"), pair):
            with db.connect() as conn:
                conn.execute(sa.select(1))
                typer.echo(f"{side}  {db.url.drivername}  {db.url.database}  Connected")


@app.command()
@guarded
def init(ctx: typer.Context):
    """仅在目标数据库创建迁移元数据表。"""
    with manager(ctx) as m:
        m.init()
        typer.echo("元数据已初始化")


@app.command()
@guarded
def validate(ctx: typer.Context):
    """检查配置、插件、任务依赖、表结构、唯一性及空值约束。"""
    with manager(ctx) as m:
        tasks = m.plan.select()
        m.validate(tasks)
        typer.echo(f"校验通过，共 {len(tasks)} 个任务")


@app.command()
@guarded
def plan(ctx: typer.Context, task: str | None = None, with_dependencies: bool = False):
    """离线查看任务顺序及回填字段。"""
    plan = load_plan(ctx.obj[0].migration_config)
    tasks = plan.select(task, with_dependencies)
    typer.echo(f"Migration Plan  {plan.config.name}")
    for i, t in enumerate(tasks, 1):
        typer.echo(f"  {i:02}. {t.id}  {t.source.table or t.source.sql_file} -> {t.target.table}")
    typer.echo("延迟回填")
    for t in tasks:
        for rel in t.deferred:
            typer.echo(f"  {t.id}.{rel.target}")
    typer.echo("独立核对命令  migrate verify")


def execute(ctx, mode, task, with_dependencies):
    settings = ctx.obj[0]
    logger.remove()
    sink = logger.add(
        settings.log_dir / "migration.log",
        rotation="10 MB",
        retention="14 days",
        level=settings.log_level,
        encoding="utf-8",
        diagnose=False,
    )
    try:
        with (
            manager(ctx) as m,
            Progress(
                SpinnerColumn(),
                TextColumn("{task.description}"),
                console=console,
                disable=not sys.stderr.isatty(),
                transient=True,
            ) as progress,
        ):
            step = progress.add_task("校验", total=None)

            def update(name, counts, sample):
                progress.update(
                    step,
                    description=f"{name}  已读 {counts.read_count}  成功 {counts.success_count}  失败 {counts.failed_count}",
                )

            result = m.execute(m.plan.select(task, with_dependencies), mode, update)
            typer.echo(dump(result))
            if result["status"] != "completed":
                raise typer.Exit(2)
    finally:
        logger.remove(sink)


@app.command()
@guarded
def run(
    ctx: typer.Context,
    task: str | None = None,
    with_dependencies: bool = False,
    dry_run: bool = False,
):
    """全量执行。--dry-run 只模拟和展示样本字段类型。"""
    execute(ctx, "dry-run" if dry_run else "run", task, with_dependencies)


@app.command()
@guarded
def resume(ctx: typer.Context, task: str | None = None, with_dependencies: bool = False):
    """从最近提交的源游标继续执行。"""
    execute(ctx, "resume", task, with_dependencies)


@app.command()
@guarded
def retry(ctx: typer.Context, task: Annotated[str, typer.Option("--task")]):
    """重读并处理未解决的错误记录。"""
    execute(ctx, "retry", task, False)


@app.command()
@guarded
def verify(
    ctx: typer.Context,
    task: str | None = None,
    sample: Annotated[int | None, typer.Option(min=1)] = None,
):
    """核对映射、目标值、金额合计和外键。--sample 限制字段比对数量。"""
    with manager(ctx) as m:
        results = {b.task.id: verify_task(m, b, sample) for b in m.validate(m.plan.select(task))}
        typer.echo(dump(results))
        if not all(v["ok"] for v in results.values()):
            raise typer.Exit(2)


def get_report(ctx, run_id):
    with manager(ctx) as m, m.target.connect() as conn:
        return m.repo.report(conn, run_id)


@app.command()
@guarded
def rollback(
    ctx: typer.Context, run_id: Annotated[str, typer.Option("--run-id")], apply: bool = False
):
    """预览撤销最近一次已开启撤销保护的纯新增迁移。加 --apply 才会执行。"""
    with manager(ctx) as m:
        typer.echo(dump(rollback_run(m, run_id, apply)))


@app.command()
@guarded
def status(ctx: typer.Context, run_id: str | None = None):
    """查看最近或指定运行的状态。"""
    typer.echo(dump(get_report(ctx, run_id)))


@app.command()
@guarded
def report(ctx: typer.Context, run_id: str | None = None, format: Literal["json"] = "json"):
    """保存 JSON 运行报告。"""
    data = get_report(ctx, run_id)
    path = ctx.obj[0].report_dir / f"{data['run_id']}.{format}"
    path.parent.mkdir(exist_ok=True, parents=True)
    path.write_text(dump(data), encoding="utf-8")
    typer.echo(str(path))


@schema.command("inspect")
@guarded
def inspect_schema(ctx: typer.Context, source: bool = False, target: bool = False):
    """列出一个数据库的表和字段。"""
    if source == target:
        raise ValueError("请指定 --source 或 --target")
    with connections(ctx) as pair:
        typer.echo(dump(analyzer.inspect_database(pair[0 if source else 1])))


@schema.command()
@guarded
def diff(
    ctx: typer.Context,
    source_table: Annotated[str, typer.Option()],
    target_table: Annotated[str, typer.Option()],
):
    """比较字段名、类型、主键和外键。"""
    with connections(ctx) as pair:
        typer.echo(dump(analyzer.compare(pair[0], pair[1], source_table, target_table)[0]))


@schema.command("export")
@guarded
def export_schema(output: Path = Path("configs/schemas")):
    """生成可用于编辑器提示的 JSON Schema。"""
    output.mkdir(exist_ok=True, parents=True)
    for model in (Migration, Task):
        path = output / f"{model.__name__.lower()}.schema.json"
        path.write_text(dump(model.model_json_schema()) + "\n", encoding="utf-8")
        typer.echo(str(path))


@mapping.command()
@guarded
def generate(
    ctx: typer.Context,
    source_table: Annotated[str, typer.Option()],
    target_table: Annotated[str, typer.Option()],
    output: Annotated[Path, typer.Option()],
    uuid4_field: Annotated[
        list[str] | None, typer.Option("--uuid4-field", help="指定生成 UUIDv4 的目标列，可重复传入")
    ] = None,
):
    """生成需要人工审核的映射草稿，拒绝覆盖现有文件。"""
    with connections(ctx) as pair:
        draft = analyzer.compare(
            pair[0], pair[1], source_table, target_table, uuid4_fields=uuid4_field or []
        )[1]
    output.parent.mkdir(exist_ok=True, parents=True)
    with output.open("x", encoding="utf-8") as f:
        f.write(dump(draft) + "\n")
    typer.echo(str(output))

import json
from pathlib import Path

from typer.testing import CliRunner

from db_migrator.cli import app

CONFIG = Path(__file__).resolve().parents[1] / "configs/migration.json"


def test_cli(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    runner = CliRunner()
    result = runner.invoke(app, ["demo"])
    assert result.exit_code == 0, result.output

    def command(*args, code=0):
        result = runner.invoke(app, ["--config", str(CONFIG), "--demo", *args])
        assert result.exit_code == code, result.output
        return result.stdout

    command("db-check")
    command("init")
    command("validate")
    assert "department.parent_id" in command("plan")
    assert "sample_types" in command("run", "--dry-run")
    command("run", "--task", "user_role", "--with-dependencies")
    command("resume")
    command("retry", "--task", "user")
    assert json.loads(command("status"))["status"] == "completed"
    assert json.loads(command("verify"))["order"]["ok"]
    assert Path(command("report", "--format", "json").strip()).is_file()
    assert "old_user" in command("schema", "inspect", "--source")
    tables = ["--source-table", "old_user", "--target-table", "sys_user"]
    assert "username" in command("schema", "diff", *tables)
    command("mapping", "generate", *tables, "--output", "draft.json")
    assert json.loads(Path("draft.json").read_text(encoding="utf-8"))["draft"]
    command("mapping", "generate", *tables, "--output", "draft.json", code=1)
    command(
        "mapping",
        "generate",
        *tables,
        "--uuid4-field",
        "id",
        "--uuid4-field",
        "source_type",
        "--output",
        "ids.json",
    )
    fields = json.loads(Path("ids.json").read_text(encoding="utf-8"))["fields"]
    assert {f["target"] for f in fields if f.get("transforms") == [{"name": "uuid4"}]} == {
        "id",
        "source_type",
    }
    command(
        "mapping",
        "generate",
        *tables,
        "--uuid4-field",
        "department_id",
        "--output",
        "invalid.json",
        code=1,
    )
    assert not Path("invalid.json").exists()
    command("run", "--task", "unknown", code=1)

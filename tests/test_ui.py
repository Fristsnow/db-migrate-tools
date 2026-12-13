import json
import re
from http.client import HTTPConnection
from pathlib import Path
from shutil import copytree
from threading import Thread
from time import monotonic, sleep
from types import SimpleNamespace

import pytest
import sqlalchemy as sa
from typer.testing import CliRunner

from db_migrator.cli import app
from db_migrator.config.loader import load_plan
from db_migrator.ui.server import server
from db_migrator.ui.service import Studio


@pytest.fixture
def studio(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    copytree(Path(__file__).resolve().parents[1] / "configs", "configs")
    return Studio("configs/migration.json", True)


def finish(ui, **options):
    job = ui.dispatch("start", options)
    deadline = monotonic() + 10
    while job["running"]:
        assert monotonic() < deadline
        sleep(0.01)
        job = ui.dispatch("progress", {"id": job["id"]})
    assert "error" not in job, job
    return job


def test_ui_and_cli_share_saved_rules_and_results(studio):
    data = studio.dispatch("open", {})
    assert data["demo"] and data["create"] and data["transforms"]["uuid4"]["once"]
    doc = data["doc"]
    db = studio.dispatch("connect", {"create": True})
    connection = db["connection"]
    pair = {"connection": connection, "source": "old_user", "target": "sys_user"}
    cols = studio.dispatch("columns", pair)
    assert any(c["parent"] == "sys_department" for c in cols["target"])
    assert any(row["target"] == "username" for row in studio.dispatch("compare", pair))
    task = next(t for t in doc["tasks"] if t["id"] == "user")
    task["fields"][0]["transforms"].append({"name": "lowercase"})
    task["relations"][0]["reference_field"] = "id"
    saved = studio.dispatch("save", doc)
    assert (
        load_plan("configs/migration.json").tasks["user"].fields[0].transforms[-1].name
        == "lowercase"
    )
    opts = {"connection": connection, "version": saved["version"]}
    with pytest.raises(ValueError, match="试运行"):
        studio.dispatch("start", dict(opts, mode="run"))
    preview = finish(studio, mode="dry-run", **opts)
    opts["confirmation"] = preview["confirmation"]
    with pytest.raises(ValueError, match="试运行"):
        studio.dispatch("start", dict(opts, mode="run", task="user"))
    result = finish(studio, mode="run", **opts)["result"]
    assert sum(row["success_count"] for row in result["tasks"].values()) == 11
    with pytest.raises(ValueError, match="试运行"):
        studio.dispatch("start", dict(opts, mode="run"))
    assert finish(studio, mode="verify", **opts)["result"]["status"] == "completed"
    assert finish(studio, mode="status", **opts)["result"]["run_id"] == result["run_id"]
    assert CliRunner().invoke(app, ["--demo", "verify"]).exit_code == 0


def test_replace_id_mapping_with_name_lookup_and_reload(studio):
    doc = studio.dispatch("open", {})["doc"]
    connection = studio.dispatch("connect", {"create": True})["connection"]
    user = next(t for t in doc["tasks"] if t["id"] == "user")
    catalog = studio.dispatch(
        "columns", {"connection": connection, "source": "old_user", "target": "sys_department"}
    )
    assert "dept_name" in {col["name"] for col in catalog["source"]}
    assert [col["name"] for col in catalog["target"] if col["pk"]] == ["id"]
    rule = {
        "type": "lookup",
        "source": "dept_name",
        "target": "department_id",
        "lookup": {"table": "sys_department", "match_field": "name", "return_field": "id"},
        "on_missing": "error",
    }
    studio.dispatch("check-relation", rule)
    user["relations"] = [rule]
    saved = studio.dispatch("save", doc)
    assert load_plan(saved["path"]).tasks["user"].relations[0].pairs == [("dept_name", "name")]
    opts = {
        "connection": connection,
        "version": saved["version"],
        "task": "user",
        "dependencies": True,
    }
    preview = finish(studio, mode="dry-run", **opts)
    assert [item["id"] for item in preview["plan"]] == ["department", "user"]
    finish(studio, mode="run", confirmation=preview["confirmation"], **opts)
    checks = finish(studio, mode="verify", **opts)["result"]["checks"]
    assert checks["user"]["ok"] and checks["user"]["found"] == 2


def test_validation_conflicts_and_read_only_preview(studio):
    doc = studio.workspace.read()
    before = doc["version"]
    doc["tasks"][0]["fields"][0]["transforms"] = [{"name": "never_registered_xyz"}]
    with pytest.raises(ValueError, match="插件未注册"):
        studio.dispatch("save", doc)
    assert before == studio.workspace.read()["version"]
    doc = studio.workspace.read()
    (Path("configs") / doc["config"]["tasks"][0]["file"]).write_text(
        json.dumps(doc["tasks"][0]), encoding="utf-8"
    )
    with pytest.raises(ValueError, match="其他窗口"):
        studio.dispatch("save", doc)
    opts = {
        "connection": studio.dispatch("connect", {"create": True})["connection"],
        "version": studio.workspace.read()["version"],
    }
    preview = finish(studio, mode="dry-run", **opts)
    path = Path("configs/sql/order.sql")
    path.write_text(path.read_text("utf-8") + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="试运行"):
        studio.dispatch("start", dict(opts, mode="run", confirmation=preview["confirmation"]))
    assert CliRunner().invoke(app, ["--demo", "status"]).exit_code != 0


def test_new_project_paths_and_preservation(studio):
    before = studio.workspace.read()
    with pytest.raises(ValueError):
        studio.dispatch("switch", {"name": "../other"})
    doc = studio.dispatch("switch", {"name": "users", "create": True})
    doc["config"]["tasks"] = [{"id": "role", "file": "../outside.json"}]
    doc["tasks"] = [next(t for t in before["tasks"] if t["id"] == "role")]
    with pytest.raises(ValueError):
        studio.dispatch("save", doc)
    doc["config"]["tasks"][0]["file"] = "mappings/ui/role.json"
    saved = studio.dispatch("save", doc)
    assert list(load_plan(saved["path"]).tasks) == ["role"]
    assert studio.dispatch("projects", {})["names"] == ["users"]
    assert studio.dispatch("switch", {"name": ""}) == before
    assert not Path("configs/projects/outside.json").exists()


def test_failed_connection_switch_invalidates_target(studio):
    db = studio.dispatch("connect", {"create": True})
    opts = {"connection": db["connection"], "version": studio.workspace.read()["version"]}
    preview = finish(studio, mode="dry-run", **opts)
    other = {"driver": "sqlite", "database": "missing.sqlite"}
    studio.demo = False
    with pytest.raises(ValueError, match="找不到"):
        studio.dispatch("connect", {"session": {"source": other, "target": other}})
    assert not Path("missing.sqlite").exists()
    with pytest.raises(ValueError, match="连接已变化"):
        studio.dispatch("start", dict(opts, mode="run", confirmation=preview["confirmation"]))


def test_ui_reports_which_mysql_connection_failed(studio, monkeypatch):
    studio.demo = False
    session = {
        side: {
            "driver": "mysql",
            "database": side,
            "host": "127.0.0.1",
            "port": 3306,
            "username": "test",
        }
        for side in ("source", "target")
    }

    def inspect_db(db):
        assert db.url.drivername == "mysql+pymysql"
        if db.url.database == "target":
            raise sa.exc.OperationalError(None, None, Exception(2003, "private details"))
        return SimpleNamespace(get_table_names=list)

    monkeypatch.setattr(sa, "inspect", inspect_db)
    with pytest.raises(ValueError, match="目标库连接失败.*端口") as error:
        studio.dispatch("connect", {"session": session})
    assert "private details" not in str(error.value)
    assert studio.connection is None


def test_cli_opens_ui_with_selected_configuration(monkeypatch):
    calls = []
    monkeypatch.setattr("db_migrator.ui.server.serve", lambda *args: calls.append(args))
    result = CliRunner().invoke(
        app, ["--config", "other.json", "--demo", "ui", "--port", "0", "--no-open"]
    )
    assert result.exit_code == 0, result.output
    assert calls == [(Path("other.json"), True, 0, False)]


def test_local_http_access_and_session_secrets(studio):
    with server(studio.workspace.path, port=0) as srv:
        thread = Thread(target=srv.serve_forever)
        thread.start()

        def send(path, text=None, **headers):
            client = HTTPConnection("127.0.0.1", srv.server_port, timeout=4)
            try:
                client.request("POST" if text else "GET", path, text, headers)
                resp = client.getresponse()
                return resp.status, resp.read().decode()
            finally:
                client.close()

        try:
            status, html = send("/")
            assert status == 200
            token = re.search(r'name="token" content="([0-9a-f]+)"', html)[1]
            for name in ("style.css", "app.js", "editors.js", "widgets.js"):
                assert send("/" + name)[0] == 200
            assert send("/.env")[0] == 404
            assert send("/", Host="another-host")[0] == 403
            assert send("/api/open", "{}")[0] == 403
            headers = {"Content-Type": "application/json", "X-Studio": token}
            assert send("/api/open", "{}", Origin="https://other.invalid", **headers)[0] == 403
            assert send("/api/open", "{}", **headers)[0] == 200
            studio.dispatch("connect", {"create": True})
            session = {
                side: {"driver": "sqlite", "database": path, "password": "secret-not-stored"}
                for side, path in [
                    ("source", "demo/legacy.sqlite"),
                    ("target", "demo/target.sqlite"),
                ]
            }
            status, body = send("/api/connect", json.dumps({"session": session}), **headers)
            assert status == 200 and "secret-not-stored" not in body
            assert not Path(".env").exists()
        finally:
            srv.shutdown()
            thread.join()

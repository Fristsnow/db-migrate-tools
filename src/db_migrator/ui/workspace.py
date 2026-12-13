"""Versioned editing of the same configuration files used by the CLI."""

import json
import os
from hashlib import sha256
from pathlib import Path
from tempfile import NamedTemporaryFile

from db_migrator.config.loader import load_plan, unique_pairs
from db_migrator.schemas.mapping import Task
from db_migrator.schemas.migration import Migration


def encode(data):
    return json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n"


def replace_file(path: Path, content: bytes):
    path.parent.mkdir(exist_ok=True, parents=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as f:
        temp = Path(f.name)
        f.write(content)
    try:
        if path.exists():
            temp.chmod(path.stat().st_mode)
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


class Workspace:
    def __init__(self, path):
        self.path = Path(path).absolute()
        self.root = self.path.parent.resolve()
        if self.path.suffix.lower() != ".json" or self.path.is_symlink():
            raise ValueError("请指定普通 JSON 配置文件")
        self.path = self.root / self.path.name

    def resolve(self, name):
        path = (self.root / name).resolve()
        if (
            not path.is_relative_to(self.root)
            or path.suffix.lower() != ".json"
            or path == self.path
        ):
            raise ValueError("任务文件必须是配置目录内的独立 JSON 文件")
        return path

    def read(self):
        version = sha256(str(self.path).encode())

        def read_one(path):
            if path.is_symlink():
                raise ValueError("不支持符号链接")
            raw = path.read_bytes()
            version.update(sha256(raw).digest())
            return json.loads(raw.decode("utf-8-sig"), object_pairs_hook=unique_pairs)

        config = {"name": "新迁移方案", "namespace": "migration_v1", "tasks": []}
        tasks = []
        if self.path.exists():
            config = read_one(self.path)
            for ref in Migration.model_validate(config).tasks:
                file = self.resolve(ref.file)
                task = None
                if file.is_file():
                    task = read_one(file)
                    if not isinstance(task, dict) or task.get("id") != ref.id:
                        raise ValueError(f"{ref.file} 任务 ID 与全局配置不一致")
                elif ref.enabled:
                    raise ValueError(f"缺少任务文件 {ref.file}")
                tasks.append(task)
        return {
            "config": config,
            "tasks": tasks,
            "version": version.hexdigest(),
            "path": str(self.path),
        }

    def current(self, version):
        doc = self.read()
        if version != doc["version"]:
            raise ValueError("配置已被其他窗口或终端修改，请先备份当前草稿并刷新页面")
        return doc

    def save(self, doc):
        old = self.current(doc["version"])
        config = Migration.model_validate(doc["config"])
        original = {
            r["id"]: (r["file"], t)
            for r, t in zip(old["config"]["tasks"], old["tasks"], strict=True)
        }
        drafts = {}
        used = set()
        for ref, raw in zip(config.tasks, doc["tasks"], strict=True):
            file = self.resolve(ref.file)
            if file in used:
                raise ValueError("不能让两个任务共用同一个文件")
            used.add(file)
            previous = original.get(ref.id)
            if previous is None:
                if ref.file != f"mappings/ui/{ref.id}.json" or file.exists():
                    raise ValueError(f"新任务 {ref.id} 请使用未占用的 mappings/ui/{ref.id}.json")
            elif ref.file != previous[0]:
                raise ValueError("请在终端调整已登记任务的文件路径")
            elif encode(raw) == encode(previous[1]):
                continue
            task = Task.model_validate(raw)
            if task.id != ref.id:
                raise ValueError(f"任务 ID 必须为 {ref.id}")
            drafts[file] = encode(raw)
        if encode(doc["config"]) != encode(old["config"]):
            drafts[self.path] = encode(doc["config"])
        load_plan(self.path, drafts=drafts)
        self.current(doc["version"])
        originals: dict[Path, bytes | None] = {}
        try:
            for path, text in drafts.items():
                originals[path] = path.read_bytes() if path.exists() else None
                replace_file(path, text.encode("utf-8"))
        except OSError:
            for path, data in reversed(originals.items()):
                if data is None:
                    path.unlink(missing_ok=True)
                else:
                    replace_file(path, data)
            raise
        return self.read()

"""评测运行登记（run registry）。

每次运行写一行，记录 run_id、commit、数据集哈希、口径/裁判版本、
产物路径与关键指标。用于回答“上次为什么 76、这次为什么 74”。
"""

import json
import time
import uuid
from pathlib import Path
from typing import Any

DEFAULT_PATH = Path("results/registry/runs.jsonl")


def new_run_id(prefix: str = "run") -> str:
    """时间戳 + 随机后缀，避免同秒冲突，同时保持可读。"""
    return f"{prefix}-{time.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:6]}"


def append(path: Path | str, entry: dict[str, Any]) -> dict[str, Any]:
    """追加一条 run；返回补齐字段后的条目。"""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    item = {"run_id": entry.get("run_id") or new_run_id(), "created_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
            **entry}
    with target.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(item, ensure_ascii=False) + "\n")
    return item


def read_all(path: Path | str = DEFAULT_PATH) -> list[dict[str, Any]]:
    target = Path(path)
    if not target.exists():
        return []
    entries: list[dict[str, Any]] = []
    with target.open(encoding="utf-8") as handle:
        for line in handle:
            text = line.strip()
            if text:
                entries.append(json.loads(text))
    return entries


def latest(path: Path | str = DEFAULT_PATH, kind: str | None = None) -> dict[str, Any] | None:
    """最近一次运行；可按 kind（records/grade/full）过滤。"""
    entries = [entry for entry in read_all(path) if kind is None or entry.get("kind") == kind]
    return entries[-1] if entries else None

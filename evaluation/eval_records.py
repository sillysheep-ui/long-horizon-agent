"""评测记录（records.jsonl）的读写与版本指纹。

records 是一次评测的原始事实源：用例、模型输出、检查明细、裁判结果。
生成与判分分离后，判分/重算都可以只读 records。
"""

import hashlib
import json
import subprocess
from pathlib import Path
from typing import Any

RECORD_VERSION = 1


def dataset_sha(path: Path | str) -> str:
    """数据集内容哈希，用于报告与 registry 追溯。"""
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()[:16]


def git_version() -> tuple[str, bool]:
    """返回 (短 commit, 是否有未提交改动)；不在 git 仓库时 commit=unknown。"""
    try:
        commit = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            capture_output=True, text=True, check=True, timeout=5,
        ).stdout.strip() or "unknown"
        dirty = bool(subprocess.run(
            ["git", "status", "--porcelain"],
            capture_output=True, text=True, check=True, timeout=10,
        ).stdout.strip())
        return commit, dirty
    except (OSError, subprocess.SubprocessError):
        return "unknown", False


def write_records(path: Path | str, records: list[dict[str, Any]]) -> Path:
    """写 JSONL；每条记录自带 trial/pool/checks/raw，便于单独重放。"""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", encoding="utf-8") as handle:
        for record in records:
            entry = dict(record)
            entry["record_version"] = RECORD_VERSION
            handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return target


def read_records(path: Path | str) -> list[dict[str, Any]]:
    """读 JSONL；空行忽略，坏行直接报错（避免静默丢数据）。"""
    source = Path(path)
    records: list[dict[str, Any]] = []
    with source.open(encoding="utf-8") as handle:
        for number, line in enumerate(handle, 1):
            text = line.strip()
            if not text:
                continue
            try:
                records.append(json.loads(text))
            except json.JSONDecodeError as error:
                raise ValueError(f"records 第 {number} 行不是合法 JSON：{error}") from error
    return records


def trial_groups(records: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    """按用例分组，组内按 trial 排序。"""
    groups: dict[str, list[dict[str, Any]]] = {}
    for record in records:
        groups.setdefault(str(record.get("id")), []).append(record)
    for items in groups.values():
        items.sort(key=lambda item: int(item.get("trial") or 0))
    return groups


def append_record(path: Path | str, record: dict[str, Any]) -> Path:
    """逐条追加，进程被 kill 也保留已完成的部分。"""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    entry = dict(record)
    entry["record_version"] = RECORD_VERSION
    with target.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
        handle.flush()
    return target

"""badcase 台账：记录“哪个用例、哪个检查、什么归因、哪次提交修好、哪次跑批验证”。

台账存在仓库里（evaluation/badcases.json），跟用例和回归集一起版本化；
triage 负责发现，台账负责追踪，避免同一类失败反复出现又反复遗忘。
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path
from typing import Any

DEFAULT_PATH = Path("evaluation/badcases.json")


def load(path: Path | str = DEFAULT_PATH) -> dict[str, Any]:
    source = Path(path)
    if not source.exists():
        return {"version": 1, "cases": []}
    return json.loads(source.read_text(encoding="utf-8"))


def save(path: Path | str, data: dict[str, Any]) -> Path:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return target


def _next_id(cases: list[dict[str, Any]]) -> str:
    prefix = f"bc-{time.strftime('%Y%m%d')}-"
    serial = [int(item["id"].rsplit("-", 1)[1]) for item in cases
              if str(item.get("id", "")).startswith(prefix) and item["id"].rsplit("-", 1)[-1].isdigit()]
    return f"{prefix}{max(serial, default=0) + 1:02d}"


def add(path: Path | str = DEFAULT_PATH, *, case_id: str, check: str, cause: str,
        action: str = "", note: str = "", source_run: str = "") -> dict[str, Any]:
    data = load(path)
    entry = {
        "id": _next_id(data["cases"]),
        "case_id": case_id,
        "check": check,
        "cause": cause,
        "action": action,
        "status": "open",
        "opened_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "fix_commit": "",
        "verify_run": "",
        "note": note,
        "source_run": source_run,
    }
    data["cases"].append(entry)
    save(path, data)
    return entry


def close(path: Path | str, badcase_id: str, *, commit: str = "",
          verify_run: str = "", note: str = "") -> dict[str, Any]:
    data = load(path)
    for entry in data["cases"]:
        if entry["id"] != badcase_id:
            continue
        entry.update({
            "status": "fixed",
            "fix_commit": commit,
            "verify_run": verify_run,
            "closed_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        })
        if note:
            entry["note"] = (entry.get("note", "") + " | " + note).strip(" |")
        save(path, data)
        return entry
    raise KeyError(f"没有这条 badcase：{badcase_id}")


def for_case(case_id: str, path: Path | str = DEFAULT_PATH) -> list[dict[str, Any]]:
    return [entry for entry in load(path)["cases"] if entry["case_id"] == case_id]


def summary(path: Path | str = DEFAULT_PATH) -> dict[str, Any]:
    cases = load(path)["cases"]
    by_status: dict[str, int] = {}
    by_cause: dict[str, int] = {}
    for entry in cases:
        by_status[entry["status"]] = by_status.get(entry["status"], 0) + 1
        by_cause[entry["cause"]] = by_cause.get(entry["cause"], 0) + 1
    return {"total": len(cases), "by_status": by_status, "by_cause": by_cause}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="badcase 台账")
    parser.add_argument("--path", default=str(DEFAULT_PATH))
    sub = parser.add_subparsers(dest="command", required=True)

    add_parser = sub.add_parser("add", help="登记一条失败")
    add_parser.add_argument("--case", required=True)
    add_parser.add_argument("--check", required=True)
    add_parser.add_argument("--cause", required=True)
    add_parser.add_argument("--action", default="")
    add_parser.add_argument("--note", default="")
    add_parser.add_argument("--source-run", default="")

    close_parser = sub.add_parser("close", help="标记已修复并记录验证")
    close_parser.add_argument("id")
    close_parser.add_argument("--commit", default="")
    close_parser.add_argument("--verify-run", default="")
    close_parser.add_argument("--note", default="")

    sub.add_parser("list", help="按状态和归因汇总")

    args = parser.parse_args(argv)
    if args.command == "add":
        entry = add(args.path, case_id=args.case, check=args.check, cause=args.cause,
                    action=args.action, note=args.note, source_run=args.source_run)
        print(json.dumps(entry, ensure_ascii=False))
    elif args.command == "close":
        entry = close(args.path, args.id, commit=args.commit, verify_run=args.verify_run,
                      note=args.note)
        print(json.dumps(entry, ensure_ascii=False))
    else:
        print(json.dumps(summary(args.path), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

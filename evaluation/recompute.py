"""按当前口径离线重算历史 records 的可交付数，不重新生成、不调裁判。"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from evaluation import scoring


def recompute(records: list[dict]) -> dict:
    old = new = unjudged = blocked_checks = blocked_fabrication = 0
    for record in records:
        checks = record.get("checks") or {}
        judge = record.get("judge") or {}
        rubric = judge.get("rubric")
        fabrication = bool(judge.get("fabrication"))
        all_checks = bool(checks) and all(checks.values())
        if all_checks and rubric is not None and rubric >= 0.7 and not fabrication:
            old += 1
        verdict = scoring.is_deliverable(record)
        if verdict is True:
            new += 1
        elif not all_checks:
            blocked_checks += 1
        elif verdict is None:
            unjudged += 1
        else:
            blocked_fabrication += 1
    return {"cases": len(records), "old_deliverable": old, "new_deliverable": new,
            "unjudged": unjudged, "blocked_by_checks": blocked_checks,
            "blocked_by_fabrication": blocked_fabrication}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--records", required=True, type=Path)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    records = json.loads(args.records.read_text())
    result = recompute(records)
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        for key, value in result.items():
            print(f"{key}: {value}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

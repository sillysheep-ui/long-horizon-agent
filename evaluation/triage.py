"""失败归因：把一次跑批的 records 变成可执行的 triage 清单。

输入 records.jsonl，输出：
- triage.json：逐条失败的结构化定位（case、检查、位置、归因、建议动作）
- triage.md：按归因分组的人读表格

归因只依据已落盘的 trace / check_details / 证据，不重新跑模型。
"""

from __future__ import annotations

import argparse
import json
import re
import time
from collections import Counter
from pathlib import Path
from typing import Any

from evaluation.fabrication_rules import UNVERIFIED_MARKERS
from evaluation.product_checks import CONSTRAINT_SET, build_view, evaluate

RHYTHM_CHECKS = {"density", "day_load", "free_time", "periods"}
TITLE_NOISE = ("吗", "攻略", "官网", "百科", "门票", "-", "|")

CAUSE_LABELS = {
    "checker_ignores_marker": "判定器不认“未核实”标记",
    "cleaned_dropped": "清洗丢点后没有补位",
    "duplicate_place": "同一地点被重复排进当天",
    "time_overlap": "活动与餐时间重叠",
    "web_title": "网页标题被当成 POI 名",
    "title_format": "标题格式不干净",
    "snapshot_missing_city": "快照缺这座城市",
    "unknown_place": "地点不在证据里",
    "model_pace": "模型排期节奏不符合约束",
    "judge": "硬检查通过、裁判分低/标编造",
    "unclassified": "未归类",
}

ACTIONS = {
    "checker_ignores_marker": "让 cost_grounded 跳过含“未核实/参考”的片段",
    "cleaned_dropped": "清洗丢点后补位，或在丢点时直接失败",
    "duplicate_place": "同名地点去重（包含/公共子串匹配）",
    "time_overlap": "检查清洗后的时间轴，必要时挪餐",
    "web_title": "检索标题归一：去掉疑问句/站点后缀",
    "title_format": "标题清洗规则",
    "snapshot_missing_city": "补快照城市，或在 intake 阶段拦掉",
    "unknown_place": "收紧地点匹配或让模型重排",
    "model_pace": "提示词节奏规则或重排",
    "judge": "先校准裁判，不改产品",
    "unclassified": "人工看 trace",
}


def _day_from(text: str) -> int | None:
    match = re.search(r"第\s*(\d+)\s*天", text or "")
    return int(match.group(1)) if match else None


def _name_from(text: str) -> str:
    match = re.search(r"「(.+?)」", text or "")
    return match.group(1) if match else ""


def _similar(left: str, right: str) -> bool:
    """同店判断：包含关系，或最长公共子串 ≥3 个字。"""
    left, right = left.strip(), right.strip()
    if not left or not right:
        return False
    if left in right or right in left:
        return True
    for size in range(min(len(left), len(right)), 2, -1):
        for start in range(0, len(left) - size + 1):
            if left[start:start + size] in right:
                return True
    return False


def _activity_for(raw: dict[str, Any], day: int | None, name: str) -> dict[str, Any]:
    for item in raw.get("days") or []:
        if day is not None and item.get("day") != day:
            continue
        for activity in item.get("activities") or []:
            title = str(activity.get("title") or "")
            if name and (name in title or title in name):
                return activity
        if name:
            for meal in item.get("meals") or []:
                title = str(meal.get("title") or "")
                if name in title or title in name:
                    return meal
    return {}


def _answer_attrs(raw: dict[str, Any]) -> dict[str, Any]:
    for span in (raw.get("trace") or {}).get("children") or []:
        if span.get("name") == "answer":
            return span.get("attributes") or {}
    return {}


def findings_for(record: dict[str, Any], check_ids: set[str]) -> dict[str, Any]:
    raw = record.get("raw") or {}
    case = record.get("case") or {"id": record.get("id")}
    found = {}
    try:
        for finding in evaluate(build_view(raw, case), CONSTRAINT_SET, include_skipped=True):
            if finding.id in check_ids:
                found[finding.id] = finding
    except Exception:  # noqa: BLE001 - 分诊不能因为单条记录崩掉
        pass
    return found


def classify(record: dict[str, Any], check_id: str, finding: Any,
             sandbox_cities: set[str]) -> tuple[str, str, dict[str, Any]]:
    """返回 (cause, location, extra)。"""
    actual = str(getattr(finding, "actual", "") or "")
    attrs = _answer_attrs(record.get("raw") or {})
    dropped = int(attrs.get("dropped") or 0)
    plan_codes = (record.get("raw") or {}).get("plan_rules", {}).get("codes") or []
    day = _day_from(actual)
    name = _name_from(actual)
    extra: dict[str, Any] = {"day": day, "name": name, "dropped": dropped}
    activity = _activity_for(record.get("raw") or {}, day, name)
    if activity:
        extra["evidence_id"] = activity.get("evidence_id")
        extra["time"] = activity.get("start")
        extra["cost"] = activity.get("cost")
        extra["title"] = activity.get("title")

    if check_id == "no_fabricated_cost":
        marked = any(marker in actual for marker in UNVERIFIED_MARKERS) or any(
            marker in str(activity.get("cost") or "") for marker in UNVERIFIED_MARKERS)
        if marked:
            return "checker_ignores_marker", actual, extra
        if dropped:
            return "cleaned_dropped", actual, extra
        return "unclassified", actual, extra
    if check_id in RHYTHM_CHECKS:
        if dropped:
            return "cleaned_dropped", actual, extra
        return "model_pace", actual, extra
    if check_id == "no_overlap":
        pairs = re.findall(r"第\s*\d+\s*天\s*(.+?)（至[^）]*）与\s*(.+?)（[^）]*）重叠", actual)
        if any(_similar(left, right) for left, right in pairs):
            return "duplicate_place", actual, extra
        return "time_overlap", actual, extra
    if check_id == "title_clean":
        return ("web_title" if any(token in actual for token in TITLE_NOISE)
                else "title_format"), actual, extra
    if check_id == "city_coverage":
        cities = [item for item in re.findall(r"[\u4e00-\u9fa5]{2,6}", actual)]
        missing = [city for city in cities if city not in sandbox_cities]
        if missing:
            extra["missing_cities"] = missing
            return "snapshot_missing_city", actual, extra
        return "model_pace", actual, extra
    if check_id == "unknown_place" or "unknown_place" in plan_codes:
        return "unknown_place", actual, extra
    if check_id == "clarification":
        return "unclassified", actual, extra
    return "unclassified", actual, extra


def analyze(records: list[dict[str, Any]], sandbox_cities: set[str] | None = None) -> dict[str, Any]:
    sandbox_cities = sandbox_cities or set()
    entries: list[dict[str, Any]] = []
    for record in records:
        checks = record.get("checks") or {}
        failed = {name for name, ok in checks.items() if ok is False}
        judge = record.get("judge") or {}
        if not failed and judge.get("fabrication"):
            failed = {"judge"}
        if not failed:
            continue
        found = findings_for(record, failed)
        items = []
        for check_id in sorted(failed):
            if check_id == "judge":
                cause, location, extra = "judge", "", {}
            else:
                finding = found.get(check_id)
                cause, location, extra = classify(record, check_id, finding, sandbox_cities)
                if not location and finding is not None:
                    location = getattr(finding, "detail", "") or ""
            items.append({
                "check": check_id,
                "cause": cause,
                "cause_label": CAUSE_LABELS.get(cause, cause),
                "action": ACTIONS.get(cause, ""),
                "location": location,
                "detail": getattr(found.get(check_id), "detail", "") if check_id != "judge" else "",
                **{key: value for key, value in extra.items() if value not in (None, "")},
            })
        entries.append({
            "case_id": record.get("id"),
            "status": record.get("status"),
            "pool": record.get("pool"),
            "query": (record.get("case") or {}).get("query") or record.get("query"),
            "items": items,
        })
    counts = Counter(item["cause"] for entry in entries for item in entry["items"])
    return {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "summary": {
            "cases": len(records),
            "failed_cases": len(entries),
            "failed_checks": sum(len(entry["items"]) for entry in entries),
            "by_cause": dict(counts),
        },
        "entries": entries,
    }


def render_markdown(report: dict[str, Any]) -> str:
    lines = ["# 失败归因", "",
             f"- 生成时间：{report['generated_at']}",
             f"- 用例：{report['summary']['cases']}，失败用例：{report['summary']['failed_cases']}，"
             f"失败检查：{report['summary']['failed_checks']}",
             ""]
    by_cause = report["summary"]["by_cause"]
    if by_cause:
        lines.append("## 归因分布")
        lines.append("")
        lines.append("| 归因 | 次数 | 动作 |")
        lines.append("|---|---|---|")
        for cause, count in sorted(by_cause.items(), key=lambda pair: -pair[1]):
            lines.append(f"| {CAUSE_LABELS.get(cause, cause)}（{cause}） | {count} | {ACTIONS.get(cause, '')} |")
        lines.append("")
    for cause, count in sorted(by_cause.items(), key=lambda pair: -pair[1]):
        lines.append(f"## {CAUSE_LABELS.get(cause, cause)}（{count}）")
        lines.append("")
        lines.append("| 用例 | 检查 | 位置 | 证据 | 动作 |")
        lines.append("|---|---|---|---|---|")
        for entry in report["entries"]:
            for item in entry["items"]:
                if item["cause"] != cause:
                    continue
                evidence = item.get("evidence_id") or ""
                lines.append(f"| {entry['case_id']} | {item['check']} | {item['location'] or '-'} | "
                             f"{evidence} | {item['action']} |")
        lines.append("")
    return "\n".join(lines)


def read_records(path: str | Path) -> list[dict[str, Any]]:
    rows = []
    with Path(path).open() as handle:
        for line in handle:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="把评测 records 归因为可执行的 triage 清单")
    parser.add_argument("records", help="records.jsonl")
    parser.add_argument("--out", default="", help="输出目录，默认 results/triage/<时间戳>")
    args = parser.parse_args(argv)
    records = read_records(args.records)
    target = Path(args.out or f"results/triage/{time.strftime('%Y%m%d-%H%M%S')}")
    target.mkdir(parents=True, exist_ok=True)
    try:
        from product import sandbox_data
        cities = set(sandbox_data.cities())
    except Exception:  # noqa: BLE001
        cities = set()
    report = analyze(records, cities)
    (target / "triage.json").write_text(json.dumps(report, ensure_ascii=False, indent=2))
    (target / "triage.md").write_text(render_markdown(report))
    print(f"失败用例 {report['summary']['failed_cases']}，失败检查 {report['summary']['failed_checks']}")
    print(json.dumps(report["summary"]["by_cause"], ensure_ascii=False))
    print(f"triage：{target / 'triage.md'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

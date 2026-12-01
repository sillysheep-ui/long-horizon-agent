"""产品行程生成质量评测：固定场景 + 确定性检查 + rubric 裁判。

用法：
    python3 -m evaluation.product_eval --profile api_only --limit 8
    python3 -m evaluation.product_eval --profile local_first --db /tmp/eval-local.db

结果写到 results/product_eval/<时间戳>-<profile>/，含 report.md 与 records.json。
"""

import argparse
import asyncio
import hashlib
import json
import os
import random
import time
from pathlib import Path
from typing import Any

from openai import AsyncOpenAI

from evaluation import data_quality, eval_records, registry, scoring
from evaluation.contract import CheckRecord, SuiteReport, dataset_version
from evaluation.fabrication_rules import itinerary_claims
from evaluation.metrics import pass_metrics
from evaluation.metrics import summarize as summarize_metrics
from evaluation.product_checks import CONSTRAINT_SET, check_details, summarize
from evaluation.product_judge import judge as judge_itinerary
from evaluation.stage_checks import evaluator_health, summarize_trajectory
from product import static_eval
from product.orchestrator import AgentWorkflow
from product.store import Store
from tools import sandbox as sandbox_data

CASES_PATH = Path(__file__).with_name("product_cases.json")
JUDGE_CACHE = Path("results/judge_cache")


def _compact(result: dict[str, Any]) -> dict[str, Any]:
    days = []
    for day in result.get("days") or []:
        days.append({
            "day": day.get("day"),
            "city": day.get("city"),
            "activities": [{
                "start": a.get("start"), "duration": a.get("duration"),
                "title": a.get("title"), "description": a.get("description"),
                "transport": a.get("transport"), "cost": a.get("cost"),
                "evidence_id": a.get("evidence_id"),
            } for a in day.get("activities") or []],
            "meals": [{
                "start": m.get("start"), "duration": m.get("duration"),
                "title": m.get("title"), "evidence_id": m.get("evidence_id"),
            } for m in day.get("meals") or [] if isinstance(m, dict)],
        })
    evidence = result.get("evidence") or []
    return {
        "summary": result.get("summary"),
        "days": days,
        "notes": result.get("notes"),
        "evidence_stats": {
            "total": len(evidence),
            "ok": sum(1 for e in evidence if e.get("status") == "ok"),
            "simulated": sum(1 for e in evidence if e.get("simulated")),
            "sources": sorted({str(e.get("source")) for e in evidence}),
        },
    }


async def run_case(workflow: AgentWorkflow, store: Store, case: dict[str, Any]) -> dict[str, Any]:
    try:
        store.create_trip(case["query"])
        job = store.claim()
        if job is None:
            return {"id": case["id"], "error": "任务未入队", "checks": {}, "elapsed": 0.0}
        started = time.monotonic()
        result = await workflow.run(job)
        elapsed = round(time.monotonic() - started, 2)
        store.finish(job, result)
        trajectory = summarize_trajectory(case, result)
        trace = result.get("trace") or {}
        trajectory["latency_ms"] = {child.get("name"): child.get("latency_ms") or 0
                                    for child in trace.get("children") or []}
        details = check_details(case, result)
        checks = {name: bool(info["ok"]) for name, info in details.items()
                  if info["status"] == "judged"}
        return {"id": case["id"], "query": case["query"], "status": result.get("status"),
                "pool": case.get("pool", "unknown"), "result": _compact(result),
                "raw": result, "checks": checks, "check_details": details,
                "fabrication_hint": itinerary_claims(result),
                "trajectory": trajectory, "elapsed": elapsed}
    except Exception as error:
        return {"id": case["id"], "query": case["query"], "pool": case.get("pool", "unknown"),
                "error": str(error)[:300], "checks": {}, "elapsed": 0.0}


def judge_settings(args: argparse.Namespace, spec: dict) -> tuple[str, bool, str]:
    """解析裁判配置：CLI > spec > 环境变量 > 默认。

    返回 (模型名, 是否关闭, 关闭原因)。
    """
    judge = (spec.get("judge") or {}) if spec else {}
    status = str(judge.get("status") or "").lower()
    disabled = status in {"disabled", "off", "none"}
    model = (args.judge_model or str(judge.get("model") or "")
             or os.environ.get("JUDGE_MODEL_ID") or "deepseek-chat")
    return model, disabled, str(judge.get("reason") or "")


def judge_client_for(args: argparse.Namespace) -> tuple[AsyncOpenAI, str]:
    """裁判后端：默认外部 API；local 走 LOCAL_MODEL_BASE_URL 的 OpenAI 兼容服务。"""
    if args.judge_backend == "local":
        base = os.environ.get("LOCAL_MODEL_BASE_URL", "http://127.0.0.1:8080/v1")
        key = os.environ.get("LOCAL_MODEL_API_KEY", "local")
        model = args.judge_model or os.environ.get("LOCAL_MODEL_NAME") or "local-qwen3-4b"
        return AsyncOpenAI(base_url=base, api_key=key, timeout=600), model
    client = AsyncOpenAI(base_url=os.environ.get("OPENAI_BASE_URL"),
                         api_key=os.environ.get("OPENAI_API_KEY"), timeout=120)
    return client, args.judge_model or os.environ.get("JUDGE_MODEL_ID") or "deepseek-chat"


def _judge_cache_path(model: str, case_id: str, raw: dict[str, Any]) -> Path:
    payload = json.dumps({"model": model, "case": case_id, "raw": _compact(raw)},
                         ensure_ascii=False, sort_keys=True)
    digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()[:24]
    return JUDGE_CACHE / f"{digest}.json"


async def grade_record(record: dict[str, Any], args: argparse.Namespace,
                       client: AsyncOpenAI, judge_model: str) -> dict[str, Any]:
    """对一条已有 raw 结果的记录做判分；生成与判分由此分离。"""
    case = record.get("case") or {}
    raw = record.get("raw") or {}
    if not raw:
        return record
    details = check_details(case, raw)
    record["checks"] = {name: bool(info["ok"]) for name, info in details.items()
                        if info["status"] == "judged"}
    record["check_details"] = details
    record["status"] = raw.get("status") or record.get("status")
    record["pool"] = case.get("pool", record.get("pool", "unknown"))
    record["fabrication_hint"] = itinerary_claims(raw)
    if client is not None and not args.skip_judge and case.get("expect") != "needs_clarification":
        cache = None if getattr(args, "no_judge_cache", False) else _judge_cache_path(
            judge_model, str(case.get("id") or record.get("id") or ""), raw)
        if cache is not None and cache.exists():
            record["judge"] = json.loads(cache.read_text(encoding="utf-8"))
        else:
            record["judge"] = await judge_itinerary(client, judge_model, case, _compact(raw))
            if cache is not None:
                cache.parent.mkdir(parents=True, exist_ok=True)
                cache.write_text(json.dumps(record["judge"], ensure_ascii=False), encoding="utf-8")
        if args.judge2_model:
            second = await judge_itinerary(client, args.judge2_model, case, _compact(raw))
            first_rubric = record["judge"].get("rubric")
            second_rubric = second.get("rubric")
            record["judge"]["second_rubric"] = second_rubric
            record["judge"]["agreement"] = (round(abs(first_rubric - second_rubric), 3)
                                            if first_rubric is not None and second_rubric is not None else None)
    judge = record.get("judge") or {}
    record["score"] = scoring.combined_score(record["checks"], judge.get("rubric"),
                                             bool(judge.get("fabrication")))
    record["score_signal"] = scoring.combined_score_v2(record["checks"], judge.get("rubric"),
                                                       bool(judge.get("fabrication")))
    return record


def register_run(kind: str, args: argparse.Namespace, cases: list[dict[str, Any]],
                 cases_path: Path, trials: int, target: Path | None,
                 records_path: Path | None, summary: dict[str, Any] | None = None,
                 judge_model: str = "", parent_run_id: str = "") -> dict[str, Any]:
    """写一行运行登记；失败不影响主流程。"""
    try:
        commit, dirty = eval_records.git_version()
        entry = registry.append(
            args.registry or registry.DEFAULT_PATH,
            {
                "kind": kind,
                "status": "completed",
                "resumed_from": getattr(args, "resume", "") or "",
                "replay": getattr(args, "replay", "") or "",
                "parent_run_id": parent_run_id,
                "commit": commit,
                "dirty": dirty,
                "dataset": str(cases_path),
                "dataset_sha": eval_records.dataset_sha(cases_path),
                "split": args.split,
                "pool": args.pool or ("sandbox" if args.static else ""),
                "static": bool(args.static),
                "profile": args.profile,
                "cases": len(cases),
                "trials": trials,
                "judge_backend": args.judge_backend,
                "judge_model": judge_model,
                "score_version": scoring.SCORE_VERSION,
                "constraint_set": CONSTRAINT_SET.version,
                "records_path": str(records_path) if records_path else "",
                "report_path": str(target) if target else "",
                "summary": summary or {},
            },
        )
        return entry
    except OSError as error:
        print(f"[registry] 写入失败：{error}")
        return {}


def _stage_line(stages: dict[str, float] | None) -> str:
    if not stages:
        return "未记录"
    return " / ".join(f"{name} {value}s" for name, value in stages.items())


def write_report(target: Path, profile: str, summary: dict[str, Any], records: list[dict[str, Any]],
                 split: str = "all", health: dict[str, Any] | None = None) -> None:
    lines = [f"# 产品行程评测 · {profile} · {split}", "", f"- 用例：{summary['cases']}",
             f"- 确定性检查全过：{summary['all_checks_passed']}/{summary['cases']}（平均通过率 {summary['hard_mean']}）",
             f"- 检查 micro/macro：{summary.get('checks_micro')}/{summary.get('checks_macro')}"
             f"（约束集 v{summary.get('constraint_set')}）",
             f"- rubric 均分：{summary['rubric_mean']}（0–1，10 条清单）",
             f"- 综合分均值：{summary['score_mean']}（0.6×硬检查 + 0.4×rubric − 编造扣分）",
             f"- 信号分均值：{summary['score_signal_mean']}（门槛检查不计分，失败直接封顶 0.2）",
             f"- 可交付：{summary['deliverable']}/{summary['cases']}（未判 {summary.get('unjudged', 0)}）",
             f"- 编造提示：{summary.get('fabrication_hint', 0)} 条（代码检测到未标“未核实”的具体数字，供仲裁）",
             f"- 平均耗时：{summary['latency_mean']}s",
             f"- 分段耗时：{_stage_line(summary.get('stage_latency_mean'))}",
             f"- 打分口径：{summary.get('score_version', 'v1')}（evaluation/scoring.py）",
             f"- 随机种子：{summary.get('seed')} / 裁判模型：{summary.get('judge_model')}"
             f"（后端 {summary.get('judge_backend', 'api')}，状态 {summary.get('judge_status', 'enabled')}）",
             f"- 分池：沙盒 {summary.get('pools', {}).get('sandbox', 0)} 条（全过 {summary.get('pool_pass', {}).get('sandbox')}）"
             f" / 联网 {summary.get('pools', {}).get('live', 0)} 条（全过 {summary.get('pool_pass', {}).get('live')}）",
             f"- 沙盒数据：{summary.get('sandbox_data', {}).get('tables') or '未加载'}"]
    if summary.get("data_quality"):
        totals = summary["data_quality"].get("totals", {})
        parts = [f"{name} {stat['rows']} 行（坐标 {stat['coords']:.0%}，营业时间 {stat['hours']:.0%}，价格 {stat['price']:.0%}）"
                 for name, stat in totals.items()]
        lines.append(f"- 数据质量：{'；'.join(parts) or '未加载'}")
        problems = summary.get("data_quality_problems") or []
        lines.append(f"- 数据质量门禁：{'未通过（' + '；'.join(problems) + '）' if problems else '通过'}")
    if summary.get("static_eval"):
        fingerprint = summary["static_eval"]
        lines.append(f"- 静态评测：开（POI={fingerprint.get('poi_provider')}，"
                     f"用例哈希 {fingerprint.get('cases_sha256')}，约束集 v{fingerprint.get('constraint_set')}）")
    if summary.get("static_coverage") is not None:
        lines.append(f"- 静态可判覆盖：{summary['static_coverage']:.0%}"
                     f"（快照缺字段 unknown {summary.get('static_unknown', 0)} 项次，不计入通过率分母）")
    if summary.get("pass_metrics"):
        metrics = summary["pass_metrics"]
        count = metrics["trials"]
        lines.append(f"- 多次采样：{count} trials，pass@1 {metrics['pass_at_1']} / "
                     f"pass@{count} {metrics['pass_at_k']} / pass^{count} {metrics['pass_hat_k']}"
                     f"（逐 trial {metrics['per_trial_pass']}）")
    lines += ["", "## 检查通过率", "", "| 检查 | 类别 | 判了 | 未知 | 通过率 |", "|---|---|---|---|---|"]
    lines += [f"| {name} | {summary.get('check_class', {}).get(name, 'static')} | "
              f"{summary.get('check_examined', {}).get(name, '-')} | "
              f"{summary.get('check_unknown', {}).get(name, 0)} | "
              f"{('—' if rate is None else f'{rate:.0%}')} |"
              for name, rate in summary["check_pass_rate"].items()]
    lines += ["", "## 逐条结果", "", "| 用例 | 状态 | 耗时 | 未通过检查 | rubric | 综合分 | 判定 |",
              "|---|---|---|---|---|---|---|"]
    for record in records:
        failed = ",".join(name for name, ok in record["checks"].items() if not ok) or "-"
        judge_info = record.get("judge") or {}
        rubric = judge_info.get("rubric")
        score = record.get("score")
        hard_ok = all(record["checks"].values()) if record["checks"] else False
        if not hard_ok:
            verdict = "待改进"
        elif rubric is None:
            verdict = "未判"
        elif judge_info.get("fabrication"):
            verdict = "待改进（编造）"
        else:
            verdict = "可交付"
        lines.append(f"| {record['id']} | {record.get('status') or record.get('error', '错误')[:20]} | "
                     f"{record['elapsed']}s | {failed} | {rubric} | {score} | {verdict} |")
    stage_failed: dict[str, list[str]] = {}
    stage_totals: dict[str, list[bool]] = {}
    error_counts: dict[tuple, int] = {}
    attributions: dict[str, int] = {}
    branch_rates: dict[str, list[float]] = {}
    for record in records:
        trajectory = record.get("trajectory") or {}
        for stage, info in (trajectory.get("stages") or {}).items():
            for check in info.get("checks") or []:
                if check["passed"] is None:
                    continue
                stage_totals.setdefault(stage, []).append(bool(check["passed"]))
                if not check["passed"]:
                    stage_failed.setdefault(stage, []).append(check["name"])
        for error in trajectory.get("errors") or []:
            key = (error["stage"], error["type"])
            error_counts[key] = error_counts.get(key, 0) + 1
        primary = (trajectory.get("attribution") or {}).get("primary")
        if primary and primary != "none":
            attributions[primary] = attributions.get(primary, 0) + 1
        for branch, info in (trajectory.get("branches") or {}).items():
            if info.get("rate") is not None:
                branch_rates.setdefault(branch, []).append(info["rate"])

    lines += ["", "## 分阶段", "", "| 阶段 | 分数 | 主要未通过项 |", "|---|---|---|"]
    for stage in ("intake", "planning", "retrieval", "coverage", "answer"):
        values = stage_totals.get(stage) or []
        score = round(sum(1 for value in values if value) / len(values), 3) if values else "unknown"
        failed = sorted(set(stage_failed.get(stage) or []))[:4]
        lines.append(f"| {stage} | {score} | {', '.join(failed) or '-'} |")

    lines += ["", "## 分支覆盖", "", "| 分支 | 平均覆盖率 |", "|---|---|"]
    for branch in ("poi", "weather", "hotel", "transport"):
        values = branch_rates.get(branch)
        lines.append(f"| {branch} | {round(sum(values) / len(values), 3) if values else 'skipped'} |")

    lines += ["", "## 归因", ""]
    if attributions:
        for source, count in sorted(attributions.items(), key=lambda item: -item[1]):
            lines.append(f"- {source}: {count}")
    else:
        lines.append("- 无失败样本")

    lines += ["", "## 错误分布", "", "| 阶段 | 类型 | 次数 |", "|---|---|---|"]
    for (stage, error_type), count in sorted(error_counts.items(), key=lambda item: -item[1])[:10]:
        lines.append(f"| {stage} | {error_type} | {count} |")

    health = health or evaluator_health(records)
    lines += ["", "## 裁判健康度", "",
              f"- 判定样本：{health['judged']}",
              f"- 截断：{health['truncated']}，解析失败：{health['parse_failed']}",
              f"- 双裁判平均分差：{health['mean_agreement']}",
              f"- 结论：{'可信' if health['reliable'] else '不可用（裁判问题，先修裁判）'}"]
    lines += ["", "## 裁判未通过的条目", ""]
    for record in records:
        judge_info = record.get("judge") or {}
        if judge_info.get("failed"):
            lines.append(f"- **{record['id']}**：未通过 {', '.join(judge_info['failed'])}")
        if judge_info.get("error"):
            lines.append(f"- **{record['id']}**：裁判失败 {judge_info['error']}")
    target.mkdir(parents=True, exist_ok=True)
    (target / "report.md").write_text("\n".join(lines) + "\n")
    (target / "records.json").write_text(json.dumps(
        [{key: value for key, value in record.items() if key != "raw"} for record in records],
        ensure_ascii=False, indent=2))


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--profile", default="api_only")
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--db", default="")
    parser.add_argument("--out", default="")
    parser.add_argument("--skip-judge", action="store_true")
    parser.add_argument("--split", default="all", choices=["all", "dev", "test", "holdout"])
    parser.add_argument("--judge2-model", default="", help="第二裁判模型，用于估计裁判一致性")
    parser.add_argument("--judge-model", default="", help="覆盖 JUDGE_MODEL_ID")
    parser.add_argument("--force-judge", action="store_true",
                        help="spec 关闭裁判时仍强制运行")
    parser.add_argument("--judge-backend", default="api", choices=["api", "local"],
                        help="裁判后端：api 用外部模型，local 用 LOCAL_MODEL_BASE_URL")
    parser.add_argument("--seed", type=int, default=0, help="随机种子，写入报告便于复现")
    parser.add_argument("--min-score", type=float, default=None, help="综合分低于该值时退出码 1")
    parser.add_argument("--cases", default="", help="用例文件，默认 evaluation/product_cases.json")
    parser.add_argument("--ids", default="", help="只跑指定用例，逗号分隔")
    parser.add_argument("--pool", default="", choices=["", "sandbox", "live", "unknown"],
                        help="只跑某个数据池：sandbox/live/unknown")
    parser.add_argument("--spec", default="", help="声明式评测配置（YAML），可用 --cases/--split 覆盖")
    parser.add_argument("--trials", type=int, default=1, help="同一批用例重复采样次数，>1 时报告 pass@k / pass^k")
    parser.add_argument("--min-pass-rate", type=float, default=None, help="确定性检查全过比例低于该值时退出码 1")
    parser.add_argument("--static", action="store_true",
                        help="静态评测：锁定沙盒快照、禁止外部检索、报告写数据指纹")
    parser.add_argument("--no-data-quality-gate", action="store_true",
                        help="静态评测时跳过快照数据质量门禁")
    parser.add_argument("--records-only", action="store_true",
                        help="只生成 records.jsonl，不跑裁判与报告")
    parser.add_argument("--from-records", default="",
                        help="从已有 records.jsonl 离线判分，不重新生成行程")
    parser.add_argument("--records-out", default="", help="records.jsonl 输出路径")
    parser.add_argument("--resume", default="", help="从已有 records.jsonl 续跑，跳过已完成用例")
    parser.add_argument("--retry-failed", action="store_true", help="配合 --resume，只重跑检查未全过的用例")
    parser.add_argument("--replay", default="", help="读取 triage.json，只重跑其中失败用例")
    parser.add_argument("--no-judge-cache", action="store_true", help="禁用裁判缓存")
    parser.add_argument("--registry", default="", help="运行登记文件，默认 results/registry/runs.jsonl")
    args = parser.parse_args()
    if args.records_only and args.from_records:
        raise SystemExit("--records-only 与 --from-records 不能同时使用")
    if args.resume and args.from_records:
        raise SystemExit("--resume 与 --from-records 不能同时使用")
    random.seed(args.seed)
    if args.static:
        os.environ["STATIC_EVAL"] = "1"
    try:
        static_eval.configure()
    except static_eval.StaticEvalError as error:
        raise SystemExit(str(error)) from error

    os.environ["MODEL_PROFILE"] = args.profile
    spec: dict = {}
    if args.spec:
        from evaluation.spec import load_spec, validate

        spec = load_spec(args.spec)
        problems = validate(spec)
        if problems:
            raise SystemExit("评测配置有误：" + "；".join(problems))
    spec_dataset = (spec.get("dataset") or {}) if spec else {}
    cases_path = Path(args.cases or spec_dataset.get("path") or "") if (args.cases or spec_dataset) else CASES_PATH
    split = args.split
    if split == "all" and spec_dataset.get("split"):
        split = str(spec_dataset["split"])
    cases = [c for c in json.loads(cases_path.read_text())
             if split == "all" or c.get("split") == split]
    if args.ids:
        wanted = {item.strip() for item in args.ids.split(",") if item.strip()}
        cases = [c for c in cases if c.get("id") in wanted]
    if args.limit:
        cases = cases[:args.limit]
    if args.replay:
        triage_report = json.loads(Path(args.replay).read_text(encoding="utf-8"))
        wanted = {entry.get("case_id") for entry in triage_report.get("entries") or []}
        cases = [case for case in cases if case.get("id") in wanted]
        if not cases:
            raise SystemExit("replay 里没有可跑的用例")
    sandbox_cities = sandbox_data.cities()
    for case in cases:
        cities = {sandbox_data.normalize_city(item) for item in case.get("cities") or []}
        if not cities or not sandbox_cities:
            case["pool"] = "unknown"
        else:
            case["pool"] = "sandbox" if cities <= sandbox_cities else "live"

    if args.static and args.pool and args.pool != "sandbox":
        raise SystemExit("静态评测只能跑 sandbox 池")
    pool = args.pool or ("sandbox" if args.static else "")
    if pool:
        cases = [case for case in cases if case.get("pool") == pool]
        if not cases:
            raise SystemExit(f"没有 pool={pool} 的用例")
    quality = data_quality.audit()
    quality_problems = data_quality.gate(quality, cases)
    if args.static and quality_problems and not args.no_data_quality_gate:
        raise SystemExit("静态数据质量门禁未通过：" + "；".join(quality_problems))
    trials = max(1, int(args.trials))
    judge_model, judge_disabled, judge_reason = judge_settings(args, spec)
    if args.skip_judge or (judge_disabled and not args.force_judge):
        client, judge_model = None, "skipped"
        judge_status = "disabled"
    else:
        args.judge_model = judge_model
        client, judge_model = judge_client_for(args)
        judge_status = "enabled"

    stamp = time.strftime("%Y%m%d-%H%M%S")
    target = Path(args.out or f"results/product_eval/{stamp}-{args.profile}")
    target.mkdir(parents=True, exist_ok=True)
    db_path = args.db or str(target / "run.db")
    records: list[dict[str, Any]] = []
    all_records: list[dict[str, Any]] = []
    per_case_trials: dict[str, list[bool]] = {case["id"]: [] for case in cases}
    parent_run_id = ""
    skip_done: set[tuple[str, int]] = set()
    if args.resume:
        loaded = eval_records.read_records(args.resume)
        kept: list[dict[str, Any]] = []
        for record in loaded:
            record.setdefault("trial", 0)
            record.setdefault("case", {"id": record.get("id")})
            record["pool"] = (record.get("case") or {}).get("pool", record.get("pool", "unknown"))
            ok = bool(record.get("checks")) and all(record["checks"].values())
            if args.retry_failed and not ok:
                continue
            kept.append(record)
        wanted_ids = {str(case["id"]) for case in cases}
        kept = [record for record in kept if str(record.get("id")) in wanted_ids]
        for record in kept:
            ok = bool(record.get("checks")) and all(record["checks"].values())
            per_case_trials.setdefault(str(record["id"]), []).append(ok)
            skip_done.add((str(record["id"]), int(record.get("trial") or 0)))
        all_records = list(kept)
        records = [record for record in kept if int(record.get("trial") or 0) == 0]
        if kept:
            trials = max(trials, max(int(record.get("trial") or 0) for record in kept) + 1)
        latest = registry.latest(args.registry or registry.DEFAULT_PATH)
        parent_run_id = str((latest or {}).get("run_id") or "")
        print(f"[resume] 载入 {len(loaded)} 条，保留 {len(kept)} 条，跳过 {len(skip_done)} 个 (case,trial)")
    if args.from_records:
        loaded = eval_records.read_records(args.from_records)
        if not loaded:
            raise SystemExit(f"records 为空：{args.from_records}")
        for record in loaded:
            record.setdefault("trial", 0)
            record.setdefault("case", {"id": record.get("id")})
            record["pool"] = (record.get("case") or {}).get("pool", record.get("pool", "unknown"))
            ok = bool(record.get("checks")) and all(record["checks"].values())
            per_case_trials.setdefault(str(record["id"]), []).append(ok)
            if int(record["trial"]) == 0:
                records.append(record)
        all_records = loaded
        trials = max(trials, max((int(record.get("trial") or 0) for record in loaded), default=0) + 1)
        for record in records:
            await grade_record(record, args, client, judge_model)
        latest = registry.latest(args.registry or registry.DEFAULT_PATH)
        parent_run_id = str((latest or {}).get("run_id") or "")
        print(f"[from-records] 载入 {len(loaded)} 条，其中首轮 {len(records)} 条")
    else:
        live_path = Path(args.records_out or (target / "records.jsonl"))
        for trial in range(trials):
            trial_db = db_path if trial == 0 else db_path.replace(".db", f"-t{trial}.db")
            Path(trial_db).unlink(missing_ok=True)
            if trial:
                random.seed(args.seed + trial)
            store = Store(trial_db)
            workflow = AgentWorkflow(store)
            for index, case in enumerate(cases, 1):
                if (case["id"], trial) in skip_done:
                    continue
                record = await run_case(workflow, store, case)
                record["trial"] = trial
                record["case"] = {key: case.get(key) for key in
                                  ("id", "query", "days", "cities", "expect", "difficulty", "tags")}
                record["case"]["pool"] = case.get("pool")
                per_case_trials[case["id"]].append(bool(record["checks"]) and all(record["checks"].values()))
                all_records.append(record)
                if trial == 0:
                    if not args.records_only:
                        await grade_record(record, args, client, judge_model)
                    records.append(record)
                eval_records.append_record(live_path, record)
                print(f"[trial {trial + 1}/{trials}] [{index}/{len(cases)}] {case['id']} status={record.get('status')} "
                      f"elapsed={record['elapsed']}s failed={[k for k, v in record['checks'].items() if not v]} "
                      f"rubric={(record.get('judge') or {}).get('rubric')} score={record.get('score')}")
        if args.records_only:
            records_path = Path(args.records_out or (target / "records.jsonl"))
            eval_records.write_records(records_path, all_records)
            entry = register_run("records", args, cases, cases_path, trials, target, records_path,
                                 judge_model=judge_model)
            print(f"records：{records_path}（{len(all_records)} 条）run_id={entry.get('run_id')}")
            return

    records_path = Path(args.from_records) if args.from_records else Path(target / "records.jsonl")
    if not args.from_records:
        deduped: dict[tuple[str, int], dict[str, Any]] = {}
        for record in all_records:
            key = (str(record.get("id")), int(record.get("trial") or 0))
            deduped[key] = record
        eval_records.write_records(records_path, list(deduped.values()))

    summary = summarize(records)
    summary["score_version"] = scoring.SCORE_VERSION
    summary["data_quality"] = data_quality.summary(quality)
    summary["data_quality_problems"] = quality_problems
    summary["seed"] = args.seed
    summary["judge_model"] = judge_model
    summary["judge_status"] = judge_status
    if judge_reason:
        summary["judge_reason"] = judge_reason
    summary["constraint_set"] = CONSTRAINT_SET.version
    summary["pools"] = {pool: sum(1 for record in records if record.get("pool") == pool)
                        for pool in ("sandbox", "live", "unknown")}
    summary["pool_pass"] = {
        pool: (round(sum(1 for record in records
                        if record.get("pool") == pool and all(record["checks"].values()))
                    / summary["pools"][pool], 3) if summary["pools"][pool] else None)
        for pool in ("sandbox", "live")}
    if trials > 1:
        summary["trials"] = trials
        summary["pass_metrics"] = pass_metrics(list(per_case_trials.values()))
    summary["sandbox_data"] = {
        "cities": sorted(sandbox_cities),
        "tables": {name: len(sandbox_data._table(name)) for name in sandbox_data._TABLES},
        "version": sandbox_data.version(),
    } if sandbox_cities else {}
    if args.static:
        summary["static_eval"] = static_eval.fingerprint(cases_path)
    health = evaluator_health(records)
    summary["evaluator"] = health
    summary["judge_backend"] = args.judge_backend
    write_report(target, args.profile, summary, records, args.split, health)
    pools = {record.get("pool") for record in records}
    layer = "sandbox" if pools == {"sandbox"} else "single_turn"
    per_case = [
        [CheckRecord(id=name, ok=value, layer=layer) for name, value in record["checks"].items()]
        for record in records
    ]
    scores = [float(record["score"]) for record in records if record.get("score") is not None]
    judge_ran = summary["score_mean"] is not None
    report = SuiteReport(
        suite=layer,
        main_metric="score_mean" if judge_ran else "checks_macro",
        main_value=summary["score_mean"] if judge_ran else summary["checks_macro"],
        cases=len(records),
        dataset_version=dataset_version(cases_path),
        evaluator_version=f"constraints-{CONSTRAINT_SET.version}",
        checks=[item for group in per_case for item in group],
        metrics={
            **summarize_metrics(per_case, scores),
            "score_mean": summary["score_mean"],
            "score_signal_mean": summary["score_signal_mean"],
            "signal_hard_mean": summary["signal_hard_mean"],
            "gates_passed": summary["gates_passed"],
            "rubric_mean": summary["rubric_mean"],
            "deliverable": summary["deliverable"],
            "latency_mean": summary["latency_mean"],
            "pass_metrics": summary.get("pass_metrics"),
        },
        labels={
            "comparable": False,
            "main_metric_note": "0.6×硬检查 + 0.4×rubric − 0.2×编造",
            "split": split,
            "profile": args.profile,
            "pool": layer,
            "static": bool(args.static),
            "static_fingerprint": summary.get("static_eval"),
            "judge_backend": args.judge_backend,
        },
        health=health,
    )
    report.write(target / "report.json")
    entry = register_run(
        "grade", args, cases, cases_path, trials, target, records_path,
        summary={key: summary.get(key) for key in
                 ("cases", "all_checks_passed", "deliverable", "rubric_mean", "score_mean", "score_signal_mean")},
        judge_model=judge_model, parent_run_id=parent_run_id)
    print(f"运行登记：{entry.get('run_id')}（{args.registry or registry.DEFAULT_PATH}）")
    print(f"统一报告：suite={report.suite} main={report.main_metric} {report.main_value} "
          f"dataset={report.dataset_version} checks={len(report.checks)}")
    print(json.dumps(summary, ensure_ascii=False))
    print(f"报告：{target/'report.md'}")
    if summary.get("pass_metrics"):
        metrics = summary["pass_metrics"]
        print(f"多次采样 {metrics['trials']} trials：pass@1 {metrics['pass_at_1']} / "
              f"pass@{metrics['trials']} {metrics['pass_at_k']} / pass^{metrics['trials']} {metrics['pass_hat_k']}"
              f"（逐 trial {metrics['per_trial_pass']}）")
    min_pass_rate = args.min_pass_rate
    if min_pass_rate is None and spec:
        min_pass_rate = (spec.get("thresholds") or {}).get("pass_rate_min")
    if min_pass_rate is not None:
        if summary.get("pass_metrics"):
            rate = summary["pass_metrics"]["pass_hat_k"]
        else:
            rate = summary["all_checks_passed"] / max(1, summary["cases"])
        if rate < float(min_pass_rate):
            print(f"确定性检查全过 {rate:.3f} 低于阈值 {min_pass_rate}")
            raise SystemExit(1)
    min_score = args.min_score
    if min_score is None and spec:
        min_score = (spec.get("thresholds") or {}).get("score_min")
    if min_score is not None and summary["score_mean"] is not None and float(summary["score_mean"]) < float(min_score):
        print(f"综合分 {summary['score_mean']} 低于阈值 {min_score}")
        raise SystemExit(1)


if __name__ == "__main__":
    asyncio.run(main())

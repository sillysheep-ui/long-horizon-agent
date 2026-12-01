"""L3 评测基础设施：口径集中、records 重放、run registry。"""

import argparse
import asyncio
import json
import sys

from evaluation import eval_records, product_checks, registry, scoring
from evaluation.product_eval import grade_record


def _record(case_id: str = "case-1", trial: int = 0) -> dict:
    case = {"id": case_id, "query": "去杭州玩一天", "days": 1, "cities": ["杭州"],
            "expect": "complete", "pool": "unknown", "difficulty": "easy"}
    raw = {"status": "complete", "days": [], "evidence": [], "constraints": {}}
    return {"id": case_id, "trial": trial, "case": case, "raw": raw, "elapsed": 0.1,
            "checks": {}, "pool": "unknown"}


def test_scoring_is_single_source(tmp_path):
    assert product_checks.SCORE_VERSION == scoring.SCORE_VERSION
    assert product_checks.combined_score is scoring.combined_score
    assert product_checks.combined_score_v2 is scoring.combined_score_v2
    assert scoring.combined_score({"a": True, "b": False}, 0.5) == 0.5


def test_records_roundtrip_and_groups(tmp_path):
    path = tmp_path / "records.jsonl"
    records = [_record(trial=0), _record(trial=1), _record("case-2")]
    eval_records.write_records(path, records)
    loaded = eval_records.read_records(path)
    assert len(loaded) == 3
    assert all(item["record_version"] == eval_records.RECORD_VERSION for item in loaded)
    groups = eval_records.trial_groups(loaded)
    assert [item["trial"] for item in groups["case-1"]] == [0, 1]


def test_dataset_sha_changes_with_content(tmp_path):
    first = tmp_path / "a.json"
    first.write_text("[]")
    second = tmp_path / "b.json"
    second.write_text("[1]")
    assert eval_records.dataset_sha(first) != eval_records.dataset_sha(second)


def test_registry_append_and_latest(tmp_path):
    path = tmp_path / "runs.jsonl"
    first = registry.append(path, {"kind": "records", "cases": 2})
    second = registry.append(path, {"kind": "grade", "cases": 2})
    assert first["run_id"] != second["run_id"]
    assert registry.latest(path)["run_id"] == second["run_id"]
    assert registry.latest(path, kind="records")["run_id"] == first["run_id"]


def test_grade_record_recomputes_checks_from_raw():
    record = _record()
    args = argparse.Namespace(skip_judge=True, judge2_model="")
    graded = asyncio.run(grade_record(record, args, None, "fake"))
    assert graded["checks"]
    assert "complete" in graded["checks"]
    assert graded["score"] is None  # 没跑裁判时不算综合分


def test_grade_from_records_cli(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test")
    records_path = tmp_path / "records.jsonl"
    eval_records.write_records(records_path, [_record()])
    cases_path = tmp_path / "cases.json"
    cases_path.write_text(json.dumps([{"id": "case-1", "split": "test", "query": "去杭州",
                                      "days": 1, "cities": ["杭州"], "expect": "complete"}]))
    out = tmp_path / "out"
    runs = tmp_path / "runs.jsonl"
    argv = ["product_eval", "--from-records", str(records_path), "--cases", str(cases_path),
            "--split", "all", "--skip-judge", "--out", str(out), "--registry", str(runs)]
    monkeypatch.setattr(sys, "argv", argv)
    import evaluation.product_eval as product_eval

    asyncio.run(product_eval.main())
    summary = json.loads((out / "report.json").read_text())
    assert summary["cases"] == 1
    assert summary["labels"]["static"] is False
    assert registry.latest(runs)["kind"] == "grade"
    assert (out / "report.md").exists()


def test_judge_settings_spec_disabled():
    from evaluation.product_eval import judge_settings

    args = argparse.Namespace(judge_model="")
    spec = {"judge": {"model": "deepseek-v4-flash", "status": "disabled",
                      "reason": "回归只卡硬检查"}}
    model, disabled, reason = judge_settings(args, spec)
    assert model == "deepseek-v4-flash"
    assert disabled is True
    assert "硬检查" in reason


def test_judge_settings_cli_overrides_spec():
    from evaluation.product_eval import judge_settings

    args = argparse.Namespace(judge_model="deepseek-chat")
    spec = {"judge": {"model": "deepseek-v4-flash", "status": "implemented"}}
    model, disabled, _ = judge_settings(args, spec)
    assert model == "deepseek-chat"
    assert disabled is False


def test_judge_settings_spec_model_beats_env(monkeypatch):
    from evaluation.product_eval import judge_settings

    monkeypatch.setenv("JUDGE_MODEL_ID", "env-model")
    args = argparse.Namespace(judge_model="")
    model, _, _ = judge_settings(args, {"judge": {"model": "spec-model"}})
    assert model == "spec-model"


def test_disabled_judge_does_not_call_model(tmp_path):
    """spec 关裁判时 client 为 None，判分不能抛错、也不能写 judge 失败。"""
    args = argparse.Namespace(skip_judge=False, judge2_model="", trials=1)
    record = _record()
    raw = {"status": "complete", "days": [], "evidence": [], "constraints": {}}
    record["raw"] = raw
    out = asyncio.run(grade_record(record, args, None, "skipped"))
    assert out.get("judge") is None or "error" not in (out.get("judge") or {})

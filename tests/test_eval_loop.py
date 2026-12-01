"""评测闭环：续跑、分诊、badcase 台账。"""

import json
from types import SimpleNamespace

from evaluation import badcases, triage
from evaluation.eval_records import append_record, read_records


def _record(case_id="c1", checks=None, cost=None, dropped=0, fabrication=False):
    activity = {"title": "某景点", "start": "10:00", "duration": "2 小时",
                "cost": cost or "未核实", "evidence_id": "d1-p1"}
    return {
        "id": case_id,
        "case": {"id": case_id, "query": "测试"},
        "status": "complete",
        "checks": checks or {"complete": True},
        "raw": {
            "status": "complete",
            "days": [{"day": 1, "activities": [activity], "meals": []}],
            "evidence": [{"id": "d1-p1", "status": "ok", "items": [{"name": "某景点"}]}],
            "trace": {"children": [{"name": "answer", "attributes": {"dropped": dropped}}]},
            "plan_rules": {"codes": []},
        },
        "judge": {"fabrication": fabrication, "rubric": 1.0 if not fabrication else 0.5},
    }


def test_append_record_keeps_finished_rows(tmp_path):
    path = tmp_path / "records.jsonl"
    append_record(path, _record("a"))
    append_record(path, _record("b"))
    rows = read_records(path)
    assert [row["id"] for row in rows] == ["a", "b"]
    assert rows[0]["record_version"] == 1


def test_triage_marked_price_is_checker_issue():
    record = _record("dali", checks={"no_fabricated_cost": False}, cost="电瓶车约 20 元（参考，未核实）")
    finding = SimpleNamespace(actual="第1天「某景点」电瓶车约 20 元（参考，未核实）", detail="价格没有来源")
    cause, location, extra = triage.classify(record, "no_fabricated_cost", finding, set())
    assert cause == "checker_ignores_marker"
    assert "20 元" in location


def test_triage_cleaning_drop_and_duplicate_and_web_title():
    dropped = _record("dropped", checks={"density": False}, dropped=1)
    assert triage.classify(dropped, "density", None, set())[0] == "cleaned_dropped"

    overlap = _record("dup", checks={"no_overlap": False})
    finding = SimpleNamespace(
        actual="第1天 广州点都德（至 10:00）与 点都德早茶（09:00）重叠", detail="时间重叠")
    assert triage.classify(overlap, "no_overlap", finding, set())[0] == "duplicate_place"

    title = _record("title", checks={"title_clean": False})
    finding = SimpleNamespace(actual="三亚湾椰梦长廊需要买门票吗", detail="")
    assert triage.classify(title, "title_clean", finding, set())[0] == "web_title"


def test_triage_marks_judge_only_failure():
    record = _record("judge", checks={"complete": True}, fabrication=True)
    report = triage.analyze([record], set())
    assert report["entries"][0]["items"][0]["cause"] == "judge"


def test_badcase_add_close(tmp_path):
    path = tmp_path / "badcases.json"
    entry = badcases.add(path, case_id="dali-3d", check="no_fabricated_cost",
                         cause="checker_ignores_marker", action="修判定器")
    assert entry["status"] == "open" and entry["id"].startswith("bc-")
    closed = badcases.close(path, entry["id"], commit="abc123", verify_run="run-1")
    assert closed["status"] == "fixed" and closed["fix_commit"] == "abc123"
    assert badcases.summary(path)["by_status"] == {"fixed": 1}
    assert json.loads(path.read_text())["cases"][0]["id"] == entry["id"]


def test_compare_reads_jsonl(tmp_path):
    from evaluation.compare import load_records
    path = tmp_path / "records.jsonl"
    path.write_text('{"id": "a", "checks": {"complete": true}}\n{"id": "b", "checks": {}}\n')
    rows = load_records(path)
    assert [row["id"] for row in rows] == ["a", "b"]

from evaluation.product_checks import summarize
from evaluation.scoring import SCORE_VERSION, is_deliverable


def test_score_version_is_v3():
    assert SCORE_VERSION == "v3"


def test_low_rubric_is_still_deliverable():
    record = {"checks": {"complete": True}, "judge": {"rubric": 0.2, "fabrication": False}}
    assert is_deliverable(record) is True


def test_hard_check_failure_blocks_delivery():
    record = {"checks": {"complete": False}, "judge": {"rubric": 1.0, "fabrication": False}}
    assert is_deliverable(record) is False


def test_no_judge_is_unjudged():
    assert is_deliverable({"checks": {"complete": True}, "judge": {}}) is None
    assert is_deliverable({"checks": {"complete": True}}) is None


def test_fabrication_blocks_delivery():
    record = {"checks": {"complete": True}, "judge": {"rubric": 1.0, "fabrication": True}}
    assert is_deliverable(record) is False


def test_summarize_counts_unjudged_and_hints():
    records = [
        {"checks": {"complete": True}, "judge": {"rubric": 0.9}, "score": 0.9, "elapsed": 1},
        {"checks": {"complete": True}, "judge": {}, "score": None, "elapsed": 2,
         "fabrication_hint": ["60 元"]},
    ]
    summary = summarize(records)
    assert summary["deliverable"] == 1
    assert summary["unjudged"] == 1
    assert summary["fabrication_hint"] == 1


def test_empty_checks_are_not_counted_as_passed():
    summary = summarize([{"checks": {}, "judge": {}, "elapsed": 1}])
    assert summary["all_checks_passed"] == 0
    assert summary["deliverable"] == 0

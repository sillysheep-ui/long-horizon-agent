import csv
from pathlib import Path

LABELS = Path(__file__).resolve().parents[1] / "evaluation" / "calibration_proxy_labels.csv"


def test_proxy_labels_are_marked_and_complete():
    rows = list(csv.DictReader(LABELS.open()))
    assert len(rows) == 50
    assert len({row["id"] for row in rows}) == 50
    assert all(row["annotator"] == "proxy:deepseek-chat" for row in rows)
    assert all(0.0 <= float(row["proxy_rubric"]) <= 1.0 for row in rows)
    assert all(row["proxy_fabrication"] in {"True", "False"} for row in rows)

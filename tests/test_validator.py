from product.plan_rules import validate_plan
from product.validator import validate_runtime


def _case():
    evidence = [{"id": "d1-p1", "items": [
        {"name": "灵隐寺", "opentime": "06:30", "endtime": "17:45",
         "coordinates": "120.10,30.24"}]}]
    days = [{"day": 1, "city": "杭州", "activities": [
        {"title": "灵隐寺", "start": "10:00", "duration": "2 小时"}]}]
    return days, evidence


def test_runtime_entry_matches_plan_rules():
    days, evidence = _case()
    assert validate_runtime(days, evidence, {"days": 1}) == validate_plan(days, evidence, {"days": 1})


def test_runtime_entry_reports_early_start():
    days, evidence = _case()
    days[0]["activities"][0]["start"] = "08:00"
    codes = [issue["code"] for issue in validate_runtime(days, evidence, {"days": 1})]
    assert "too_early" in codes

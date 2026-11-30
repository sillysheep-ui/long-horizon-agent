from evaluation.fabrication_rules import itinerary_claims, unmarked_claims


def test_unmarked_price_is_flagged():
    assert unmarked_claims("门票 140 元，含珍宝馆")


def test_unmarked_hours_are_flagged():
    assert unmarked_claims("开放时间 09:00-17:00，周一闭馆")


def test_unmarked_train_schedule_is_flagged():
    assert unmarked_claims("乘 G1234 次列车 08:00 出发")


def test_labeled_price_passes():
    assert not unmarked_claims("门票约 140 元（未核实）")


def test_descriptive_numbers_pass():
    assert not unmarked_claims("步行 1.2 公里，建于明代，3 个展厅")


def test_itinerary_claims_walks_activities_and_meals():
    result = {"days": [{"day": 1, "activities": [
        {"title": "故宫", "description": "门票 60 元"},
        {"title": "景山", "description": "门票 2 元（未核实）"},
    ], "meals": [{"title": "烤鸭", "cost": "人均 150 元"}]}]}
    claims = itinerary_claims(result)
    assert "60 元" in " ".join(claims)
    assert "150 元" in " ".join(claims)
    assert all("2 元" not in claim for claim in claims)

from product.postprocess import attach_item_ids


def test_attach_item_ids_are_unique_and_stable():
    evidence = [
        {"id": "d1-p1", "items": [{"name": "A"}, {"name": "B"}]},
        {"id": "d2-p1", "items": [{"name": "C", "item_id": "custom"}]},
    ]
    attach_item_ids(evidence)
    assert [item["item_id"] for item in evidence[0]["items"]] == ["d1-p1#0", "d1-p1#1"]
    assert evidence[1]["items"][0]["item_id"] == "custom"


def test_attach_item_ids_is_idempotent():
    evidence = [{"id": "d1-p1", "items": [{"name": "A"}]}]
    attach_item_ids(evidence)
    attach_item_ids(evidence)
    assert evidence[0]["items"][0]["item_id"] == "d1-p1#0"

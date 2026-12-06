from pipeline.invest.sample_prices import build, price

CFG = {"spread": 0.45, "jitter": 0.08, "commercial_ratio_floor": 1.1,
       "cities": {"x": {"residential": 10000, "commercial": 15000}}}


def test_price_is_deterministic_and_commercial_not_below_floor():
    base = CFG["cities"]["x"]
    assert price("abc", 80, base, CFG) == price("abc", 80, base, CFG)
    res, com = price("abc", 0, {"residential": 10000, "commercial": 1000}, CFG)
    assert com >= res * 1.1 - 50


def test_higher_score_costs_more_on_average():
    base = CFG["cities"]["x"]
    lo = sum(price(f"c{i}", 10, base, CFG)[0] for i in range(50))
    hi = sum(price(f"c{i}", 90, base, CFG)[0] for i in range(50))
    assert hi > lo


def test_build_is_labelled_simulated_and_skips_unscored_cells():
    areas = {"features": [{"properties": {"id": "a", "sc": {"balanced": 70}}},
                          {"properties": {"id": "b", "sc": {"balanced": None}}}]}
    doc = build("x", CFG, areas, "2026-01-01T00:00:00Z")
    assert doc["simulated"] is True and doc["confidence"] == 0
    assert list(doc["cells"]) == ["a"]

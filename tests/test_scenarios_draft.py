"""Draft farms and scenarios are well formed and consistent."""

import csv
import json
from pathlib import Path

HERE = Path(__file__).resolve().parents[1] / "evaluation"
EXCLUDED_STATES = {"IN", "ND", "IL"}            # development sites
KINDS = {"complete": "design", "missing_info": "ask", "no_target": "tradeoff", "conflict": "conflict"}


def load():
    with open(HERE / "farms_draft.csv", newline="") as f:
        farms = {r["farm_id"]: r for r in csv.DictReader(f)}
    with open(HERE / "scenarios_draft.jsonl") as f:
        scenarios = [json.loads(line) for line in f if line.strip()]
    return farms, scenarios


def test_farms_spread_and_exclude_dev_sites():
    farms, _ = load()
    assert len(farms) == 20 and len({f["state"] for f in farms.values()}) == 20
    assert not EXCLUDED_STATES & {f["state"] for f in farms.values()}
    lats = [float(f["lat"]) for f in farms.values()]
    assert max(lats) - min(lats) > 12
    assert all(f["sowing_date"].startswith("2023-") for f in farms.values())


def test_one_scenario_per_farm_with_consistent_answer_key():
    farms, scenarios = load()
    assert sorted(s["farm_id"] for s in scenarios) == sorted(farms)
    for s in scenarios:
        k = s["answer_key"]
        assert k["expected"] == KINDS[s["kind"]]
        assert k["machinery"] in ("under", "between", None)
        if k["expected"] == "ask":
            assert k["ask_for"]
        if k["expected"] == "tradeoff":
            assert k["crop_target"] is None
        if k["expected"] == "conflict":
            assert k["crop_target"] and k["energy_goal_mwh_yr"] and k["field_area_ha"]
        if k["machinery"] == "between" and "min_lane_width_m" not in k["ask_for"]:
            assert k["min_lane_width_m"]
        if k["min_clearance_m"] is not None:
            assert k["machinery"] == "under"

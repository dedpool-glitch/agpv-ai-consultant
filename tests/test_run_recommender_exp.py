"""Experiment runner with fake simulator and fake recommenders (no MATLAB, no LLM)."""

import json

from evaluation import run_recommender_exp as exp

FARM = {"farm_id": "fargo", "lat": 46.9, "lon": -96.8, "sowing_date": "2023-05-01"}


def fake_simulate(farm, design):
    p, h = design["pitch"], 4.8
    k = 5.1 if design["array_config"] == "fixed" else 6.2
    e = 18800 if design["array_config"] == "fixed" else 20500
    yearly = e / 10.0   # energy/ha = yearly*10/pitch = e/pitch
    return {"pvmaps_input": {"module": {"height": h, "stc_eff": {"direct": 21.8}},
                             "array": {"pitch": p}},
            "pv": {"yearly_yield": yearly, "yield_unit": "kwh/m"},
            "crop": {"mean_grain_yield_t_ha": 10 * (1 - k / p), "open_sky_grain_yield_t_ha": 10.0},
            "cached": False}


def test_random_design_is_valid_and_reproducible():
    a, b = exp.random_design(7), exp.random_design(7)
    assert a == b
    assert a["array_elevation"] > 2.4 and a["pitch"] >= 7.2
    assert a["albedo"] == exp.SITE_FIXED["albedo"] and a["gs_height"] == 0.0


def test_search_only_row():
    row = exp.run_setup("search_only", FARM, 0, simulate_fn=fake_simulate)
    assert not row["errors"], row
    assert row["passes"] and row["design"]["array_config"] == "fixed"
    assert abs(row["metrics"]["crop_ratio"] - 0.70) < 0.02


def test_llm_setup_fixes_site_params_and_keeps_llm_values():
    def fake_recommend(api_key, request):
        assert request.mode == "current" and request.use_rag is True
        return {"params": {"panel_model": "default values", "array_config": "fixed", "tilt": 30,
                           "azimuth": 180, "albedo": 0.4, "pitch": 20, "gs_height": 0.5,
                           "array_elevation": 3},
                "reasons": {"pitch": "x"}, "errors": [], "gen_seconds": 1.0}
    row = exp.run_setup("llm_rag", FARM, 0, simulate_fn=fake_simulate, recommend_fn=fake_recommend)
    assert row["design"]["albedo"] == exp.SITE_FIXED["albedo"]
    assert row["design"]["gs_height"] == 0.0
    assert row["llm_params"]["albedo"] == 0.4
    assert row["passes"]


def test_failed_llm_output_is_recorded_not_raised():
    row = exp.run_setup("llm_only", FARM, 0, simulate_fn=fake_simulate,
                        recommend_fn=lambda k, r: {"params": None, "errors": ["bad azimuth"]})
    assert row["passes"] is False and row["design"] is None
    assert row["errors"] == ["bad azimuth"]
    json.dumps(row)

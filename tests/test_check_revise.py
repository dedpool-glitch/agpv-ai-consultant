"""Tests for the check-and-revise loop (fake simulator, fake LLM)."""

import json

from llm import check_revise as cr
from llm import recommender_api as api

GOOD = {
    "pvmaps_inputs": {"panel_model": "default values", "array_config": "fixed",
                      "tilt": 30, "azimuth": 180, "albedo": 0.25, "pitch": 14.5,
                      "gs_height": 0.0, "array_elevation": 3.0},
    "justifications": {"pitch": "balance"}, "citations": {"pitch": ["R2"]},
    "assumptions": [],
}


def test_instruction_depends_on_margin():
    assert "FAILED" in cr.instruction_for(0.65, 0.7, rounds_left=2)
    assert "more energy" in cr.instruction_for(0.85, 0.7, rounds_left=2)
    assert cr.instruction_for(0.72, 0.7, rounds_left=2) is None   # narrow pass: stop
    assert cr.instruction_for(0.85, 0.7, rounds_left=0) is None


def test_best_design_prefers_energy_among_passing():
    history = [{"metrics": {"crop_ratio": 0.9, "energy_mwh_ha": 700}},
               {"metrics": {"crop_ratio": 0.75, "energy_mwh_ha": 900}},
               {"metrics": {"crop_ratio": 0.6, "energy_mwh_ha": 1300}}]
    best, passed = cr.best_design(history, 0.7)
    assert passed and best["metrics"]["energy_mwh_ha"] == 900


def test_best_design_when_nothing_passes():
    history = [{"metrics": {"crop_ratio": 0.5, "energy_mwh_ha": 1}},
               {"metrics": {"crop_ratio": 0.6, "energy_mwh_ha": 1}}]
    best, passed = cr.best_design(history, 0.7)
    assert not passed and best["metrics"]["crop_ratio"] == 0.6


class FakeLLM:
    """assess -> recommend pitch 14.5 -> (feedback) revise to pitch 20."""
    def __init__(self):
        self.calls = []

    def __call__(self, messages):
        self.calls.append([dict(m) for m in messages])   # snapshot: the list grows later
        if len(self.calls) == 1:
            return json.dumps({"search_queries": [], "deciding_constraint": "crop light"})
        rec = json.loads(json.dumps(GOOD))
        if len(self.calls) >= 3:
            rec["pvmaps_inputs"]["pitch"] = 20.0
        return json.dumps(rec)


def fake_simulate(pvmaps_input):
    return {"pvmaps_input": pvmaps_input, "pv": {"pitch": pvmaps_input["array"]["pitch"]},
            "crop": None, "seconds": 0.0, "cached": False}


def fake_metrics(pvmaps_input, pv, crop):
    pitch = pv["pitch"]
    return {"crop_ratio": min(1.0, pitch / 26), "energy_mwh_ha": 20000 / pitch,
            "gcr": 4.8 / pitch, "specific_yield_kwh_kwp": 1500.0}


def test_failing_design_is_revised_until_it_passes():
    llm = FakeLLM()
    request = api.RecommendationRequest(latitude=46.9, longitude=-96.8, crop="maize",
                                        sowing_date="2023-05-01", mode="consultant")
    out = api.recommend_with_check("k", request, fake_simulate, fake_metrics, threshold=0.7,
                                   max_rounds=3, retrieve_fn=lambda q: [], llm_fn=llm)
    check = out["check"]
    pitches = [h["params"]["pitch"] for h in check["history"]]
    # 14.5/26 = 0.56 fails -> revise to 20 (0.77 passes with margin) -> asked for
    # more energy -> proposes 20 again -> repeat detected, loop stops
    assert pitches == [14.5, 20.0]
    assert check["passed"] and check["best"]["params"]["pitch"] == 20.0
    assert "FAILED" in llm.calls[2][-1]["content"]  # feedback reached the LLM
    assert "_messages" not in out and "_llm_fn" not in out

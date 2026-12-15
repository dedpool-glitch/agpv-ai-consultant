"""Design search with a fake simulator: crop_ratio = 1 - k/pitch, energy = e/pitch."""

import pytest

from services import design_search as ds

K = {("fixed", 180.0): 5.1, ("fixed", 90.0): 6.0, ("tracking", 180.0): 6.5, ("tracking", 90.0): 7.0}
E = {("fixed", 180.0): 18900, ("fixed", 90.0): 17000, ("tracking", 180.0): 23000, ("tracking", 90.0): 22000}


def fake(params):
    key = (params["array_config"], params["azimuth"])
    p = params["pitch"]
    return {"crop_ratio": 1 - K[key] / p, "energy_mwh_ha": E[key] / p, "gcr": 4.8 / p}


def test_default_types_follow_orientation_rules():
    types = ds.design_types()
    assert {(t["array_config"], t["azimuth"]) for t in types} == {("fixed", 180.0), ("tracking", 90.0)}
    assert len(ds.design_types(extra_orientations=True)) == 4


def test_finds_narrowest_passing_pitch_in_few_runs():
    out = ds.search_designs(fake, threshold=0.7, types=ds.design_types(extra_orientations=True))
    for t in out["per_type"]:
        key = (t["type"]["array_config"], t["type"]["azimuth"])
        exact = K[key] / 0.3
        assert t["best"]["crop_ratio"] >= 0.7
        assert t["best"]["params"]["pitch"] <= exact + ds.PITCH_STEP_M
        assert len(t["runs"]) <= 3
    # best overall = highest energy at each type's own best pitch
    assert out["passed"]
    expected = max(out["per_type"], key=lambda t: t["best"]["energy_mwh_ha"])["best"]
    assert out["best"] is expected
    assert (out["best"]["params"]["array_config"], out["best"]["params"]["azimuth"]) == ("fixed", 180.0)


def test_code_fixes_site_and_ground_params():
    out = ds.search_designs(fake, threshold=0.7, array_elevation=3.5)
    for r in out["runs"]:
        assert r["params"]["albedo"] == ds.DEFAULT_ALBEDO
        assert r["params"]["gs_height"] == 0.0
        assert r["params"]["array_elevation"] == 3.5


def test_threshold_is_an_input():
    strict = ds.search_designs(fake, threshold=0.8)
    loose = ds.search_designs(fake, threshold=0.6)
    assert strict["best"]["crop_ratio"] >= 0.8
    assert strict["best"]["params"]["pitch"] > loose["best"]["params"]["pitch"]


def test_no_threshold_returns_tradeoff_set():
    out = ds.search_designs(fake, threshold=None)
    assert out["best"] is None and out["passed"] is None
    front = out["pareto"]
    assert front
    for r in front:   # nothing in the front is beaten on both axes
        assert not any(o["crop_ratio"] > r["crop_ratio"] and o["energy_mwh_ha"] > r["energy_mwh_ha"]
                       for o in out["runs"])


def test_bent_curve_still_brackets():
    def bent(params):   # crop ratio rises with pitch but not as 1 - k/p
        p = params["pitch"]
        cr = min(1.0, 0.02 * p + 0.25)
        return {"crop_ratio": cr, "energy_mwh_ha": 20000 / p}
    out = ds.search_designs(bent, threshold=0.7, types=[{"array_config": "fixed",
                            "azimuth": 180.0, "tilt": 30.0}], max_sims_per_type=6)
    assert out["passed"]
    assert out["best"]["params"]["pitch"] <= 23.0 + 1.0   # exact answer 22.5 m


def test_unreachable_threshold_reports_failure():
    out = ds.search_designs(fake, threshold=0.95)
    assert out["passed"] is False
    assert out["best"]["crop_ratio"] == max(r["crop_ratio"] for r in out["runs"])


def test_rejects_too_low_elevation():
    with pytest.raises(ValueError):
        ds.search_designs(fake, array_elevation=2.0)


def test_lowest_edge_geometry():
    assert ds.lowest_edge_m("fixed", 30.0, 3.0) == pytest.approx(1.8)
    assert ds.lowest_edge_m("tracking", 0.0, 3.0) is None
    assert ds.lowest_edge_m("tracking", 0.0, 3.0, tracker_max_angle_deg=60) == pytest.approx(3 - 2.4 * 0.8660254)


def test_clearance_skips_types_before_simulating():
    calls = []
    def counting(params):
        calls.append(params["array_config"])
        return fake(params)
    out = ds.search_designs(counting, threshold=0.7, min_clearance_m=2.0)   # fixed edge 1.8 m
    assert [s["type"]["array_config"] for s in out["skipped"]] == ["fixed"]
    assert "fixed" not in calls
    assert out["best"]["params"]["array_config"] == "tracking"

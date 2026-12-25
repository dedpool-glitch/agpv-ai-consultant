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
        assert len(t["runs"]) <= 4   # 2 bracket ends + at most 2 more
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
    out = ds.search_designs(counting, threshold=0.7, array_elevation=3.0,
                            min_clearance_m=2.0)   # fixed elevation: fixed edge 1.8 m
    assert [s["type"]["array_config"] for s in out["skipped"]] == ["fixed"]
    assert "fixed" not in calls
    assert out["best"]["params"]["array_config"] == "tracking"


def test_bracket_ends_decide_easy_cases_without_search():
    calls = []
    def counting(params):
        calls.append(params["pitch"])
        return fake(params)
    out = ds.search_designs(counting, threshold=0.95,
                            types=[{"array_config": "fixed", "azimuth": 180.0, "tilt": 30.0}])
    assert out["passed"] is False
    assert sorted(calls) == [ds._round_up(ds.MIN_GCR_PITCH_FACTOR * 4.8), ds.MAX_PITCH_M]


def test_respects_simulation_budget():
    out = ds.search_designs(fake, threshold=0.7, max_sims_per_type=2, tolerance=0.0)
    for t in out["per_type"]:
        assert len(t["runs"]) <= 2


def test_tilt_candidates_start_at_latitude_and_stay_in_range():
    assert ds.start_tilt_deg(46.9) == 46.9
    assert ds.start_tilt_deg(-33.9) == 33.9            # southern hemisphere: same magnitude
    assert ds.tilt_candidates(46.9) == (27.0, 37.0, 47.0)
    assert ds.tilt_candidates(10.0) == (0.0, 10.0)   # clipped at 0, duplicates merged
    assert max(ds.tilt_candidates(70.0)) == ds.MAX_FIXED_TILT_DEG


def test_latitude_sets_the_fixed_tilts_searched():
    out = ds.search_designs(fake, threshold=0.7, latitude=40.47)
    fixed = sorted({r["params"]["tilt"] for r in out["runs"] if r["params"]["array_config"] == "fixed"})
    assert fixed == list(ds.tilt_candidates(40.47))
    assert ds.design_types()[0]["tilt"] == ds.FALLBACK_FIXED_TILT_DEG   # no latitude: placeholder


def test_clearance_floor_and_defaults():
    assert ds.clearance_m("fixed") == 2.44 and ds.clearance_m("tracking") == 3.05   # Massachusetts
    assert ds.clearance_m("fixed", 1.5) == ds.MIN_CLEARANCE_FLOOR_M                 # never below 2.1 m
    assert ds.clearance_m("fixed", 4.0) == 4.0                                      # farmer's machine


def test_required_elevation_geometry():
    # 47 degrees, 4.8 m row, 2.1 m clearance: 2.1 + 2.4 * sin(47) = 3.855 -> 3.9 (rounded up)
    assert ds.required_elevation_m("fixed", 47.0, 2.1) == 3.9
    assert ds.required_elevation_m("tracking", 0.0, 3.05) == 3.1        # horizontal position
    assert ds.required_elevation_m("fixed", 0.0, 2.1) == 2.5            # PV-MAPS: above W/2 = 2.4


def test_auto_elevation_keeps_every_edge_above_clearance():
    out = ds.search_designs(fake, threshold=0.7, latitude=46.9, min_clearance_m=2.5)
    assert not out["skipped"]
    for r in out["runs"]:
        if r["params"]["array_config"] == "fixed":
            assert r["lowest_edge_m"] >= 2.5 - 1e-9
    elevs = {r["params"]["tilt"]: r["params"]["array_elevation"]
             for r in out["runs"] if r["params"]["array_config"] == "fixed"}
    assert elevs[max(elevs)] > elevs[min(elevs)]    # steeper tilt needs taller posts

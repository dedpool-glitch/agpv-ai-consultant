"""Real-design comparison with a fake simulator (crop ratio = 1 - k/pitch)."""

from evaluation import compare_real_designs as crd


def fake_simulate(farm, design):
    p, w = design["pitch"], design.get("module_height", 4.8)
    k = 1.06 * w if design["array_config"] == "fixed" else 1.3 * w
    e = 3900 * w if design["array_config"] == "fixed" else 4270 * w
    return {"pvmaps_input": {"module": {"height": w, "stc_eff": {"direct": 21.8}}, "array": {"pitch": p}},
            "pv": {"yearly_yield": e / 10.0, "yield_unit": "kwh/m"},
            "crop": {"mean_grain_yield_t_ha": 10 * (1 - k / p), "open_sky_grain_yield_t_ha": 10.0},
            "cached": False}


def test_sites_file_loads_and_designs_are_valid():
    sites = crd.load_sites()
    assert {s["site_id"] for s in sites} >= {"purdue_acre", "uiuc_solar_farm_2", "uiuc_energy_farm"}
    for s in sites:
        assert s["elevation_m"] > s["row_width_m"] / 2
        assert s["source"].startswith("https://")


def test_search_gets_at_least_real_crop_and_never_sees_real_pitch():
    site = next(s for s in crd.load_sites() if s["site_id"] == "uiuc_energy_farm")
    seen = []
    def spy(farm, design):
        seen.append(design)
        return fake_simulate(farm, design)
    out = crd.compare_site(site, simulate_fn=spy)
    best = out["match_crop"]["best"]
    assert best["crop_ratio"] >= out["real"]["crop_ratio"] - 0.005
    assert all(d["module_height"] == site["row_width_m"] for d in seen)
    assert all(d["array_elevation"] == site["elevation_m"] for d in seen)

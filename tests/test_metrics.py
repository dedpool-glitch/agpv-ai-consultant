"""Hand-checkable numbers for evaluation/metrics.py.

Worked example used throughout: row width 2 m, efficiency 20%, pitch 8 m,
PV-MAPS yearly yield 600 kWh/m.
"""

import pytest

from evaluation import metrics


def test_energy_per_ha():
    # 600 kWh/m x (10,000 / 8) m/ha = 750,000 kWh/ha = 750 MWh/ha
    assert metrics.energy_per_ha_mwh(600, 8) == pytest.approx(750)


def test_gcr():
    assert metrics.gcr(2, 8) == pytest.approx(0.25)


def test_installed_power_uses_percent_efficiency():
    # 2 m x 0.20 x 1 kW/m2 = 0.4 kWp per metre of row
    assert metrics.installed_kwp_per_m(2, 20) == pytest.approx(0.4)


def test_specific_yield():
    # 600 kWh/m / 0.4 kWp/m = 1,500 kWh/kWp
    assert metrics.specific_yield_kwh_per_kwp(600, 2, 20) == pytest.approx(1500)


def test_land_per_mwp():
    # 0.4 kWp/m x 10,000 / 8 = 500 kWp/ha -> 1,000 / 500 = 2 ha/MWp
    assert metrics.land_ha_per_mwp(2, 20, 8) == pytest.approx(2)


def test_crop_ratio():
    assert metrics.crop_ratio(8, 10) == pytest.approx(0.8)


def test_crop_ratio_rejects_zero_open_field_yield():
    with pytest.raises(ValueError):
        metrics.crop_ratio(8, 0)


def test_crop_ratio_excluding_margins():
    # 5 positions at 0, 2, 4, 6, 8 m; a 1 m margin drops the two ends.
    yields = [2, 8, 10, 8, 2]
    ratio = metrics.crop_ratio_excluding_margins(yields, 10, pitch_m=8, margin_m=1)
    assert ratio == pytest.approx((8 + 10 + 8) / 3 / 10)


def test_crop_ratio_with_zero_margin_keeps_everything():
    yields = [2, 8, 10, 8, 2]
    ratio = metrics.crop_ratio_excluding_margins(yields, 10, pitch_m=8, margin_m=0)
    assert ratio == pytest.approx(sum(yields) / 5 / 10)


def test_energy_ratio():
    assert metrics.energy_ratio(750, 1000) == pytest.approx(0.75)


def test_threshold_is_inclusive():
    assert metrics.passes_crop_threshold(0.7, 0.7)
    assert not metrics.passes_crop_threshold(0.69, 0.7)


@pytest.mark.parametrize("pitch", [0, -3])
def test_bad_pitch_is_rejected(pitch):
    with pytest.raises(ValueError):
        metrics.energy_per_ha_mwh(600, pitch)


def _run():
    pvmaps_input = {"module": {"height": 2, "stc_eff": {"direct": 20, "diffuse": 20}},
                    "array": {"pitch": 8}}
    pv_output = {"yearly_yield": 600, "yield_unit": "kWh/m"}
    crop = {"mean_grain_yield_t_ha": 7.5, "open_sky_grain_yield_t_ha": 10}
    return pvmaps_input, pv_output, crop


def test_compute_all():
    pvmaps_input, pv_output, crop = _run()
    result = metrics.compute_all(pvmaps_input, pv_output, crop,
                                 reference_energy_mwh_ha=1000, threshold=0.7)
    assert result["energy_mwh_ha"] == pytest.approx(750)
    assert result["specific_yield_kwh_kwp"] == pytest.approx(1500)
    assert result["gcr"] == pytest.approx(0.25)
    assert result["land_ha_per_mwp"] == pytest.approx(2)
    assert result["energy_ratio"] == pytest.approx(0.75)
    assert result["crop_ratio"] == pytest.approx(0.75)
    assert result["passes_crop"] is True


def test_compute_all_without_crop_or_reference():
    pvmaps_input, pv_output, _ = _run()
    result = metrics.compute_all(pvmaps_input, pv_output)
    assert result["energy_ratio"] is None
    assert result["crop_ratio"] is None


def test_compute_all_rejects_unexpected_unit():
    pvmaps_input, pv_output, crop = _run()
    pv_output["yield_unit"] = "kWh/m2"
    with pytest.raises(ValueError):
        metrics.compute_all(pvmaps_input, pv_output, crop)


def test_compute_all_accepts_lowercase_unit_from_pvmaps():
    # PV-MAPS actually reports 'kwh/m' (seen in the first timing run).
    pvmaps_input, pv_output, crop = _run()
    pv_output["yield_unit"] = "kwh/m"
    assert metrics.compute_all(pvmaps_input, pv_output, crop)["energy_mwh_ha"] == 750

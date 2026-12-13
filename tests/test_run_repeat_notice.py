from datetime import date

from services.run_repeat_notice import find_identical_run, repeat_notice


PV_INPUT = {"lat": 40.4, "lon": -86.9, "array": {"config": "fixed", "azimuth": 90.0, "tilt": 30}}
OTHER_INPUT = {"lat": 40.4, "lon": -86.9, "array": {"config": "fixed", "azimuth": 180.0, "tilt": 30}}


def test_finds_latest_identical_pv_input_with_one_based_number():
    runs = [{"input": PV_INPUT}, {"input": OTHER_INPUT}, {"input": PV_INPUT}]
    assert find_identical_run(runs, PV_INPUT) == 3
    assert find_identical_run(runs[:2], PV_INPUT) == 1


def test_changed_azimuth_is_not_reported_as_a_repeat():
    assert find_identical_run([{"input": PV_INPUT}], OTHER_INPUT) is None


def test_crop_only_runs_never_match_a_pv_input():
    assert find_identical_run([{"input": {"lat": 40.4, "lon": -86.9}}], PV_INPUT) is None


def test_notice_distinguishes_a_full_repeat_from_a_crop_change():
    earlier = {"input": PV_INPUT, "crop_result": {"crop": "maize", "sowing_date": "2024-05-15"}}
    same = repeat_notice(earlier, 2, "maize", date(2024, 5, 15))
    assert "exactly the same setup as run 2" in same
    different = repeat_notice(earlier, 2, "rice", date(2024, 5, 15))
    assert "Only the crop settings differ" in different
    solar_only_after_crop = repeat_notice(earlier, 2)
    assert "Only the crop settings differ" in solar_only_after_crop

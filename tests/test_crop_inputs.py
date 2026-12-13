from ui.crop_inputs import OPEN_SKY_LIGHT, PV_LIGHT, crop_input_rows


def _rows(run):
    return {row["Input"]: row["Value"] for row in crop_input_rows(run)}


def test_crop_only_run_lists_open_sky_inputs_and_no_panel_setup():
    run = {
        "analysis": "crop_open_sky",
        "input": {"lat": 40.42, "lon": -86.89},
        "location_context": {"confirmed_address": "Lafayette, Indiana"},
        "crop_result": {"crop": "maize", "sowing_date": "2024-05-15"},
    }
    rows = _rows(run)
    assert rows["Run type"] == "Crop yield without PV (open sky)"
    assert rows["Site"] == "Lafayette, Indiana"
    assert rows["Crop"] == "Maize" and rows["Sowing date"] == "2024-05-15"
    assert rows["Weather"].endswith("2024")
    assert rows["Sunlight reaching the crop"] == OPEN_SKY_LIGHT
    assert "Panel setup" not in rows


def test_pv_crop_run_points_to_the_pv_configuration():
    run = {
        "analysis": "solar_and_crop",
        "input": {"lat": 40.42, "lon": -86.89, "array": {"azimuth": 90.0}},
        "crop_result": {"crop": "rice", "sowing_date": "2023-06-01"},
    }
    rows = _rows(run)
    assert rows["Run type"] == "Crop yield with PV shade"
    assert rows["Sunlight reaching the crop"] == PV_LIGHT
    assert rows["Site"] == "Latitude 40.42, longitude -86.89"
    assert "Panel setup" in rows


def test_solar_only_run_has_no_crop_inputs():
    assert crop_input_rows({"analysis": "solar", "input": {}}) == []

from ui.simulation_result import setup_summary


def test_pv_crop_summary_names_azimuth_and_tilt():
    run = {
        "analysis": "solar_and_crop",
        "crop_result": {"crop": "maize"},
        "input": {"array": {"config": "fixed", "azimuth": 90.0, "tilt": 30}},
    }
    text = setup_summary(run)
    assert "PV + crop" in text and "azimuth 90° (east-west facing)" in text and "tilt 30°" in text


def test_different_azimuths_produce_different_summaries():
    base = {"analysis": "solar", "input": {"array": {"config": "fixed", "azimuth": 90.0, "tilt": 30}}}
    other = {"analysis": "solar", "input": {"array": {"config": "fixed", "azimuth": 180.0, "tilt": 30}}}
    assert setup_summary(base) != setup_summary(other)


def test_crop_only_summary_says_panel_settings_do_not_apply():
    assert "no PV panels are modeled" in setup_summary({"analysis": "crop_open_sky"})


def test_tilt_is_hidden_when_the_configuration_ignores_it():
    run = {"analysis": "solar", "input": {"array": {"config": "tracking", "azimuth": 180.0, "tilt": 30}}}
    assert "tilt" not in setup_summary(run)

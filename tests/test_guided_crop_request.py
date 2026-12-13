from services.guided_crop_request import (
    derive_analysis,
    is_crop_continuation,
    resolve_crop_analysis,
    resolve_crop_inputs,
)


def test_one_message_provides_crop_and_sowing_date():
    inputs = resolve_crop_inputs(
        "Estimate maize yield if I sow on May 15, 2024", {"analysis": "solar_and_crop"}
    )
    assert inputs == {"crop": "maize", "sowing_date": "2024-05-15"}


def test_followup_fills_missing_date_without_losing_crop():
    pending = {"crop": "soybean", "sowing_date": None}
    inputs = resolve_crop_inputs("June 1, 2025", {}, pending)
    assert inputs == {"crop": "soybean", "sowing_date": "2025-06-01"}


def test_invalid_date_and_unsupported_crop_are_not_invented():
    inputs = resolve_crop_inputs(
        "Estimate wheat yield on February 30, 2024",
        {"crop": "wheat", "sowing_date": "2024-02-30"},
    )
    assert inputs == {"crop": None, "sowing_date": None}


def test_run_type_follows_what_was_asked_for():
    # (wants_solar, wants_crop, panels) -> run type
    assert derive_analysis(False, False, "unspecified") == "solar"
    assert derive_analysis(True, False, "with") == "solar"
    assert derive_analysis(True, True, "unspecified") == "solar_and_crop"
    assert derive_analysis(False, True, "with") == "solar_and_crop"
    assert derive_analysis(False, True, "without") == "crop_open_sky"
    assert derive_analysis(False, True, "unspecified") == "crop_unspecified"


def test_explicit_no_panels_wins_over_a_solar_request():
    assert derive_analysis(True, True, "without") == "crop_open_sky"


def test_pending_panel_context_is_kept_until_the_user_changes_it():
    pending = {"analysis": "crop_open_sky"}
    plan = {"wants_crop_yield": True, "panels": "unspecified"}
    assert resolve_crop_analysis(plan, pending) == "crop_open_sky"
    assert resolve_crop_analysis({"wants_crop_yield": True, "panels": "with"}, pending) == "solar_and_crop"


def test_reply_that_only_supplies_a_date_continues_the_pending_request():
    pending = {"analysis": "solar_and_crop", "crop": "rice", "sowing_date": None}
    plan = {"wants_solar_yield": False, "wants_crop_yield": False, "panels": "unspecified"}
    inputs = resolve_crop_inputs("May 15 2024", plan, {})
    assert is_crop_continuation(plan, pending, inputs) is True
    assert resolve_crop_analysis(plan, pending, True) == "solar_and_crop"


def test_switching_to_a_solar_only_request_drops_the_pending_crop_request():
    pending = {"analysis": "solar_and_crop", "crop": "rice", "sowing_date": None}
    plan = {"wants_solar_yield": True, "wants_crop_yield": False, "panels": "with"}
    inputs = resolve_crop_inputs("just the solar yield", plan, {})
    assert is_crop_continuation(plan, pending, inputs) is False


def test_general_question_while_a_crop_request_is_pending_is_answered_not_hijacked():
    pending = {"analysis": "solar_and_crop", "crop": "rice", "sowing_date": None}
    plan = {"turn_type": "general_chat", "wants_solar_yield": False, "wants_crop_yield": False}
    inputs = resolve_crop_inputs("What does SIMPLE assume for maize?", plan, {})
    assert inputs["crop"] == "maize"
    assert is_crop_continuation(plan, pending, inputs) is False


def test_nothing_continues_when_no_crop_request_is_pending():
    plan = {"wants_crop_yield": False}
    assert is_crop_continuation(plan, None, {"crop": "rice", "sowing_date": None}) is False

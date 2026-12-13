import copy
from datetime import date

from constants import (
    MESSAGE_ROLE_ASSISTANT,
    MESSAGE_TYPE_PVMAPS_RUN,
    PVMAPS_SCRIPT_PATH,
    RAG_SOURCE_BOTH,
    SESSION_KEY_CHAT_MESSAGES,
    SESSION_KEY_PVMAPS_RUNS,
    SESSION_KEY_QUESTIONNAIRE_STATE,
    SESSION_KEY_USER_PROFILE,
    PROCESSING_STATUS_TEXT,
)
from llm.candidate_config_validator import validate_candidate_config
from llm.output_generator import explain_output
from llm.recommendation_context import (
    build_retrieval_queries,
    build_run_context,
    merge_retrieved_chunks,
)
from llm.recommended_pvmaps_config import generate_recommended_pvmaps_config
from models.pvmaps.input_validator import validate_pvmaps_input
from models.pvmaps.matlab_runner import run_pvmaps
from models.simple.crops import CROP_FILES
from services.combined_estimate_service import run_combined_estimate
from questionnaire.state import initialize_questionnaire_state, update_questionnaire_state
from questionnaire.to_pvmaps import build_pvmaps_input_from_questionnaire
from rag.pipeline import retrieve_for_source, summarize_retrieved_chunks
from services.llm_trace import add_llm_trace
from services.parameter_provenance import (
    build_parameter_provenance,
    build_report_provenance,
    describe_assumptions,
)
from services.run_context import compact_run
from services.run_repeat_notice import find_identical_run, repeat_notice
from services.simulation_log import log_simulation_run


def retrieve_recommendation_context(session_state, latest_user_message, run_context=None):
    """
    Best-effort retrieval to ground the Recommender's parameter choices in
    the actual research corpus. Searches design topics (spacing and clearance,
    array configuration, albedo) for the run's crop, plus the user's own
    message, and merges the results. Any failure here just means the
    Recommender falls back to its own general knowledge.
    """
    if run_context is None:
        run_context = build_run_context(
            user_profile=session_state.get(SESSION_KEY_USER_PROFILE)
        )

    results_per_query = []
    for query in build_retrieval_queries(run_context, latest_user_message):
        try:
            results_per_query.append(
                retrieve_for_source(RAG_SOURCE_BOTH, query, n_results=2)
            )
        except Exception:
            continue
    return merge_retrieved_chunks(results_per_query)


def run_recommended_pvmaps_estimate(
    session_state,
    api_key,
    location_context,
    latest_user_message=None,
    run_label=None,
    status_callback=None,
    crop=None,
    sowing_date=None,
):
    """
    Run one PVMAPS solar-yield estimate and append it to session_state[SESSION_KEY_PVMAPS_RUNS].

    Can be called multiple times in one conversation. Any field changes for a
    variant run (e.g. trying tracking instead of fixed-tilt) are decided by
    the recommendation step itself, grounded in the user's profile, goal,
    land context, and their actual latest message — not guessed blindly
    upstream. A one-off change only affects this run; it does not overwrite
    the session's baseline questionnaire state.
    """
    if (crop is None) != (sowing_date is None):
        raise ValueError("Crop and sowing date must be supplied together.")
    if crop is not None:
        if crop not in CROP_FILES:
            raise ValueError(f"Unsupported crop: {crop!r}")
        if isinstance(sowing_date, str):
            sowing_date = date.fromisoformat(sowing_date)
        if not isinstance(sowing_date, date):
            raise ValueError("Sowing date must be a calendar date.")

    lat = location_context.get("latitude")
    lon = location_context.get("longitude")

    session_state.setdefault(SESSION_KEY_CHAT_MESSAGES, [])
    session_state.setdefault(SESSION_KEY_PVMAPS_RUNS, [])

    if lat is None or lon is None:
        session_state[SESSION_KEY_CHAT_MESSAGES].append({
            "role": MESSAGE_ROLE_ASSISTANT,
            "content": "I need a site location before I can run this estimate.",
        })
        return False

    baseline_state = session_state.get(SESSION_KEY_QUESTIONNAIRE_STATE) or initialize_questionnaire_state()
    run_state = copy.deepcopy(baseline_state)

    conversation_history = {
        SESSION_KEY_CHAT_MESSAGES: session_state.get(SESSION_KEY_CHAT_MESSAGES, []),
    }

    if status_callback:
        status_callback(PROCESSING_STATUS_TEXT["retrieval"])
    run_context = build_run_context(
        crop, sowing_date, session_state.get(SESSION_KEY_USER_PROFILE)
    )
    retrieved_context = retrieve_recommendation_context(
        session_state, latest_user_message, run_context
    )
    add_llm_trace(
        session_state,
        "recommendation_context_retrieval",
        input_summary={
            "latest_user_message": latest_user_message,
            "run_context": run_context,
            "queries": build_retrieval_queries(run_context, latest_user_message),
        },
        output={
            "retrieved_count": len(retrieved_context),
            "chunks": summarize_retrieved_chunks(retrieved_context),
        },
        decision="context_retrieved" if retrieved_context else "no_context_found",
    )

    if status_callback:
        status_callback(PROCESSING_STATUS_TEXT["configuration"])
    recommendation = generate_recommended_pvmaps_config(
        api_key,
        user_profile=session_state.get(SESSION_KEY_USER_PROFILE),
        location_context=location_context,
        conversation_history=conversation_history,
        current_pvmaps_state=run_state,
        latest_user_message=latest_user_message,
        retrieved_context=retrieved_context,
        run_context=run_context,
    )
    if status_callback:
        status_callback(PROCESSING_STATUS_TEXT["validation"])
    parsed_recommendation, recommendation_errors = validate_candidate_config(recommendation)
    add_llm_trace(
        session_state,
        "recommended_pvmaps_config",
        input_summary={
            SESSION_KEY_USER_PROFILE: session_state.get(SESSION_KEY_USER_PROFILE),
            "location_context": location_context,
            "conversation_history": conversation_history,
            "current_pvmaps_state": run_state,
            "latest_user_message": latest_user_message,
            "run_context": run_context,
            "retrieved_context_count": len(retrieved_context),
        },
        output={
            "recommendation": recommendation,
            "validation_errors": recommendation_errors,
        },
        decision="run_estimate_with_recommendation" if not recommendation_errors else "recommendation_failed",
    )

    if recommendation_errors:
        session_state[SESSION_KEY_CHAT_MESSAGES].append({
            "role": MESSAGE_ROLE_ASSISTANT,
            "content": "I tried to prepare the PV setup for this estimate, but it did not pass validation. We can review the assumptions and try again.",
        })
        return False

    justifications = recommendation.get("justifications", {})
    parameter_provenance = build_parameter_provenance(
        parsed_recommendation, recommendation, baseline_state,
        session_state[SESSION_KEY_CHAT_MESSAGES],
    )
    newly_confirmed = {}
    changed_fields = {}
    for field, value in parsed_recommendation.items():
        baseline_value = baseline_state.get(field)

        if baseline_value is None:
            update_questionnaire_state(run_state, field, value)
            newly_confirmed[field] = value
        elif value != baseline_value:
            # The recommender explicitly changed an already-set field based on
            # the user's latest message -- treat this as a one-off variant for
            # this run only, not a change to the session's baseline.
            update_questionnaire_state(run_state, field, value, assumed=False)
            changed_fields[field] = value

    run_state["parameter_provenance"] = parameter_provenance
    run_state["assumptions"] = describe_assumptions(parameter_provenance)

    pvmaps_input = build_pvmaps_input_from_questionnaire(run_state, lat, lon)
    errors = validate_pvmaps_input(pvmaps_input)
    if errors:
        session_state[SESSION_KEY_CHAT_MESSAGES].append({
            "role": MESSAGE_ROLE_ASSISTANT,
            "content": "The PV inputs for this estimate failed validation. Review the setup before running the models.",
        })
        add_llm_trace(
            session_state,
            "pvmaps_input_validator",
            input_summary={"pvmaps_input": pvmaps_input},
            output={"errors": errors},
            decision="do_not_run_pvmaps",
        )
        return False

    # Keep variant origins local to this run, just like variant values.
    baseline_provenance = baseline_state.setdefault("parameter_provenance", {})
    for field, value in newly_confirmed.items():
        update_questionnaire_state(baseline_state, field, value)
        baseline_provenance[field] = copy.deepcopy(parameter_provenance[field])
    for field, item in parameter_provenance.items():
        if baseline_state.get(field) == item["value"]:
            baseline_provenance.setdefault(field, copy.deepcopy(item))
    baseline_state["assumptions"] = describe_assumptions(baseline_provenance)
    session_state[SESSION_KEY_QUESTIONNAIRE_STATE] = baseline_state
    input_provenance = build_report_provenance(parameter_provenance, pvmaps_input)
    report_history = copy.deepcopy(session_state[SESSION_KEY_CHAT_MESSAGES])
    duplicate_run = find_identical_run(
        session_state[SESSION_KEY_PVMAPS_RUNS], pvmaps_input
    )

    if status_callback:
        status_callback("Running PV-MAPS and SIMPLE..." if crop is not None
                        else PROCESSING_STATUS_TEXT["simulation"])
    crop_result = None
    if crop is not None:
        combined = run_combined_estimate(pvmaps_input, crop, sowing_date)
        output = combined["pv"]
        crop_result = combined["crop"]
    else:
        output = run_pvmaps(pvmaps_input, PVMAPS_SCRIPT_PATH)
    if status_callback:
        status_callback(PROCESSING_STATUS_TEXT["explanation"])
    if crop_result is not None:
        explanation = (
            f"PV-MAPS estimates {output['yearly_yield']:.2f} "
            f"{output.get('yield_unit') or 'units'} annual solar yield. "
            f"SIMPLE estimates {crop_result['mean_grain_yield_t_ha']:.2f} t/ha "
            f"mean {crop} grain yield with PV, with maturity on "
            f"{crop_result['maturity_date']}. These are modeled estimates, "
            "not measured production. The result card shows the recommended "
            "PV inputs and crop assumptions."
        )
    else:
        explanation = explain_output(
            output,
            api_key,
            user_profile=session_state.get(SESSION_KEY_USER_PROFILE),
            pvmaps_input=pvmaps_input,
            input_provenance=input_provenance,
            user_request=latest_user_message,
            conversation_history=report_history,
        )

    if duplicate_run is not None:
        explanation += repeat_notice(
            session_state[SESSION_KEY_PVMAPS_RUNS][duplicate_run - 1],
            duplicate_run, crop, sowing_date,
        )

    run_record = {
        "analysis": "solar_and_crop" if crop_result is not None else "solar",
        "location_context": copy.deepcopy(location_context),
        "label": run_label or ("Solar + crop estimate" if crop_result is not None else
                               "Variant estimate" if changed_fields else "Solar-yield estimate"),
        "input": pvmaps_input,
        "output": output,
        "crop_result": crop_result,
        "explanation": explanation,
        "overrides": changed_fields,
        "input_provenance": copy.deepcopy(input_provenance),
        "assumptions": list(run_state["assumptions"]),
        "duplicate_of_run": duplicate_run,
        "user_request": latest_user_message,
    }
    session_state[SESSION_KEY_PVMAPS_RUNS].append(run_record)
    session_state[SESSION_KEY_CHAT_MESSAGES].append({
        "role": MESSAGE_ROLE_ASSISTANT,
        "type": MESSAGE_TYPE_PVMAPS_RUN,
        "run_index": len(session_state[SESSION_KEY_PVMAPS_RUNS]) - 1,
    })
    session_state[SESSION_KEY_CHAT_MESSAGES].append({
        "role": MESSAGE_ROLE_ASSISTANT,
        "content": explanation,
    })
    add_llm_trace(
        session_state,
        "combined_simulation" if crop_result is not None else "pvmaps_background_tool",
        input_summary={
            "pvmaps_input": pvmaps_input,
            "recommendation_justifications": justifications,
            "changed_fields": changed_fields,
            "input_provenance": input_provenance,
            "user_request": latest_user_message,
            "report_conversation_history": report_history,
        },
        output={
            "run_summary": compact_run(run_record),
            "explanation": explanation,
        },
        decision="estimate_completed_and_stored",
    )
    log_simulation_run(session_state.get("session_id"), "guided", run_record)
    return True

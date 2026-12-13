"""One recommender for both the app and the evaluation.

`recommend(api_key, request)` turns a farm request into the 8 PV-MAPS
parameters plus a reason for each, without touching Streamlit. The app and
evaluation/run_recommender_exp.py both call it, so the paper measures exactly
what users get.

Modes:
- "current": today's app behaviour (llm.recommended_pvmaps_config with the
  crop-aware run context). With use_rag=False it is the "LLM alone" setup.
- "consultant": planned (assess site -> choose searches -> parameter + reason +
  source, with the project rules). Not built yet.

Parameters the user already set (`fixed_params`) are passed in as the current
PV-MAPS state; the existing prompt keeps them unless the latest message asks to
change them, and the result says which values came from whom.
"""

import time
from dataclasses import dataclass, field
from typing import Optional

from questionnaire.state import initialize_questionnaire_state, update_questionnaire_state

MODE_CURRENT = "current"
MODE_CONSULTANT = "consultant"
MODES = (MODE_CURRENT, MODE_CONSULTANT)
PARAMETERS = ("panel_model", "array_config", "tilt", "azimuth", "albedo",
              "pitch", "gs_height", "array_elevation")


@dataclass
class RecommendationRequest:
    latitude: float
    longitude: float
    crop: Optional[str] = None
    sowing_date: Optional[str] = None  # YYYY-MM-DD
    user_profile: Optional[dict] = None  # goal, land use, etc.
    fixed_params: dict = field(default_factory=dict)  # values the user set
    latest_user_message: Optional[str] = None
    conversation_history: Optional[dict] = None
    location_context: Optional[dict] = None
    mode: str = MODE_CURRENT
    use_rag: bool = True


def retrieve_context(run_context, latest_user_message=None, retrieve_fn=None):
    """Same retrieval the app does: several design-topic queries, merged.

    Any failure just means no context, as in the app.
    """
    from llm.recommendation_context import build_retrieval_queries, merge_retrieved_chunks
    if retrieve_fn is None:
        from constants import RAG_SOURCE_BOTH
        from rag.pipeline import retrieve_for_source

        def retrieve_fn(query):
            return retrieve_for_source(RAG_SOURCE_BOTH, query, n_results=2)

    results_per_query = []
    for query in build_retrieval_queries(run_context, latest_user_message):
        try:
            results_per_query.append(retrieve_fn(query))
        except Exception:
            continue
    return merge_retrieved_chunks(results_per_query)


def _starting_state(fixed_params):
    state = initialize_questionnaire_state()
    for name, value in (fixed_params or {}).items():
        update_questionnaire_state(state, name, value)
    return state


def recommend(api_key, request, generate_fn=None, retrieve_fn=None):
    """Recommend PV-MAPS parameters for one request.

    Returns a dict:
      params        8 validated parameters, or None if validation failed
      reasons       {parameter: justification text}
      sources       {parameter: "user" | "recommender" | other origin label}
      errors        validation errors (empty when params is not None)
      pvmaps_input  ready-to-simulate PV-MAPS input, or None
      retrieved     the retrieved chunks shown to the LLM
      run_context, gen_seconds, raw (the LLM's parsed JSON)

    generate_fn / retrieve_fn can be injected (tests, other models).
    """
    if request.mode not in MODES:
        raise ValueError(f"unknown mode: {request.mode!r}")
    if request.mode == MODE_CONSULTANT:
        raise NotImplementedError("consultant mode is planned, not built yet")

    from llm.candidate_config_validator import validate_candidate_config
    from llm.recommendation_context import build_run_context
    if generate_fn is None:
        from llm.recommended_pvmaps_config import generate_recommended_pvmaps_config
        generate_fn = generate_recommended_pvmaps_config

    run_context = build_run_context(request.crop, request.sowing_date, request.user_profile)
    retrieved = (retrieve_context(run_context, request.latest_user_message, retrieve_fn)
                 if request.use_rag else [])
    state = _starting_state(request.fixed_params)
    location_context = request.location_context or {
        "latitude": request.latitude, "longitude": request.longitude,
    }

    started = time.perf_counter()
    raw = generate_fn(
        api_key,
        user_profile=request.user_profile,
        location_context=location_context,
        conversation_history=request.conversation_history,
        current_pvmaps_state=state,
        latest_user_message=request.latest_user_message,
        retrieved_context=retrieved or None,
        run_context=run_context,
    )
    gen_seconds = time.perf_counter() - started

    params, errors = validate_candidate_config(raw)
    reasons = (raw or {}).get("justifications") or {} if isinstance(raw, dict) else {}
    llm_sources = (raw or {}).get("parameter_sources") or {} if isinstance(raw, dict) else {}
    sources = {}
    for name in PARAMETERS:
        if name in request.fixed_params and params and params.get(name) == request.fixed_params[name]:
            sources[name] = "user"
        else:
            origin = (llm_sources.get(name) or {}).get("source") if isinstance(llm_sources.get(name), dict) else None
            sources[name] = origin or "recommender"

    pvmaps_input = None
    if params is not None:
        from models.pvmaps.input_validator import validate_pvmaps_input
        from questionnaire.to_pvmaps import build_pvmaps_input_from_questionnaire
        pvmaps_input = build_pvmaps_input_from_questionnaire(
            params, request.latitude, request.longitude)
        input_errors = validate_pvmaps_input(pvmaps_input)
        if input_errors:
            errors, params, pvmaps_input = list(input_errors), None, None

    return {
        "params": params,
        "reasons": {k: reasons.get(k) for k in PARAMETERS},
        "sources": sources,
        "errors": list(errors),
        "pvmaps_input": pvmaps_input,
        "retrieved": retrieved,
        "run_context": run_context,
        "gen_seconds": round(gen_seconds, 2),
        "raw": raw,
    }

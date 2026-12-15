"""One recommender for both the app and the evaluation.

`recommend(api_key, request)` turns a farm request into the 8 PV-MAPS
parameters plus a reason for each, without touching Streamlit. The app and
evaluation/run_recommender_exp.py both call it, so the paper measures exactly
what users get.

Modes:
- "current": today's app behaviour (llm.recommended_pvmaps_config with the
  crop-aware run context). With use_rag=False it is the "LLM alone" setup.
- "consultant": llm/consultant.py (assess site -> its own searches -> each
  parameter with a reason and citations to excerpts or project rules).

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


def default_retrieve_fn():
    """The app's research search (papers + books), 2 results per collection."""
    from constants import RAG_SOURCE_BOTH
    from rag.pipeline import retrieve_for_source

    def retrieve_fn(query):
        return retrieve_for_source(RAG_SOURCE_BOTH, query, n_results=2)
    return retrieve_fn


def retrieve_context(run_context, latest_user_message=None, retrieve_fn=None):
    """Same retrieval the app does: several design-topic queries, merged.

    Any failure just means no context, as in the app.
    """
    from llm.recommendation_context import build_retrieval_queries, merge_retrieved_chunks
    retrieve_fn = retrieve_fn or default_retrieve_fn()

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


def recommend(api_key, request, generate_fn=None, retrieve_fn=None, llm_fn=None,
              keep_messages=False):
    """Recommend PV-MAPS parameters for one request.

    Returns a dict:
      params        8 validated parameters, or None if validation failed
      reasons       {parameter: justification text}
      sources       {parameter: "user" | "recommender" | other origin label}
      errors        validation errors (empty when params is not None)
      pvmaps_input  ready-to-simulate PV-MAPS input, or None
      retrieved     the retrieved chunks shown to the LLM
      run_context, gen_seconds, raw (the LLM's parsed JSON)

    In consultant mode the result also has `citations` (per parameter),
    `citation_check` (valid / invalid ids) and `consultant` (assessment,
    queries, excerpt list).

    generate_fn / retrieve_fn / llm_fn can be injected (tests, other models).
    """
    if request.mode not in MODES:
        raise ValueError(f"unknown mode: {request.mode!r}")

    from llm.candidate_config_validator import validate_candidate_config
    from llm.recommendation_context import build_run_context
    if generate_fn is None and request.mode == MODE_CURRENT:
        from llm.recommended_pvmaps_config import generate_recommended_pvmaps_config
        generate_fn = generate_recommended_pvmaps_config

    run_context = build_run_context(request.crop, request.sowing_date, request.user_profile)
    retrieved = (retrieve_context(run_context, request.latest_user_message, retrieve_fn)
                 if request.use_rag and request.mode == MODE_CURRENT else [])
    state = _starting_state(request.fixed_params)
    location_context = request.location_context or {
        "latitude": request.latitude, "longitude": request.longitude,
    }

    started = time.perf_counter()
    trace = None
    if request.mode == MODE_CONSULTANT:
        import json as _json
        from constants import PVMAPS_FIELD_SCHEMA
        from llm.consultant import consult
        if llm_fn is None:
            from llm.client import call_llm

            def llm_fn(messages):
                return call_llm(messages, api_key, temperature=0)
        raw, retrieved, trace = consult(
            request, state, run_context, llm_fn,
            (retrieve_fn or default_retrieve_fn()) if request.use_rag else (lambda q: []),
            _json.dumps(PVMAPS_FIELD_SCHEMA, indent=2))
    else:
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
    repaired = False

    def _input_errors(candidate_params):
        from models.pvmaps.input_validator import validate_pvmaps_input
        from questionnaire.to_pvmaps import build_pvmaps_input_from_questionnaire
        return validate_pvmaps_input(build_pvmaps_input_from_questionnaire(
            candidate_params, request.latitude, request.longitude))

    if trace is not None:
        problems = list(errors) if params is None else _input_errors(params)
        if problems:
            from llm.consultant import check_citations, repair
            fixed = repair(llm_fn, trace["recommend_messages"], raw, problems)
            if fixed is not None:
                raw, repaired = fixed, True
                params, errors = validate_candidate_config(raw)
                trace["citation_check"] = check_citations(
                    raw.get("citations"), trace["excerpt_ids"], len(raw.get("assumptions") or []))
            trace["repair_errors"] = problems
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

    result = {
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
    if trace is not None:
        result["citations"] = (raw or {}).get("citations") if isinstance(raw, dict) else None
        result["citation_check"] = trace.pop("citation_check")
        messages = trace.pop("recommend_messages", None)
        if keep_messages:
            result["_messages"] = messages
            result["_llm_fn"] = llm_fn
        result["consultant"] = trace
        result["repaired"] = repaired
    return result


def _validated(raw, request):
    """(params, errors, pvmaps_input) for a raw recommendation JSON."""
    from llm.candidate_config_validator import validate_candidate_config
    from models.pvmaps.input_validator import validate_pvmaps_input
    from questionnaire.to_pvmaps import build_pvmaps_input_from_questionnaire
    params, errors = validate_candidate_config(raw)
    if params is None:
        return None, list(errors), None
    pvmaps_input = build_pvmaps_input_from_questionnaire(params, request.latitude, request.longitude)
    problems = validate_pvmaps_input(pvmaps_input)
    if problems:
        return None, list(problems), None
    return params, [], pvmaps_input


def recommend_with_check(api_key, request, simulate_fn, metrics_fn, threshold,
                         max_rounds=3, retrieve_fn=None, llm_fn=None):
    """Consultant recommendation followed by the check-and-revise loop.

    simulate_fn(pvmaps_input) -> run dict; metrics_fn(pvmaps_input, pv, crop) -> metrics.
    Returns the first recommend() result plus "check": the loop's history and the
    best design (params, metrics, passed).
    """
    import json as _json
    import time as _time
    from llm.check_revise import check_and_revise
    from llm.consultant import _parse, check_citations, repair

    request.mode = MODE_CONSULTANT
    first = recommend(api_key, request, retrieve_fn=retrieve_fn, llm_fn=llm_fn, keep_messages=True)
    conversation = list(first.pop("_messages") or [])
    llm_fn = first.pop("_llm_fn")
    excerpt_ids = first["consultant"]["excerpt_ids"]
    started = _time.perf_counter()

    def revise(previous_raw, feedback):
        conversation.extend([{"role": "assistant", "content": _json.dumps(previous_raw)},
                             {"role": "user", "content": feedback}])
        raw = _parse(llm_fn(conversation))
        if raw is None:
            return None
        params, errors, pvmaps_input = _validated(raw, request)
        if errors:
            fixed = repair(llm_fn, conversation, raw, errors)
            if fixed is None:
                return None
            raw = fixed
            params, errors, pvmaps_input = _validated(raw, request)
            if errors:
                return None
        return {"params": params, "pvmaps_input": pvmaps_input, "raw": raw,
                "reasons": raw.get("justifications") or {},
                "citation_check": check_citations(raw.get("citations"), excerpt_ids,
                                                  len(raw.get("assumptions") or []))}

    current_input = {"value": first.get("pvmaps_input")}

    def simulate_params(params):
        # simulate the exact input the recommender built for these params
        return simulate_fn(current_input["value"])

    def revise_and_track(previous_raw, feedback):
        result = revise(previous_raw, feedback)
        current_input["value"] = result["pvmaps_input"] if result else None
        return result

    loop = check_and_revise(first, simulate_params, metrics_fn, revise_and_track,
                            threshold, max_rounds)
    loop["loop_seconds"] = round(_time.perf_counter() - started, 2)
    first["check"] = loop
    return first

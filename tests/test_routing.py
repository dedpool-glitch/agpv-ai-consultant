import json

import pytest

from constants import (
    TURN_TYPE_GATHER_INFO,
    TURN_TYPE_GENERAL_CHAT,
    TURN_TYPE_RUN_PVMAPS,
)
from llm.consultation_planner import route_conversation_turn
from llm.rag_source_router import decide_rag_source


def _router_response(turn_type, question=None):
    return json.dumps({
        "turn_type": turn_type,
        "question": question,
        "known_facts": [],
        "reason": "test",
        "mentioned_location": None,
    })


def test_latest_message_is_explicit_and_direct_question_cannot_gather(monkeypatch):
    captured = {}

    def fake_call(messages, _api_key):
        captured["prompt"] = messages[-1]["content"]
        return _router_response(TURN_TYPE_GATHER_INFO, "Unrelated follow-up?")

    monkeypatch.setattr("llm.consultation_planner.call_llm", fake_call)
    message = "What matrix equation solves for sky-diffuse and ground irradiance?"
    plan = route_conversation_turn(
        "key",
        latest_user_message=message,
        conversation_history=[{"role": "user", "content": message}],
    )

    assert f"Latest user message to classify:\n{message}" in captured["prompt"]
    assert plan["turn_type"] == TURN_TYPE_GENERAL_CHAT
    assert plan["question"] is None


def test_genuine_project_discovery_can_still_gather(monkeypatch):
    monkeypatch.setattr(
        "llm.consultation_planner.call_llm",
        lambda *_args, **_kwargs: _router_response(
            TURN_TYPE_GATHER_INFO,
            "What outcome matters most for this project?",
        ),
    )
    plan = route_conversation_turn(
        "key",
        latest_user_message="I am beginning to explore agrivoltaics for my farm",
    )
    assert plan["turn_type"] == TURN_TYPE_GATHER_INFO


def test_simulation_request_is_not_downgraded(monkeypatch):
    monkeypatch.setattr(
        "llm.consultation_planner.call_llm",
        lambda *_args, **_kwargs: _router_response(TURN_TYPE_RUN_PVMAPS),
    )
    plan = route_conversation_turn(
        "key",
        latest_user_message="Can you run a new solar-yield estimate for this location?",
    )
    assert plan["turn_type"] == TURN_TYPE_RUN_PVMAPS


def _plan_for(monkeypatch, fields, pending=None):
    monkeypatch.setattr(
        "llm.consultation_planner.call_llm",
        lambda *_args, **_kwargs: json.dumps({"turn_type": "run_pvmaps", **fields}),
    )
    return route_conversation_turn(
        "key", latest_user_message="anything", pending_crop_request=pending
    )


def test_router_preserves_combined_analysis_fields(monkeypatch):
    plan = _plan_for(monkeypatch, {
        "wants_solar_yield": False, "wants_crop_yield": True, "panels": "with",
        "crop": "maize", "sowing_date": "2024-05-15",
    })
    assert plan["turn_type"] == TURN_TYPE_RUN_PVMAPS
    assert (plan["analysis"], plan["crop"], plan["sowing_date"]) == (
        "solar_and_crop", "maize", "2024-05-15",
    )


def test_solar_plus_crop_request_runs_both_models_whatever_the_wording(monkeypatch):
    plan = _plan_for(monkeypatch, {
        "wants_solar_yield": True, "wants_crop_yield": True, "panels": "unspecified",
    })
    assert plan["analysis"] == "solar_and_crop"


def test_crop_request_without_panel_context_is_left_to_ask(monkeypatch):
    plan = _plan_for(monkeypatch, {
        "wants_solar_yield": False, "wants_crop_yield": True, "panels": "unspecified",
    })
    assert plan["analysis"] == "crop_unspecified"


def test_pending_panel_context_is_inherited_not_asked_again(monkeypatch):
    plan = _plan_for(
        monkeypatch,
        {"wants_solar_yield": False, "wants_crop_yield": True, "panels": "unspecified"},
        pending={"analysis": "crop_open_sky"},
    )
    assert plan["analysis"] == "crop_open_sky"


def test_malformed_planner_fields_fall_back_safely(monkeypatch):
    plan = _plan_for(monkeypatch, {
        "wants_solar_yield": "yes", "wants_crop_yield": "TRUE", "panels": "maybe",
    })
    assert plan["wants_solar_yield"] is False
    assert plan["wants_crop_yield"] is True
    assert plan["panels"] == "unspecified"
    assert plan["analysis"] == "crop_unspecified"


def test_solar_only_request_stays_solar(monkeypatch):
    plan = _plan_for(monkeypatch, {
        "wants_solar_yield": True, "wants_crop_yield": False, "panels": "with",
    })
    assert plan["analysis"] == "solar"


def test_rag_source_router_can_choose_both_without_keyword_override(monkeypatch):
    calls = []

    def fake_call(messages, _api_key):
        calls.append(messages)
        return json.dumps({"source": "both", "reason": "Evidence may span both corpora."})

    monkeypatch.setattr("llm.rag_source_router.call_llm", fake_call)
    decision = decide_rag_source(
        "What matrix equation solves for sky-diffuse and ground irradiance?",
        api_key="key",
    )

    assert calls
    assert decision["source"] == "both"


@pytest.mark.parametrize("model_source", ["papers", "books", "both"])
def test_any_research_decision_searches_both_collections(monkeypatch, model_source):
    monkeypatch.setattr(
        "llm.rag_source_router.call_llm",
        lambda *_args, **_kwargs: json.dumps({
            "source": model_source,
            "reason": "Research evidence is useful.",
        }),
    )

    decision = decide_rag_source("Explain this solar concept.", api_key="key")

    assert decision["source"] == "both"


def test_no_rag_decision_remains_none(monkeypatch):
    monkeypatch.setattr(
        "llm.rag_source_router.call_llm",
        lambda *_args, **_kwargs: json.dumps({
            "source": "none",
            "reason": "No research support needed.",
        }),
    )

    decision = decide_rag_source("Hello", api_key="key")

    assert decision["source"] == "none"


def test_invalid_router_json_fails_open_to_research_retrieval(monkeypatch):
    monkeypatch.setattr(
        "llm.rag_source_router.call_llm",
        lambda *_args, **_kwargs: "This is not valid JSON",
    )
    question = (
        "Based on that explanation, which parameter from my simulation would "
        "most strongly affect rear-side irradiance?"
    )

    decision = decide_rag_source(
        question,
        "key",
        conversation_history=[
            {
                "role": "assistant",
                "content": "Rear-side irradiance depends on array geometry and ground reflection.",
            },
            {"role": "user", "content": question},
        ],
    )

    assert decision["source"] == "both"
    assert decision["retrieval_query"] == question
    assert decision["query_mode"] == "fallback"


def test_router_prompt_requires_research_grounding_for_contextual_followups(monkeypatch):
    captured = {}

    def fake_call(messages, _api_key):
        captured["system"] = messages[0]["content"]
        captured["user"] = messages[-1]["content"]
        return json.dumps({
            "source": "both",
            "reason": "Ground the research equation follow-up.",
            "query_mode": "contextual",
            "retrieval_query": (
                "What does the denominator of the bifacial energy gain equation mean?"
            ),
        })

    monkeypatch.setattr("llm.rag_source_router.call_llm", fake_call)
    history = [
        {"role": "user", "content": "What equation defines bifacial energy gain?"},
        {"role": "assistant", "content": "It compares bifacial and monofacial yield."},
        {"role": "user", "content": "What does its denominator mean?"},
    ]

    decision = decide_rag_source(
        "What does its denominator mean?", "key", conversation_history=history
    )

    assert "Do not choose \"none\" merely because an earlier assistant answer" in captured["system"]
    assert "What does its denominator mean?" in captured["user"]
    assert decision["source"] == "both"
    assert decision["query_mode"] == "contextual"


def test_router_keeps_pure_existing_run_fact_question_run_only(monkeypatch):
    captured = {}

    def fake_call(messages, _api_key):
        captured["system"] = messages[0]["content"]
        return json.dumps({
            "source": "none",
            "reason": "Use the existing run data.",
            "query_mode": "contextual",
            "retrieval_query": "Why was 12 m pitch used for my existing PVMAPS run?",
        })

    monkeypatch.setattr("llm.rag_source_router.call_llm", fake_call)
    decision = decide_rag_source(
        "Why did you use that pitch?",
        "key",
        conversation_history=[
            {"role": "assistant", "content": "Your completed run used a 12 m pitch."},
            {"role": "user", "content": "Why did you use that pitch?"},
        ],
    )

    assert "Choose \"none\" only when the answer is fully contained in the recorded run" in captured["system"]
    assert decision["source"] == "none"


def test_router_retrieves_for_mixed_run_and_research_question(monkeypatch):
    captured = {}

    def fake_call(messages, _api_key):
        captured["system"] = messages[0]["content"]
        return json.dumps({
            "source": "both",
            "reason": "Use the run value and research optimization evidence.",
            "query_mode": "standalone",
            "retrieval_query": (
                "Is there an equation or optimization condition used to select row spacing?"
            ),
        })

    monkeypatch.setattr("llm.rag_source_router.call_llm", fake_call)
    question = "Is there an equation or optimization condition used to select row spacing?"
    decision = decide_rag_source(
        question,
        "key",
        conversation_history=[
            {"role": "assistant", "content": "Your completed run used a 5 m pitch."},
            {"role": "user", "content": question},
        ],
    )

    assert "An existing PVMAPS run does not disable research retrieval" in captured["system"]
    assert "For a mixed question that connects the user's run to external knowledge" in captured["system"]
    assert decision["source"] == "both"
    assert decision["retrieval_query"] == question


def test_router_retrieves_general_research_after_completed_run(monkeypatch):
    monkeypatch.setattr(
        "llm.rag_source_router.call_llm",
        lambda *_args, **_kwargs: json.dumps({
            "source": "papers",
            "reason": "General research question after a simulation.",
            "query_mode": "standalone",
            "retrieval_query": "How does row spacing generally affect bifacial energy yield?",
        }),
    )
    question = "How does row spacing generally affect bifacial energy yield?"
    decision = decide_rag_source(
        question,
        "key",
        conversation_history=[
            {"role": "assistant", "content": "The PVMAPS run completed."},
            {"role": "user", "content": question},
        ],
    )

    assert decision["source"] == "both"
    assert decision["retrieval_query"] == question

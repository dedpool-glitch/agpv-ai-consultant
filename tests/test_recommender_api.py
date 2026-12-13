"""Plumbing tests for llm/recommender_api.py (no LLM, no vector store)."""

import pytest

from llm import recommender_api as api

GOOD = {
    "pvmaps_inputs": {"panel_model": "default values", "array_config": "tracking",
                      "tilt": 25, "azimuth": 90, "albedo": 0.3, "pitch": 11,
                      "gs_height": 0.5, "array_elevation": 3.0},
    "justifications": {"pitch": "wider rows for more light on the crop"},
    "parameter_sources": {"pitch": {"source": "llm_recommended", "user_quote": None}},
}


class FakeLLM:
    def __init__(self, reply):
        self.reply, self.calls = reply, []

    def __call__(self, api_key, **kwargs):
        self.calls.append(kwargs)
        return self.reply


def request(**overrides):
    base = dict(latitude=40.47, longitude=-86.99, crop="maize", sowing_date="2023-05-01")
    base.update(overrides)
    return api.RecommendationRequest(**base)


def test_valid_reply_gives_params_and_input():
    llm = FakeLLM(GOOD)
    out = api.recommend("key", request(), generate_fn=llm, retrieve_fn=lambda q: [])
    assert out["errors"] == []
    assert out["params"]["pitch"] == 11
    assert out["pvmaps_input"]["array"]["pitch"] == 11
    assert out["reasons"]["pitch"].startswith("wider rows")
    assert out["sources"]["pitch"] == "llm_recommended"


def test_without_rag_no_retrieval_happens():
    def explode(query):
        raise AssertionError("retrieval should not run")
    llm = FakeLLM(GOOD)
    out = api.recommend("key", request(use_rag=False), generate_fn=llm, retrieve_fn=explode)
    assert out["retrieved"] == []
    assert llm.calls[0]["retrieved_context"] is None


def test_user_fixed_values_are_sent_and_labelled():
    llm = FakeLLM(GOOD)
    out = api.recommend("key", request(fixed_params={"pitch": 11}),
                        generate_fn=llm, retrieve_fn=lambda q: [])
    assert llm.calls[0]["current_pvmaps_state"]["pitch"] == 11
    assert out["sources"]["pitch"] == "user"


def test_crop_reaches_the_run_context():
    llm = FakeLLM(GOOD)
    api.recommend("key", request(), generate_fn=llm, retrieve_fn=lambda q: [])
    assert "maize" in str(llm.calls[0]["run_context"]).lower()


def test_bad_reply_returns_errors_not_an_exception():
    llm = FakeLLM({"_parse_error": "LLM did not return valid JSON.", "_raw_response": "oops"})
    out = api.recommend("key", request(), generate_fn=llm, retrieve_fn=lambda q: [])
    assert out["params"] is None and out["pvmaps_input"] is None
    assert out["errors"]


def test_consultant_mode_not_built_yet():
    with pytest.raises(NotImplementedError):
        api.recommend("key", request(mode="consultant"), generate_fn=FakeLLM(GOOD))

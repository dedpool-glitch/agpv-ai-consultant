"""Plumbing tests for llm/recommender_api.py (no LLM, no vector store)."""

import json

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


class FakeConsultantLLM:
    """First call = site assessment, second call = recommendation."""
    def __init__(self):
        self.messages = []

    def __call__(self, messages):
        self.messages.append(messages)
        if len(self.messages) == 1:
            return json.dumps({"site_summary": "Maize near West Lafayette.",
                               "deciding_constraint": "crop light",
                               "priorities": ["crop", "energy"],
                               "search_queries": ["maize shade response under panels"],
                               "missing_inputs": ["equipment width"],
                               "assumptions": ["standard equipment"]})
        rec = dict(GOOD)
        rec["citations"] = {"pitch": ["E1", "R3"], "tilt": ["R5", "E99"]}
        return json.dumps(rec)


def test_consultant_runs_assess_search_recommend():
    llm = FakeConsultantLLM()
    searched = []

    def retrieve(query):
        searched.append(query)
        return [{"text": f"chunk for {query}", "metadata": {"title": "Khan 2017", "page": 3}}]

    out = api.recommend("key", request(mode="consultant"), retrieve_fn=retrieve, llm_fn=llm)
    assert len(llm.messages) == 2
    assert searched[0] == "maize shade response under panels"   # its own search first
    assert out["params"]["pitch"] == 11 and out["errors"] == []
    assert out["consultant"]["assessment"]["deciding_constraint"] == "crop light"
    assert out["citation_check"]["pitch"] == {"evidence": ["E1"], "rules": ["R3"],
                                              "assumptions": [], "invalid": []}
    assert out["citation_check"]["tilt"]["invalid"] == ["E99"]
    recommend_prompt = llm.messages[1][1]["content"]
    assert "[E1]" in recommend_prompt and "R1." in recommend_prompt


def test_project_rules_use_config_values():
    from evaluation.config import CONFIG
    from llm.consultant import project_rules
    text = project_rules()
    assert f"at least {CONFIG.crop_threshold}" in text
    assert "{" not in text   # every placeholder filled


def test_consultant_without_rag_searches_nothing():
    llm = FakeConsultantLLM()
    out = api.recommend("key", request(mode="consultant", use_rag=False),
                        retrieve_fn=lambda q: (_ for _ in ()).throw(AssertionError("no search")),
                        llm_fn=llm)
    assert out["consultant"]["excerpts"] == []


def test_design_arithmetic_for_default_row():
    from evaluation.config import CONFIG
    from llm.consultant import design_arithmetic, project_rules
    text = design_arithmetic(4.8, CONFIG)
    assert "more than 2.4 m" in text
    assert "pitch 19.2 m gives GCR 0.25" in text     # 4.8 / 0.25, a reference only
    assert "must be at least" not in text            # no hard minimum from the guideline
    assert "Row width (module height in PV-MAPS): 4.8 m" in project_rules(row_width_m=4.8)


class InvalidThenFixedLLM(FakeConsultantLLM):
    """Recommendation with elevation 2 m (< 2.4 m), then a fixed one."""
    def __call__(self, messages):
        self.messages.append(messages)
        if len(self.messages) == 1:
            return json.dumps({"search_queries": [], "deciding_constraint": "crop light"})
        rec = json.loads(json.dumps(GOOD))
        rec["pvmaps_inputs"]["array_elevation"] = 2.0 if len(self.messages) == 2 else 3.0
        rec["citations"] = {"array_elevation": ["R4"]}
        return json.dumps(rec)


def test_consultant_repairs_once_after_validation_error():
    llm = InvalidThenFixedLLM()
    out = api.recommend("key", request(mode="consultant"), retrieve_fn=lambda q: [], llm_fn=llm)
    assert len(llm.messages) == 3                      # assess, recommend, repair
    assert out["repaired"] is True and out["errors"] == []
    assert out["params"]["array_elevation"] == 3.0
    assert any("half the module height" in e for e in out["consultant"]["repair_errors"])
    assert "failed validation" in llm.messages[2][-1]["content"]


def test_assumption_citations_are_valid_only_if_listed():
    from llm.consultant import check_citations
    report = check_citations({"pitch": ["A1", "A3", "E2", "site_assumptions"]},
                             excerpt_ids=["E1", "E2"], n_assumptions=2)
    assert report["pitch"] == {"evidence": ["E2"], "rules": [], "assumptions": ["A1"],
                               "invalid": ["A3", "site_assumptions"]}

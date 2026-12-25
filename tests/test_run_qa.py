"""Plumbing tests for evaluation/qa/run_qa.py with fake router, search and LLM."""

import json

from evaluation.qa import run_qa


def fake_deps(calls):
    def route(question, api_key):
        calls.append("route")
        return {"source": "both", "retrieval_query": question + " (rewritten)"}

    def retrieve_app(source, query):
        calls.append("app_search")
        return [{"text": "equation-aware chunk", "metadata": {"title": "Khan 2017", "page": 3}}]

    def retrieve_simple(source, query):
        calls.append("simple_search")
        return [{"text": "plain chunk", "metadata": {"title": "Khan 2017", "page": 3}}]

    def answer(question, api_key, user_profile=None, retrieved_context=None, temperature=None):
        calls.append(("answer", bool(retrieved_context), user_profile["user_type"], temperature))
        return "an answer"

    return {"route": route, "retrieve_app": retrieve_app,
            "retrieve_simple": retrieve_simple, "answer": answer}


ITEM = {"id": "concept_001", "kind": "concept", "question": "What is agrivoltaics?"}


def test_llm_only_skips_router_and_search():
    calls = []
    row = run_qa.run_one(ITEM, "llm_only", "k", fake_deps(calls))
    assert calls == [("answer", False, "Farmer/Landowner", 0)]
    assert row["retrieved"] == [] and row["error"] is None


def test_setups_use_their_own_search():
    calls = []
    run_qa.run_one(ITEM, "app", "k", fake_deps(calls))
    run_qa.run_one(ITEM, "simple_rag", "k", fake_deps(calls))
    assert "app_search" in calls and "simple_search" in calls


def test_researcher_profile_for_equation_questions():
    calls = []
    run_qa.run_one({"id": "paper_001", "kind": "paper_equation", "question": "q"},
                   "llm_only", "k", fake_deps(calls))
    assert calls[-1][2] == "Researcher"


def test_errors_are_recorded_not_raised():
    deps = fake_deps([])
    deps["answer"] = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("API down"))
    row = run_qa.run_one(ITEM, "app", "k", deps)
    assert row["answer"] is None and "API down" in row["error"]


def test_rerun_skips_finished_rows(tmp_path):
    out = tmp_path / "answers.jsonl"
    first = run_qa.run([ITEM], ["llm_only", "app"], 1, out, "k", fake_deps([]))
    second = run_qa.run([ITEM], ["llm_only", "app"], 1, out, "k", fake_deps([]))
    assert (first, second) == (2, 0)
    rows = [json.loads(line) for line in out.read_text().splitlines()]
    assert {r["setup"] for r in rows} == {"llm_only", "app"}


def test_external_set_builds_and_uses_farmer_profile():
    from evaluation.qa.build_external_set import build
    from evaluation.qa.run_qa import FARMER_PROFILE, profile_for
    items = build()
    assert items and all(i["id"].startswith("ext_") for i in items)
    for i in items:
        assert profile_for(i) is FARMER_PROFILE
        assert i["key_facts"] and i["expected_behavior"] in ("answer", "flag_unsourced")

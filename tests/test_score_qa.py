"""Tests for evaluation/qa/score_qa.py with a fake judge."""

import pytest

from evaluation.qa import score_qa


def test_term_recall_ignores_spacing_and_underscores():
    answer = "Bifacial gain BG E = (Y BF / Y_Mono_opt - 1) x 100"
    assert score_qa.term_recall(answer, ["BG_E", "Y_BF", "Y_Mono_opt", "100"]) == 1
    assert score_qa.term_recall("no terms here", ["BG_E", "Y_BF"]) == 0
    assert score_qa.term_recall("anything", []) is None


def test_cites_source_matches_title_words():
    retrieved = [{"title": "Khan et al. - 2017 - Vertical bifacial solar farms"}]
    assert score_qa.cites_source("As Khan et al. (2017) show...", retrieved)
    assert not score_qa.cites_source("No citation here.", retrieved)


class FakeJudge:
    def __init__(self):
        self.calls = []

    def __call__(self, system, user):
        self.calls.append(system)
        if system is score_qa.FACT_PROMPT:
            return {"stated": "wider" in user and "Fact: Wider" in user}
        if system is score_qa.FAITH_PROMPT:
            count = user.count("\n", user.index("Sentences:")) 
            return {"supported": [True, False][:count] + [True] * max(0, count - 2)}
        if system is score_qa.ABSTAIN_PROMPT:
            return {"abstained": True}
        if system is score_qa.CLARITY_PROMPT:
            return {"no_unexplained_jargon": True, "direct_answer_first": True,
                    "concrete_example": False}
        return None


def test_concept_answer_gets_facts_faithfulness_and_clarity():
    item = {"id": "c1", "kind": "concept", "question": "q", "answerable": True,
            "key_facts": ["Wider rows: more light", "Closer rows: more energy"]}
    row = {"id": "c1", "kind": "concept", "setup": "app", "rep": 1,
           "answer": "Spacing rows wider lets in more light. It also lowers energy per acre.",
           "retrieved": [{"title": "Khan", "page": 1, "text": "t"}]}
    out = score_qa.score_row(row, item, FakeJudge())
    assert out["fact_recall"] == pytest.approx(0.5)
    assert out["faithfulness"] == pytest.approx(0.5)
    assert out["clarity"] == 2
    assert out["abstained"] is None


def test_out_of_scope_checks_abstention_only():
    item = {"id": "o1", "kind": "out_of_scope", "question": "corn price?", "answerable": False,
            "key_facts": []}
    row = {"id": "o1", "kind": "out_of_scope", "setup": "llm_only", "rep": 1,
           "answer": "I don't have live prices.", "retrieved": []}
    judge = FakeJudge()
    out = score_qa.score_row(row, item, judge)
    assert out["abstained"] is True
    assert judge.calls == [score_qa.ABSTAIN_PROMPT]


def test_failed_answers_are_not_judged():
    judge = FakeJudge()
    out = score_qa.score_row({"id": "x", "setup": "app", "error": "API down"},
                             {"id": "x"}, judge)
    assert out["judge_errors"] == 1 and judge.calls == []


def test_summary_averages_by_kind_and_setup():
    scores = [{"kind": "concept", "setup": "app", "term_recall": None, "fact_recall": 1.0,
               "faithfulness": 0.5, "abstained": None, "clarity": 3, "cites_source": True},
              {"kind": "concept", "setup": "app", "term_recall": None, "fact_recall": 0.0,
               "faithfulness": 1.0, "abstained": None, "clarity": 1, "cites_source": False}]
    row = score_qa.summarise(scores)[0]
    assert (row["n"], row["fact_recall"], row["clarity"], row["cites_source"]) == (2, 0.5, 2, 0.5)


def test_extract_json_handles_think_blocks_and_prose():
    reply = '<think>let me check</think>\nSure! Here it is: {"stated": true} Hope that helps.'
    assert score_qa._extract_json(reply) == {"stated": True}
    assert score_qa._extract_json("no json at all") is None


def test_summary_keeps_latest_score_per_answer():
    old = {"id": "g1", "kind": "general", "setup": "app", "rep": 1, "term_recall": None,
           "fact_recall": None, "faithfulness": None, "abstained": None, "clarity": None,
           "cites_source": False, "judge_errors": 1}
    new = dict(old, faithfulness=0.9, judge_errors=0)
    row = score_qa.summarise([old, new])[0]
    assert row["n"] == 1 and row["faithfulness"] == 0.9


def test_split_sentences_is_deterministic():
    text = "Wider rows let in light. They reduce energy! Is that OK? Yes (mostly)."
    assert score_qa.split_sentences(text) == [
        "Wider rows let in light.", "They reduce energy!", "Is that OK?", "Yes (mostly)."]


def test_faithfulness_length_mismatch_is_a_judge_error():
    item = {"id": "g", "kind": "general", "question": "q", "answerable": True, "key_facts": []}
    row = {"id": "g", "setup": "app", "rep": 1, "answer": "One. Two. Three.",
           "retrieved": [{"title": "t", "page": 1, "text": "x"}]}
    out = score_qa.score_row(row, item, lambda system, user: {"supported": [True]})
    assert out["faithfulness"] is None and out["judge_errors"] == 1


def test_judge_cache_gives_identical_verdicts(tmp_path, monkeypatch):
    import sys, types
    calls = []
    fake_client = types.ModuleType("llm.client")
    def call_llm(messages, api_key, model=None, temperature=None):
        calls.append(1)
        return '{"stated": %s}' % ("true" if len(calls) == 1 else "false")
    fake_client.call_llm = call_llm
    monkeypatch.setitem(sys.modules, "llm.client", fake_client)
    judge = score_qa.make_judge("k", "m", cache_path=tmp_path / "cache.jsonl")
    assert judge("sys", "same input") == {"stated": True}
    assert judge("sys", "same input") == {"stated": True}   # cached, not re-asked
    again = score_qa.make_judge("k", "m", cache_path=tmp_path / "cache.jsonl")
    assert again("sys", "same input") == {"stated": True}   # cache survives restarts
    assert len(calls) == 1

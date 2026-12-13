"""Checks for evaluation/stats.py against hand-computable cases."""

import pytest

from evaluation import stats


def test_mcnemar_counts_only_discordant_pairs():
    a = {1: True, 2: True, 3: False, 4: False, 5: False}
    b = {1: True, 2: False, 3: True, 4: True, 5: True}
    r = stats.mcnemar_exact(a, b)
    assert (r["n"], r["a_only"], r["b_only"]) == (5, 1, 3)
    assert r["p"] == pytest.approx(0.625)  # exact binomial, 4 discordant pairs, 1 vs 3


def test_mcnemar_identical_setups_p_is_one():
    a = {1: True, 2: False}
    assert stats.mcnemar_exact(a, dict(a))["p"] == 1.0


def test_wilcoxon_uses_only_shared_units():
    a = {1: 0.5, 2: 0.6, 3: 0.7, 9: 0.1}
    b = {1: 0.7, 2: 0.8, 3: 0.9}
    r = stats.wilcoxon_paired(a, b)
    assert r["n"] == 3 and r["median_diff"] == pytest.approx(0.2)


def test_holm_matches_textbook_example():
    assert stats.holm([0.01, 0.04, 0.03]) == pytest.approx([0.03, 0.06, 0.06])


def test_bootstrap_ci_brackets_the_mean_and_is_reproducible():
    a = {i: float(i) for i in range(20)}
    first, second = stats.bootstrap_ci(a), stats.bootstrap_ci(a)
    assert first == second
    assert first["mean"] == pytest.approx(9.5)
    assert first["low"] < first["mean"] < first["high"]


def test_friedman_needs_three_setups():
    assert stats.friedman({"a": {1: 1}, "b": {1: 2}})["p"] is None
    scores = {s: {u: u + k for u in range(6)} for k, s in enumerate(["a", "b", "c"])}
    assert stats.friedman(scores)["p"] < 0.05


def test_pairwise_vs_reference_adds_holm():
    scores = {"app": {1: True, 2: True, 3: True},
              "llm_only": {1: False, 2: False, 3: True},
              "simple_rag": {1: True, 2: True, 3: True}}
    results = stats.pairwise_vs("app", scores, binary=True)
    assert [r["setup"] for r in results] == ["llm_only", "simple_rag"]
    assert all(r["p_holm"] >= r["p"] for r in results)

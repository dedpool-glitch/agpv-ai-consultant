"""Paired statistics for both experiments (unit = farm or question).

All tests are paired: every setup is measured on the same units.
  mcnemar_exact     two setups, yes/no outcome (e.g. passes crop threshold)
  wilcoxon_paired   two setups, continuous score (e.g. energy ratio, fact recall)
  friedman          three or more setups, continuous score
  holm              adjust a family of p-values for multiple comparisons
  bootstrap_ci      confidence interval for a mean or a paired mean difference
  pairwise_vs       one reference setup against each other setup, Holm-adjusted

Inputs are dicts {unit_id: value}; only units present in every setup are used,
and the number used is always reported.
"""

import numpy as np
from scipy import stats

from evaluation.config import CONFIG


def _paired(a, b):
    units = sorted(set(a) & set(b))
    return units, np.array([a[u] for u in units], float), np.array([b[u] for u in units], float)


def mcnemar_exact(a, b):
    """Exact McNemar test on paired booleans {unit: bool}.

    Only discordant pairs count: b01 = a False / b True, b10 = a True / b False.
    """
    units, x, y = _paired(a, b)
    x, y = x.astype(bool), y.astype(bool)
    b01 = int(np.sum(~x & y))
    b10 = int(np.sum(x & ~y))
    n = b01 + b10
    p = 1.0 if n == 0 else stats.binomtest(b01, n, 0.5).pvalue
    return {"n": len(units), "a_rate": float(x.mean()) if len(units) else None,
            "b_rate": float(y.mean()) if len(units) else None,
            "a_only": b10, "b_only": b01, "p": float(p)}


def wilcoxon_paired(a, b):
    """Wilcoxon signed-rank test on paired scores {unit: float}."""
    units, x, y = _paired(a, b)
    diff = y - x
    if len(units) == 0 or np.all(diff == 0):
        p = 1.0
    else:
        p = stats.wilcoxon(x, y, zero_method="wilcox").pvalue
    return {"n": len(units), "a_mean": float(x.mean()) if len(units) else None,
            "b_mean": float(y.mean()) if len(units) else None,
            "median_diff": float(np.median(diff)) if len(units) else None, "p": float(p)}


def friedman(scores_by_setup):
    """Friedman test across setups {setup: {unit: score}}; complete units only."""
    setups = list(scores_by_setup)
    units = sorted(set.intersection(*(set(v) for v in scores_by_setup.values())))
    if len(setups) < 3 or len(units) < 2:
        return {"n": len(units), "setups": setups, "statistic": None, "p": None}
    columns = [[scores_by_setup[s][u] for u in units] for s in setups]
    result = stats.friedmanchisquare(*columns)
    return {"n": len(units), "setups": setups,
            "statistic": float(result.statistic), "p": float(result.pvalue)}


def holm(pvalues):
    """Holm-Bonferroni adjusted p-values, same order as given."""
    order = sorted(range(len(pvalues)), key=lambda i: pvalues[i])
    m = len(pvalues)
    adjusted = [0.0] * m
    running = 0.0
    for rank, i in enumerate(order):
        running = max(running, min(1.0, (m - rank) * pvalues[i]))
        adjusted[i] = running
    return adjusted


def bootstrap_ci(a, b=None, n_boot=10_000, level=0.95, seed=None):
    """Bootstrap CI for mean(a), or for the paired mean difference mean(b - a)."""
    rng = np.random.default_rng(CONFIG.base_seed if seed is None else seed)
    if b is None:
        values = np.array(list(a.values()), float)
    else:
        _, x, y = _paired(a, b)
        values = y - x
    if len(values) == 0:
        return {"n": 0, "mean": None, "low": None, "high": None}
    means = rng.choice(values, size=(n_boot, len(values)), replace=True).mean(axis=1)
    tail = (1 - level) / 2
    return {"n": len(values), "mean": float(values.mean()),
            "low": float(np.quantile(means, tail)), "high": float(np.quantile(means, 1 - tail))}


def pairwise_vs(reference, scores_by_setup, binary=False):
    """Compare one reference setup with every other setup; Holm-adjust p-values."""
    test = mcnemar_exact if binary else wilcoxon_paired
    others = [s for s in scores_by_setup if s != reference]
    results = [dict(test(scores_by_setup[reference], scores_by_setup[s]),
                    reference=reference, setup=s) for s in others]
    for result, adjusted in zip(results, holm([r["p"] for r in results])):
        result["p_holm"] = adjusted
    return results

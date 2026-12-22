"""Paired contrasts between methods of the A15 study.

A15 runs every method on the same task with the same seeds, so the trials are
paired. Its summary reports per-method means, which discards the pairing. This
module compares two methods trial by trial.

The study measures the joint effect of retrieval and SPL guidance and planning.

    paired(rows, "graphrag_spl", "llm_only")
"""
from __future__ import annotations

import random
import statistics
from typing import Sequence

from .stats import mcnemar_exact, min_pairs_for_significance, wilson_interval

# Historical method names remain readable in saved evaluations.
DEFAULT_CONTRASTS = (("text_rag", "llm_only", "retrieval"),
                     ("graphrag", "text_rag", "graph structure"),
                     ("graphrag_spl", "graphrag", "SPL planning"),
                     ("graphrag_spl", "llm_only", "whole method"))


MATRIX_CONTRASTS = (
    ("b_full_plaimera", "a_llm_only", "Plaimera vs LLM with fixed mapping steps"),
)


def _index(rows, method):
    out = {}
    for row in rows:
        if row["method"] == method:
            key = _key(row)
            if key in out:
                raise ValueError(f"duplicate trial for {method}: {key}")
            out[key] = row
    return out


def _cost(a, b, keys, field):
    # Costs measure resources spent, including failed attempts. A setup block is not zero effort.
    deltas = [a[k][field] - b[k][field] for k in keys
              if a[k].get(field) is not None and b[k].get(field) is not None]
    result = {"pairs": len(deltas), "mean_difference": statistics.fmean(deltas) if deltas else None,
              "bootstrap_ci95": None}
    if len(deltas) >= 2:
        rng = random.Random(2026)
        means = sorted(statistics.fmean(rng.choices(deltas, k=len(deltas))) for _ in range(4000))
        result["bootstrap_ci95"] = [means[99], means[3899]]
    return result


def _key(row: dict) -> tuple:
    return (row["task"], row["seed"])


def per_method(rows: Sequence[dict]) -> dict:
    out = {}
    for method in sorted({r["method"] for r in rows}):
        rs = [r for r in rows if r["method"] == method]
        total = len(rs)
        rs = [r for r in rs if not r.get("blocked")]
        if not rs:
            out[method] = {"trials": total, "blocked": total, "eligible": 0, "verified": 0,
                           "verified_rate": None, "verified_ci95": None}
            continue
        verified = sum(bool(r["verified"]) for r in rs)
        low, high = wilson_interval(verified, len(rs))
        out[method] = {"trials": total, "blocked": total - len(rs), "eligible": len(rs),
                       "verified": verified, "verified_rate": verified / len(rs),
                       "verified_ci95": [low, high]}
    return out


def paired(rows: Sequence[dict], method: str, baseline: str) -> dict:
    """Compare two methods on the trials they share (same task and seed)."""
    a, b = _index(rows, method), _index(rows, baseline)
    matched = sorted(set(a) & set(b))
    shared = [k for k in matched if not a[k].get("blocked") and not b[k].get("blocked")]
    only_method = sum(1 for k in shared if a[k]["verified"] and not b[k]["verified"])
    only_baseline = sum(1 for k in shared if b[k]["verified"] and not a[k]["verified"])
    both_verified = [k for k in shared if a[k]["verified"] and b[k]["verified"]]
    attempt_diffs = [a[k]["attempts"] - b[k]["attempts"] for k in both_verified]
    return {"method": method, "baseline": baseline, "pairs": len(shared),
            "blocked_pairs": len(matched) - len(shared),
            "verified_rate_difference_pp": (100 * (only_method - only_baseline) / len(shared)
                                            if shared else None),
            "costs": {field: _cost(a, b, shared, field)
                      for field in ("attempts", "prompt_tokens", "output_tokens")},
            "unpaired_trials": len(set(a) ^ set(b)),
            "verified_only_method": only_method, "verified_only_baseline": only_baseline,
            "verified_both": len(both_verified),
            "verified_neither": len(shared) - only_method - only_baseline - len(both_verified),
            "mcnemar_exact_p": mcnemar_exact(only_method, only_baseline),
            "mean_attempt_difference_when_both_verified":
                sum(attempt_diffs) / len(attempt_diffs) if attempt_diffs else None}


def contrasts(rows: Sequence[dict], pairs: Sequence[tuple] | None = None) -> dict:
    methods = {r["method"] for r in rows}
    if pairs is None:
        matrix_names = {m for p in MATRIX_CONTRASTS for m in p[:2]}
        pairs = MATRIX_CONTRASTS if methods & matrix_names else DEFAULT_CONTRASTS
    results = []
    for method, baseline, component in pairs:
        if method in methods and baseline in methods:
            results.append({"component": component, **paired(rows, method, baseline)})
    needed = min_pairs_for_significance()
    most_pairs = max((c["pairs"] for c in results), default=0)
    return {"per_method": per_method(rows), "contrasts": results,
            "min_discordant_pairs_for_p_below_0.05": needed,
            "power_note": (f"With {most_pairs} paired trials at most, no contrast can reach p < 0.05: "
                           f"at least {needed} discordant pairs, all in one direction, are needed."
                           if most_pairs < needed else
                           f"A contrast needs at least {needed} discordant pairs in one direction to reach p < 0.05.")}

"""Alignment of legacy and target descriptions of the same concept.

CLIP trains two encoders so that an image and its caption are closer to each
other than to any other caption in the batch, and it is evaluated by asking
whether the true partner is the nearest one. The same evaluation applies to a
migration without any training: each concept has a legacy binding and a target
binding, each described in text. Score every legacy description against every
target description. If the true target is the nearest, a similarity search
could have proposed the mapping. If it is far down the ranking, the two sides
describe the concept in different terms and similarity alone would mislead.

That rank is a direct, per-concept measure of the "semantic gap" in RQ2, and
grouping it by mapping type gives RQ3 a coupling-related covariate that does
not depend on any model run.

The scorer is pluggable. LexicalScorer needs nothing beyond the repository.
semantic.SentenceEmbedder has the same `scores(query, docs)` method, so the
pinned neural embedder can be passed in where its files are available. Report
which one was used: the numbers are not comparable across scorers.
"""
from __future__ import annotations

import collections
import json

import yaml
import pathlib
from typing import Any

from plaimera.stages.retrieve.a03_retriever import Bm25, cosine, tokenize, trigrams


class LexicalScorer:
    """BM25 over identifier-split tokens plus character-trigram cosine, equally weighted."""
    name = "lexical (BM25 + trigram cosine)"

    def scores(self, query: str, docs: dict) -> dict:
        bm = Bm25(docs).score(tokenize(query))
        top = max(bm.values()) if bm else 1.0
        q3 = trigrams(query)
        return {i: 0.5 * bm.get(i, 0.0) / top + 0.5 * cosine(q3, trigrams(t)) for i, t in docs.items()}


def binding_pairs(knowledge: dict, legacy_platform: str, target_platform: str) -> list:
    """(concept, mapping type, legacy text, target text) for concepts bound on both platforms."""
    types = {c["id"]: c.get("mapping_type", "UNKNOWN") for c in knowledge.get("concepts", [])}
    text = collections.defaultdict(dict)
    for b in knowledge.get("bindings", []):
        described = " ".join([b.get("text", "")] + list(b.get("realization", [])))
        text[b["concept"]][b["platform"]] = described
    return [(c, types.get(c, "UNKNOWN"), sides[legacy_platform], sides[target_platform])
            for c, sides in text.items() if legacy_platform in sides and target_platform in sides]


def alignment(pairs: list, scorer: Any = None) -> dict:
    """Rank of the true target description for each legacy description."""
    scorer = scorer or LexicalScorer()
    targets = {concept: target for concept, _, _, target in pairs}
    rows = []
    for concept, mapping_type, legacy, _ in pairs:
        scores = scorer.scores(legacy, targets)
        order = sorted(scores, key=lambda c: (-scores[c], c))
        rank = order.index(concept) + 1
        best_other = max((s for c, s in scores.items() if c != concept), default=0.0)
        rows.append({"concept": concept, "type": mapping_type, "rank": rank,
                     "score": round(scores[concept], 4), "margin": round(scores[concept] - best_other, 4),
                     "nearest": order[0]})
    groups: dict = collections.defaultdict(list)
    for r in rows:
        groups[r["type"]].append(r)
    summarize = lambda rs: {"concepts": len(rs), "top1": sum(r["rank"] == 1 for r in rs),
                            "top1_rate": sum(r["rank"] == 1 for r in rs) / len(rs),
                            "mrr": sum(1 / r["rank"] for r in rs) / len(rs),
                            "mean_margin": sum(r["margin"] for r in rs) / len(rs)}
    return {"scorer": getattr(scorer, "name", None) or getattr(scorer, "info", {}).get("model", "unknown"),
            "chance_top1_rate": 1 / len(rows) if rows else None,
            "overall": summarize(rows) if rows else None,
            "by_mapping_type": {t: summarize(rs) for t, rs in sorted(groups.items())},
            "rows": sorted(rows, key=lambda r: (-r["rank"], r["concept"]))}


def case_alignment(case_dir: Any, scorer: Any = None) -> dict:
    """Alignment for a case directory, read from the case descriptor and its knowledge file."""
    case_dir = pathlib.Path(case_dir)
    path = case_dir / "case.yaml"
    spec = (yaml.safe_load(path.read_text()) if path.is_file()
            else json.loads((case_dir / "case.json").read_text()))
    knowledge = json.loads((case_dir / spec.get("knowledge", "knowledge.json")).read_text())
    legacy, target = spec["legacy"]["platform"], spec["target"]["platform"]
    return {"legacy": legacy, "target": target,
            **alignment(binding_pairs(knowledge, legacy, target), scorer)}

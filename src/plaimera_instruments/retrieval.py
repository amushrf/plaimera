"""Retrieval instruments (RAG workshop): did the evidence a step needs reach the prompt?

A3 packs a step's mandatory evidence first in graphrag mode, so recall of that
evidence is 1 by construction there. The measure becomes informative for the
text_rag and none modes, where nothing is mandatory: it shows how much of what
the graph knows to be necessary a plain retriever finds by ranking alone. That
separates a retrieval failure from a generation failure (RQ2).

    gold_evidence(graph, step_id)          the evidence the graph ties to a step
    evidence_metrics(run)                  recall and reciprocal rank per attempt
    sufficiency(run)                       does weak retrieval predict rejection?
    rrf_fuse(rankings)                     reciprocal rank fusion
    RrfRetriever                           A3 with rank fusion instead of a weighted sum

RrfRetriever is an optional variant. It is not registered in
a15_evaluation.METHODS and no frozen protocol uses it.
"""
from __future__ import annotations

from typing import Any, Sequence

from plaimera.stages.retrieve.a03_retriever import Bm25, Retriever, cosine, tokenize, trigrams
from .archive_reader import Run, accepted


def gold_evidence(graph: Any, step_id: str) -> list:
    """Node ids the graph marks as necessary for a step.

    OBL:<id>  the obligation node and the documents it is DOCUMENTED_IN
    MAP:<id>  the requirements the concept REQUIRES (the behaviour contract)

    This mirrors Retriever.target_obligations and required_behavior_contract,
    restricted to what can be derived from the step id alone, so it also works
    on an archived graph.
    """
    kind, _, subject = step_id.partition(":")
    out = []
    if kind == "OBL":
        node = f"obligation:{subject}"
        if graph.has(node):
            out.append(node)
            out += [e.dst for e in graph.out_edges(node, ["DOCUMENTED_IN"])]
    elif kind == "MAP":
        out += [e.dst for e in graph.out_edges(f"concept:{subject}", ["REQUIRES"])]
    return list(dict.fromkeys(out))


def recall(gold: Sequence[str], found: Sequence[str]) -> float:
    return len(set(gold) & set(found)) / len(set(gold)) if gold else float("nan")


def reciprocal_rank(gold: Sequence[str], ranked: Sequence[str]) -> float:
    wanted = set(gold)
    return next((1.0 / rank for rank, item in enumerate(ranked, start=1) if item in wanted), 0.0)


def evidence_metrics(run: Run) -> dict:
    """Per attempt: recall of gold evidence in the selected context and in the search seeds."""
    if run.graph is None:
        return {"status": "NOT_RUN", "reason": "the archive has no graph.json"}
    rows = []
    for a in run.attempts:
        ctx = a["context"]
        if ctx is None:
            continue
        gold = gold_evidence(run.graph, a["task"]["step"])
        trace = ctx.get("retrieval") or {}
        selected = [i["id"] for i in ctx.get("items", [])]
        seeds = list(trace.get("seeds") or [])
        rows.append({"n": a["n"], "step": a["task"]["step"], "gold": len(gold),
                     "mandatory_by_construction": bool(trace.get("required")),
                     "recall_selected": recall(gold, selected),
                     "recall_seeds": recall(gold, seeds),
                     "rr_seeds": reciprocal_rank(gold, seeds) if gold else float("nan")})
    scored = [r for r in rows if r["gold"]]
    mean = lambda key: sum(r[key] for r in scored) / len(scored) if scored else float("nan")
    return {"status": "OK", "attempts": len(rows), "with_gold": len(scored),
            "mean_recall_selected": mean("recall_selected"), "mean_recall_seeds": mean("recall_seeds"),
            "mrr_seeds": mean("rr_seeds"),
            "all_mandatory_by_construction": bool(scored) and all(r["mandatory_by_construction"] for r in scored),
            "rows": rows}


def _auc(positive: Sequence[float], negative: Sequence[float]) -> float:
    """Probability that a random positive scores above a random negative (ties count half)."""
    if not positive or not negative:
        return float("nan")
    wins = sum((p > n) + 0.5 * (p == n) for p in positive for n in negative)
    return wins / (len(positive) * len(negative))


def sufficiency(run: Run) -> dict:
    """Relate retrieval strength to first-attempt acceptance.

    Strength of an attempt is the mean score of its ranked (non-mandatory)
    context items. The AUC is the probability that an accepted first attempt
    had stronger retrieval than a rejected one: 0.5 means retrieval strength
    tells nothing, which is the expected result with the RecordedModel, whose
    patches ignore the context.
    """
    accepted_scores, rejected_scores = [], []
    for a in run.attempts:
        if a["task"].get("attempt") != 1 or a["context"] is None or a["feedback"] is None:
            continue
        ranked = [i["score"] for i in a["context"].get("items", []) if not i.get("required")]
        if not ranked:
            continue
        (accepted_scores if accepted(a) else rejected_scores).append(sum(ranked) / len(ranked))
    return {"first_attempts_accepted": len(accepted_scores), "first_attempts_rejected": len(rejected_scores),
            "auc": _auc(accepted_scores, rejected_scores)}


def rrf_fuse(rankings: Sequence[Sequence[str]], k0: int = 60) -> dict:
    """Reciprocal rank fusion: score(d) = sum over rankings of 1 / (k0 + rank of d)."""
    scores: dict = {}
    for ranking in rankings:
        for rank, item in enumerate(dict.fromkeys(ranking), start=1):
            scores[item] = scores.get(item, 0.0) + 1.0 / (k0 + rank)
    return scores


class RrfRetriever(Retriever):
    """A3 with reciprocal rank fusion in hybrid_search.

    A3 combines BM25 and embedding similarity as 0.6 * bm25 / max + 0.4 * similarity.
    The two terms are on unrelated scales and the weights are a tuning choice.
    Rank fusion uses only the positions in the two rankings, so there is no
    weight to choose. The fused scores are divided by their maximum so that
    they stay in (0, 1], the range the rest of A3 adds its distance bonuses to.

    Everything else (scope filter, graph expansion, mandatory packing, budget)
    is inherited unchanged.
    """

    def __init__(self, *args: Any, k0: int = 60, **kwargs: Any):
        super().__init__(*args, **kwargs)
        self.k0 = k0

    def hybrid_search(self, graph: Any, query: str, candidates: list) -> dict:
        docs = {n.id: n.text + " " + str(n.attrs.get("name", "")) for n in candidates}
        bm = Bm25(docs).score(tokenize(query))
        if self.embedder:
            second = {i: s for i, s in self.embedder.scores(query, docs).items() if s > 0}
        else:
            q3 = trigrams(query)
            second = {n.id: s for n in candidates if (s := cosine(q3, trigrams(n.text[:1200]))) > 0}
        order = lambda scores: [i for i, _ in sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))]
        fused = rrf_fuse([order(bm), order(second)], self.k0)
        top = max(fused.values()) if fused else 1.0
        return {i: s / top for i, s in fused.items()}

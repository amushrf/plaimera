"""A3: GraphRAG context retrieval (Retriever.graphrag_retrieve).

    query = build_query(task, feedback)
    seeds = hybrid_search(graph, query)
    nodes = expand_dependencies(graph, seeds, hops=2) + retrieve_procedures(...)
    nodes = filter_by_scope(nodes, task)
    required = target_obligations(graph, task) + required_behavior_contract(task)
    selected = pack_required_first(required, rank_by_relevance(nodes, query), budget)
    require(all_have_provenance(selected))

Hybrid search here is BM25 over identifier-split tokens plus pinned neural embedding similarity in the assembled system. A standalone
retriever without an embedder uses a labeled lexical/trigram fallback. Mandatory items (the step's obligations and the contract
requirements of its concepts) are packed before ranked items; if they alone
exceed the budget, retrieval blocks and asks for a smaller task.
"""
from __future__ import annotations

import collections
import math
import re
from typing import Any, Iterable, Optional

from ...domain.ports import IndexReader
from ...knowledge.csource import functions
from ...domain.models import Context, ContextItem, Task, require, tokens_of

EXPAND_EDGES = ("CALLS", "REALIZES", "BINDS", "DOCUMENTED_IN", "REQUIRES", "TRIGGERS", "MAPS",
                "APPLIES_TO", "VERIFIED_BY")
STOP = {"the", "and", "for", "with", "from", "this", "that", "uint8", "uint16", "uint32", "int",
        "void", "const", "return", "static", "bool", "true", "false", "null", "of", "to", "in",
        "is", "on", "by", "an", "or", "be", "it", "as", "at", "if", "u", "h", "c"}


def tokenize(text: str) -> list:
    parts = re.findall(r"[A-Z]+(?=[A-Z][a-z]|[^A-Za-z]|$)|[A-Z]?[a-z]+|[A-Z]+|\d+", text.replace("_", " "))
    return [p.lower() for p in parts if len(p) > 1 and p.lower() not in STOP]


def trigrams(text: str) -> collections.Counter:
    t = " ".join(tokenize(text))
    return collections.Counter(t[i:i + 3] for i in range(max(0, len(t) - 2)))


class Bm25:
    def __init__(self, docs: dict, k1: float = 1.4, b: float = 0.75):
        self.k1, self.b = k1, b
        self.tf = {i: collections.Counter(tokenize(t)) for i, t in docs.items()}
        self.len = {i: sum(c.values()) for i, c in self.tf.items()}
        self.avg = (sum(self.len.values()) / len(self.len)) if self.len else 1.0
        df = collections.Counter()
        for c in self.tf.values():
            df.update(c.keys())
        n = len(self.tf)
        self.idf = {t: math.log(1 + (n - d + 0.5) / (d + 0.5)) for t, d in df.items()}

    def score(self, query: list) -> dict:
        out = {}
        for i, tf in self.tf.items():
            s = 0.0
            for q in query:
                f = tf.get(q, 0)
                if f:
                    s += self.idf[q] * f * (self.k1 + 1) / (
                        f + self.k1 * (1 - self.b + self.b * self.len[i] / self.avg))
            if s:
                out[i] = s
        return out


def cosine(a: collections.Counter, b: collections.Counter) -> float:
    if not a or not b:
        return 0.0
    dot = sum(v * b.get(k, 0) for k, v in a.items())
    na = math.sqrt(sum(v * v for v in a.values()))
    nb = math.sqrt(sum(v * v for v in b.values()))
    return dot / (na * nb) if na and nb else 0.0


class Retriever:
    def __init__(self, procedures: Any = None, seeds: int = 14, mode: str = "graphrag",
                 max_history: int = 2, embedder=None, study=None):
        """mode: graphrag (A3), text_rag (no graph expansion, documents and code
        only) or none (empty context), for the A15 method comparison."""
        self.embedder = embedder
        self.study = study
        if study is not None:
            require(procedures is None and study["procedures"] is False, "procedure memory disabled in the paired study")
            require(mode == study["retrieval"], "retriever differs from assigned arm")
            if mode != "none":
                require(getattr(embedder, "info", {}).get("model") == study["embedding"],
                        "matrix requires the pinned embedding model")
            seeds = study["retrieval_seeds_per_common_task"]
        self.bm25_weight = study["bm25_weight"] if study else 0.6
        self.semantic_weight = study["semantic_weight"] if study else 0.4
        self.procedures = procedures
        self.n_seeds = seeds
        self.mode = mode
        self.max_history = max_history
        self.last_trace: dict = {}

    # ---- steps of A3 ------------------------------------------------------------------
    @staticmethod
    def build_query(task: Task, feedback: Any, graph: IndexReader) -> str:
        parts = [task.step.subject.replace("_", " "), task.step.mapping_type]
        for ref in task.step.source_refs + task.step.target_refs:
            n = graph.get(ref)
            if n is not None:
                parts.append(n.text)
        for c in task.step.concepts:
            n = graph.get(f"concept:{c}")
            if n is not None:
                parts.append(n.text)
        if feedback is not None and not feedback.scope_passed:
            parts.append(feedback.diagnostics_text())
        return " ".join(parts)

    def hybrid_search(self, graph: IndexReader, query: str, candidates: list) -> dict:
        docs = {n.id: n.text + " " + str(n.attrs.get("name", "")) for n in candidates}
        bm = Bm25(docs).score(tokenize(query))
        top = max(bm.values()) if bm else 1.0
        semantic = self.embedder.scores(query, docs) if self.embedder else {}
        q3 = trigrams(query)
        scores = {}
        for n in candidates:
            s = self.bm25_weight * (bm.get(n.id, 0.0) / top) + self.semantic_weight * (max(0,semantic.get(n.id,0.0)) if self.embedder else cosine(q3, trigrams(n.text[:1200])))
            if s > 0 or self.study is not None:
                scores[n.id] = s
        return scores

    @staticmethod
    def expand_dependencies(graph: IndexReader, seeds: Iterable[str], hops: int = 2, *, study=False) -> dict:
        dist = {s: 0 for s in seeds}
        frontier = list(dist)
        for h in range(1, hops + 1):
            nxt = []
            for node_id in frontier:
                for nb in graph.neighbors(node_id, EXPAND_EDGES):
                    if study and graph.get(nb).type in ("Procedure", "Feature", "Obligation"):
                        continue
                    if nb not in dist:
                        dist[nb] = h
                        nxt.append(nb)
            frontier = nxt
        return dist

    @staticmethod
    def label(graph: IndexReader, node_id: str, task: Task, feedback: Any) -> Optional[str]:
        """filter_by_scope: None drops the node; otherwise its evidence label."""
        n = graph.get(node_id)
        selected = set(task.case.features())
        if n.type == "Feature":
            return None
        if n.type == "Concept":
            feats = [e.src.split(":", 1)[1] for e in graph.in_edges(node_id, ["ENABLES"])]
            return "current" if any(f in selected for f in feats) else None
        if n.type == "Binding":
            pfs = {task.case.spec["legacy"]["platform"], task.case.spec["target"]["platform"]}
            return "current" if n.attrs["platform"] in pfs else None
        failed_rev = feedback.revision if feedback is not None and not feedback.scope_passed else None
        if n.type == "Symbol":
            if n.revision is None or n.revision == task.base_revision:
                return "current"
            if failed_rev and n.revision == failed_rev:
                return "repair_evidence"
            return None
        if n.type in ("TestRun", "Episode"):
            if failed_rev and n.revision == failed_rev:
                return "repair_evidence"
            return "history"
        return "current"

    @staticmethod
    def target_obligations(graph: IndexReader, task: Task, include_dependencies=True) -> list:
        ids = [r for r in task.step.target_refs if r.startswith("obligation:")]
        for d in task.step.depends_on if include_dependencies else ():
            if d.startswith("OBL:"):
                ids.append("obligation:" + d.split(":", 1)[1])
        out = []
        for oid in ids:
            out.append(oid)
            out += [e.dst for e in graph.out_edges(oid, ["DOCUMENTED_IN"])]
        for ref in task.step.source_refs + task.step.target_refs:
            node=graph.get(ref)
            if node is not None and node.type=="Binding":
                out.append(ref)
                out += [e.dst for e in graph.out_edges(ref,["DOCUMENTED_IN"])]
        return list(dict.fromkeys(out))

    @staticmethod
    def required_behavior_contract(graph: IndexReader, task: Task) -> list:
        out = []
        for c in task.step.concepts:
            out += [e.dst for e in graph.out_edges(f"concept:{c}", ["REQUIRES"])]
        return list(dict.fromkeys(out))

    def _item(self, graph: IndexReader, node_id: str, required: bool, score: float,
              label: str) -> ContextItem:
        n = graph.get(node_id)
        text = n.text if len(n.text) <= 2400 else n.text[:2400] + "\n[...]"
        return ContextItem(id=node_id, kind=n.type, text=text, provenance=str(n.prov),
                           required=required, score=round(score, 4), label=label,
                           tokens=tokens_of(text))

    @staticmethod
    def _legacy_source(task):
        """Common task input for both arms, selected by legacy path and symbol only."""
        items = {}
        for binding in task.case.data("knowledge")["bindings"]:
            if (binding["platform"] != task.case.spec["legacy"]["platform"]
                    or binding["concept"] not in task.step.concepts):
                continue
            for src in binding["sources"]:
                path, symbol = src["path"], src["symbol"]
                legacy = task.case.spec["legacy"]
                require(src["tree"] == "firmware" and path in task.case.legacy_project.files
                        and (path.startswith(legacy["build"]["dir"] + "/")
                             or path in legacy["sources"]),
                        f"undeclared legacy input: {path}")
                source = (task.case.legacy_project.root / path).read_text()
                matches = [f for f in functions(source) if f.name == symbol]
                require(len(matches) == 1, f"ambiguous or missing legacy function: {symbol}")
                fn = matches[0]
                text = "\n".join(source.splitlines()[fn.line - 1:fn.end_line])
                key = f"legacy:{path}:{symbol}"
                items[key] = ContextItem(key, "LegacySource", text, f"{path}:L{fn.line}-L{fn.end_line}",
                                         True, 1.0, tokens=tokens_of(text))
        require(items or task.step.kind != "mapping", f"missing source for {task.step.id}")
        return list(items.values())

    def _study_guidance(self, graph, task):
        """Only the full method receives feature choices and triggered requirements."""
        if not self.study["spl_context"]:
            return []
        selected = sorted(set(task.case.features()))
        ids = [f"feature:{f}" for f in selected]
        target = task.case.spec["target"]["platform"]
        for feature in list(ids):
            for edge in graph.out_edges(feature, ["TRIGGERS"]):
                if graph.get(edge.dst).attrs["platform"] == target:
                    ids.append(edge.dst)
        return list(dict.fromkeys(ids))

    # ---- A3 ---------------------------------------------------------------------------
    def graphrag_retrieve(self, graph: IndexReader, task: Task, feedback: Any = None) -> Context:
        self.last_trace = {}
        budget = task.case.token_budget()
        items = self._legacy_source(task) if self.study is not None else []
        used = sum(i.tokens for i in items)
        require(used <= budget, "legacy source exceeds evidence budget")
        if self.mode == "none":
            self.last_trace = {"document_seeds": [], "selected": [i.id for i in items], "tokens": used}
            return Context(items=tuple(items), citations=tuple(i.provenance for i in items),
                           tokens=used, budget=budget)
        if self.study is not None:
            # The common query and corpus cannot depend on a previous patch, feedback or plan.
            # Repair diagnostics are supplied separately by A7 in all arms.
            query = " ".join((task.step.subject, task.step.mapping_type, *task.step.observables))
            pool = sorted(graph.nodes("DocSpan"), key=lambda n: n.id)
            require(len(pool) >= self.n_seeds, "insufficient common document seeds")
        else:
            query = self.build_query(task, feedback, graph)
            pool = [n for n in graph.nodes() if self.label(graph, n.id, task, feedback) is not None]
            if self.mode == "text_rag":
                pool = [n for n in pool if n.type in ("DocSpan", "Symbol", "Requirement")]
        scores = self.hybrid_search(graph, query, pool)
        seeds = sorted(scores, key=scores.get, reverse=True)[:self.n_seeds]
        document_seeds = list(seeds)
        if self.mode == "graphrag":
            seeds += [r for r in task.step.target_refs + task.step.source_refs if graph.has(r)
                      and (self.study is None or graph.get(r).type != "Obligation")]
            seeds += [f"concept:{c}" for c in task.step.concepts]
            dist = self.expand_dependencies(graph, dict.fromkeys(seeds), hops=2, study=self.study is not None)
        else:
            dist = {s: 0 for s in seeds}
        procs = []
        if self.procedures is not None and self.mode == "graphrag":
            procs = [p.id for p in self.procedures.retrieve_procedures(graph, task, feedback)]
            for p in procs:
                dist.setdefault(p, 1)
        labels = {i: self.label(graph, i, task, feedback) for i in dist}
        nodes = [i for i, l in labels.items() if l is not None]

        required = []
        if self.mode == "graphrag":
            required = self.target_obligations(graph, task, include_dependencies=self.study is None)
            required += self.required_behavior_contract(graph, task)
        if self.study is not None:
            required += self._study_guidance(graph, task)
        required = list(dict.fromkeys(required))
        ranked = sorted((i for i in nodes if i not in required),
                        key=lambda i: -(scores.get(i, 0.0) + {0: 1.0, 1: 0.5, 2: 0.25}.get(dist[i], 0.0)
                                        + (0.6 if labels[i] == "repair_evidence" else 0.0)
                                        + (0.5 if i in procs else 0.0)))
        for i in required:
            it = self._item(graph, i, True, 1.0, labels.get(i) or "current")
            items.append(it)
            used += it.tokens
        require(used <= budget, f"mandatory context needs {used} tokens, budget {budget}: "
                                "split the task into smaller steps")
        history = 0
        for i in ranked:
            if labels[i] == "history":
                # Results of other revisions cannot count as evidence for this one;
                # a few stay visible, labelled, as background.
                history += 1
                if history > self.max_history:
                    continue
            it = self._item(graph, i, False, scores.get(i, 0.0), labels[i])
            if used + it.tokens > budget:
                continue
            items.append(it)
            used += it.tokens
        require(all(it.provenance for it in items), "a selected item has no provenance")
        self.last_trace = {"semantic": bool(self.embedder), "query": query, "seeds": seeds, "expanded": len(dist), "procedures": procs,
                           "required": [it.id for it in items if it.required], "selected": [it.id for it in items], "tokens": used}
        if self.study is not None:
            self.last_trace.update(document_seeds=document_seeds, spl_context=self.study["spl_context"])
        return Context(items=tuple(items), citations=tuple(dict.fromkeys(it.provenance for it in items)),
                       tokens=used, budget=budget)

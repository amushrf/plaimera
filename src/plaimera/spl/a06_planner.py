"""A6: SPL-constrained migration planning (MigrationPlanner.plan_migration).

    require(valid_feature_selection); require(supported_by_target)
    require(complete_taxonomy); require(a strategy for every taxonomy type)
    steps = match_legacy_bindings + triggered_target_obligations
    steps = normalize_steps(deduplicate_by_id(steps)); require(steps)
    require(all mappings resolved or approved); require(strategy for each step type)
    dependencies = derive_dependencies; require(resolved); require(acyclic)
    return Plan(topological_order(steps, dependencies), case)

The feature model is evaluated by a small interpreter (architecture v2 calls
A6 one of the method's two interpreters): parents, mandatory children,
alternative and or groups, capability constraints and obligation rules.

Taxonomy completeness depends on the protocol. Revision 4 requires all seven
mapping types to be defined before execution; four are still open (O1). A
protocol with require_complete_taxonomy blocks here until they are defined
and approved. The rehearsal protocol accepts the defined and candidate types
and blocks only if a step needs an open or unaccepted type.
"""
from __future__ import annotations

import collections
import heapq
from typing import Optional

from ..knowledge.graph import TypedGraph
from ..domain.models import Case, MigrationStep, Plan, require


class FeatureModel:
    def __init__(self, data: dict):
        self.features = data["features"]
        self.root = data["root"]
        self.constraints = data.get("constraints", [])
        self.rules = data.get("obligation_rules", [])

    def children(self, name: str) -> list:
        return [f for f, d in self.features.items() if d.get("parent") == name]

    def structural_problems(self, selected: set) -> list:
        problems = []
        unknown = selected - set(self.features)
        if unknown:
            problems.append(f"unknown features {sorted(unknown)}")
        if self.root not in selected:
            problems.append(f"root feature {self.root} not selected")
        for f in selected & set(self.features):
            parent = self.features[f].get("parent")
            if parent and parent not in selected:
                problems.append(f"{f} selected without its parent {parent}")
        for f in selected & set(self.features):
            kids = self.children(f)
            for k in kids:
                if self.features[k].get("kind") == "mandatory" and k not in selected:
                    problems.append(f"mandatory feature {k} of {f} not selected")
            group = self.features[f].get("group")
            chosen = [k for k in kids if k in selected]
            if group == "alternative" and len(chosen) != 1:
                problems.append(f"{f} needs exactly one of {kids}, got {chosen}")
            if group == "or" and not chosen:
                problems.append(f"{f} needs at least one of {kids}")
        return problems

    def capability_problems(self, selected: set, capabilities: set) -> list:
        out = []
        for c in self.constraints:
            if c["feature"] in selected and "requires_capability" in c:
                if c["requires_capability"] not in capabilities:
                    out.append(f"{c['feature']} needs target capability {c['requires_capability']}")
        return out

    def triggered(self, selected: set) -> list:
        return [ob for r in self.rules if r["feature"] in selected for ob in r["triggers"]]


class MigrationPlanner:
    def __init__(self, spl: bool = True):
        """The LLM baseline uses spl=False for a fixed mapping sequence with no
        feature-model checks, every mapping enters the plan, and no obligation
        is triggered (dependencies on obligations are dropped)."""
        self.spl = spl

    def plan_migration(self, graph: TypedGraph, case: Case) -> Plan:
        fm = FeatureModel(graph.feature_model)
        selected = set(case.features())
        legacy_pf = case.spec["legacy"]["platform"]
        target_pf = case.spec["target"]["platform"]
        if not self.spl:
            return self._plan_without_spl(graph, case, legacy_pf, target_pf)
        problems = fm.structural_problems(selected)
        require(not problems, "invalid feature selection: " + "; ".join(problems))
        caps = set(case.spec.get("target_capabilities", ()))
        problems = fm.capability_problems(selected, caps)
        require(not problems, "feature selection not supported by the target: " + "; ".join(problems))
        # transport feature must match the target platform
        tf = case.data("knowledge")["platforms"][target_pf]["transport_feature"]
        require(tf in selected, f"target {target_pf} needs transport feature {tf}")

        types_ = graph.taxonomy["types"]
        if case.protocol.get("require_complete_taxonomy"):
            missing = [t for t, d in types_.items()
                       if not case.accepts_taxonomy_status(d.get("status", "open")) or not d.get("strategy")]
            require(not missing, f"taxonomy incomplete under {case.protocol_id}: {missing} are not "
                                 "defined and approved (open input O1)")
        for t, d in types_.items():
            if d.get("status") != "open":
                require(d.get("strategy"), f"taxonomy type {t} has no strategy")

        steps = self.match_legacy_bindings(graph, selected, legacy_pf, target_pf, case)
        steps += self.triggered_target_obligations(graph, fm, selected, target_pf, case)
        steps = self.normalize_steps(self.deduplicate_by_id(steps), graph, case)
        require(steps, "the plan is empty")
        unresolved = [s.id for s in steps if s.kind == "mapping" and not s.target_refs]
        require(not unresolved, f"mappings without a target binding: {unresolved}")
        for s in steps:
            t = types_.get(s.mapping_type)
            require(t is not None and t.get("status") != "open",
                    f"step {s.id} needs mapping type {s.mapping_type}, which is open (O1)")
            require(case.accepts_taxonomy_status(t["status"]),
                    f"step {s.id}: type {s.mapping_type} has status {t['status']}, not accepted by "
                    f"{case.protocol_id}")
            require(s.mapping_type!="UNSUPPORTED",f"unsupported target mapping: {s.id}")
            case.strategy_for(s.mapping_type)
        ids = {s.id for s in steps}
        dangling = [(s.id, d) for s in steps for d in s.depends_on if d not in ids]
        require(not dangling, f"unresolved dependencies: {dangling}")
        return Plan(self.topological_order(steps), case)

    def _plan_without_spl(self, graph: TypedGraph, case: Case, legacy_pf: str, target_pf: str) -> Plan:
        everything = {n.attrs["name"] for n in graph.nodes("Feature")}
        steps = self.match_legacy_bindings(graph, everything, legacy_pf, target_pf, case)
        require(steps, "the plan is empty")
        for s in steps:
            require(s.mapping_type!="UNSUPPORTED",f"unsupported target mapping: {s.id}")
            case.strategy_for(s.mapping_type)
        ids = {s.subject for s in steps}
        steps = [MigrationStep(**{**s.__dict__, "depends_on": tuple(d for d in s.depends_on if d in ids)})
                 for s in steps]
        steps = self.normalize_steps(steps, graph, case)
        return Plan(self.topological_order(steps), case)

    # ---- helpers -------------------------------------------------------------------
    @staticmethod
    def enabled(graph: TypedGraph, concept_node: str, selected: set) -> bool:
        feats = [e.src for e in graph.in_edges(concept_node, ["ENABLES"])]
        return any(f.split(":", 1)[1] in selected for f in feats)

    def match_legacy_bindings(self, graph: TypedGraph, selected: set, legacy_pf: str,
                              target_pf: str, case: Case) -> list:
        steps = []
        for m in graph.nodes("Mapping"):
            concept = m.attrs["concept"]
            cnode = graph.get(f"concept:{concept}")
            if not self.enabled(graph, cnode.id, selected):
                continue
            legacy = graph.bindings(concept, legacy_pf)
            target = graph.bindings(concept, target_pf)
            if not legacy:
                continue
            steps.append(MigrationStep(
                id=f"MAP:{concept}", kind="mapping", subject=concept, mapping_type=m.attrs["type"],
                concepts=(concept,), observables=tuple(cnode.attrs["observables"]),
                host_checks=tuple(cnode.attrs.get("host_checks", ())),
                depends_on=tuple(cnode.attrs.get("depends_on", ())),
                source_refs=tuple(b.id for b in legacy), target_refs=tuple(b.id for b in target),
                permitted_files=case.permitted_sources()))
        return steps

    def triggered_target_obligations(self, graph: TypedGraph, fm: FeatureModel, selected: set,
                                     target_pf: str, case: Case) -> list:
        steps = []
        for ob in fm.triggered(selected):
            node = graph.get(f"obligation:{ob}")
            require(node is not None, f"triggered obligation {ob} is not in the graph")
            if node.attrs["platform"] != target_pf:
                continue
            # Only reviewed public DocSpans can narrow an SPL obligation.
            # Resolve against actual unique SDK markers, never the verifier rules.
            allowed = case.permitted_sources()
            target = None
            docs = [doc for doc in node.attrs.get("docs", ()) if doc.get("edit_target")]
            if docs:
                require(len(docs) == 1, f"ambiguous edit target for {ob}")
                doc = docs[0]
                integration = case.spec["target"].get("integration_edits")
                catalog = case.get("integration_catalog", {})
                matches = [(file, doc["text"]) for file, anchors in catalog.items()
                           if ("/" + doc["path"]).endswith("/" + file) and doc["text"] in anchors]
                require(integration in allowed and len(matches) == 1,
                        f"public edit target for {ob} must match one permitted SDK marker")
                allowed, target = (integration,), matches[0]
            steps.append(MigrationStep(
                id=f"OBL:{ob}", kind="obligation", subject=ob, mapping_type="OBLIGATION",
                concepts=(), observables=(node.attrs["requirement"],), host_checks=(),
                depends_on=tuple(node.attrs.get("depends_on", ())), source_refs=(),
                target_refs=(node.id,), permitted_files=allowed, integration_target=target))
        return steps

    @staticmethod
    def deduplicate_by_id(steps: list) -> list:
        seen, out = set(), []
        for s in steps:
            if s.id not in seen:
                seen.add(s.id)
                out.append(s)
        return out

    @staticmethod
    def normalize_steps(steps: list, graph: TypedGraph, case: Case) -> list:
        """Dependencies name concepts or obligations; turn them into step ids."""
        by_subject = {s.subject: s.id for s in steps}
        out = []
        for s in steps:
            deps = []
            for d in s.depends_on:
                deps.append(by_subject.get(d, f"?{d}"))
            out.append(MigrationStep(**{**s.__dict__, "depends_on": tuple(deps)}))
        return out

    @staticmethod
    def topological_order(steps: list) -> list:
        """Kahn's algorithm; ties broken by declaration order (obligations
        first, then concepts as listed in knowledge.json). Blocks on a cycle."""
        index = {s.id: i for i, s in enumerate(sorted(
            steps, key=lambda s: (0 if s.kind == "obligation" else 1)))}
        indeg = {s.id: len(s.depends_on) for s in steps}
        users = collections.defaultdict(list)
        for s in steps:
            for d in s.depends_on:
                users[d].append(s.id)
        by_id = {s.id: s for s in steps}
        ready = [(index[i], i) for i, n in indeg.items() if n == 0]
        heapq.heapify(ready)
        order = []
        while ready:
            _, i = heapq.heappop(ready)
            order.append(by_id[i])
            for u in users[i]:
                indeg[u] -= 1
                if indeg[u] == 0:
                    heapq.heappush(ready, (index[u], u))
        require(len(order) == len(steps),
                f"dependency cycle among {[i for i, n in indeg.items() if n > 0]}")
        return order

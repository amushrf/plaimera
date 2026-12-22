"""The typed property graph shared by every algorithm (the blackboard).

Node and edge types follow section 0 of the implementation pseudocode with the
fields revision 4 adds. Every node and edge carries provenance
(artifact, location, extractor, revision). Evidence nodes (TestRun, Episode)
and candidate symbols carry the revision they belong to, so a result from one
revision never counts for another (invariant 3).

All access goes through TypedGraph, which is what the information-hiding check
of architecture v2 asks of the twelve node classes.
"""
from __future__ import annotations

import collections
import copy
import dataclasses
import json
import pathlib
from typing import Any, Iterable, Optional

from ..domain.models import Blocked, require

NODE_TYPES = {"Symbol", "Register", "DocSpan", "Requirement", "Concept", "Binding", "Mapping",
              "Obligation", "BuildArtifact", "TestRun", "Episode", "Procedure", "Feature"}
EDGE_TYPES = {"CALLS", "DEFINES", "ACCESSES_REG", "DOCUMENTED_IN", "REQUIRES", "REALIZES",
              "BINDS", "TRIGGERS", "VERIFIED_BY", "OBSERVED_IN", "MAPS", "ENABLES",
              "APPLIES_TO", "RELATED"}


@dataclasses.dataclass
class Provenance:
    artifact: str
    location: str
    extractor: str
    revision: Optional[str] = None

    def __str__(self) -> str:
        rev = f", {self.revision}" if self.revision else ""
        return f"{self.artifact}:{self.location} ({self.extractor}{rev})"


@dataclasses.dataclass
class Node:
    id: str
    type: str
    text: str
    attrs: dict
    prov: Provenance
    revision: Optional[str] = None      # set on revision-specific facts
    also_from: list = dataclasses.field(default_factory=list)


@dataclasses.dataclass(frozen=True)
class Edge:
    src: str
    dst: str
    type: str
    prov: str
    revision: Optional[str] = None


class TypedGraph:
    def __init__(self, manifest_hash: str = ""):
        self.manifest_hash = manifest_hash
        self._nodes: dict = {}
        self._out: dict = collections.defaultdict(list)
        self._in: dict = collections.defaultdict(list)
        self.taxonomy: dict = {}            # read by A6
        self.feature_model: dict = {}       # read by A6
        self.unresolved: list = []          # calls with no known definition
        self.history: list = []             # candidate revisions indexed

    # ---- construction -------------------------------------------------------------
    def add(self, node_id: str, node_type: str, text: str, prov: Provenance,
            revision: Optional[str] = None, **attrs: Any) -> Node:
        require(node_type in NODE_TYPES, f"unknown node type {node_type}")
        require(prov is not None and prov.artifact, f"node {node_id} has no provenance")
        existing = self._nodes.get(node_id)
        if existing is not None:
            if existing.type != node_type:
                raise Blocked(f"node {node_id} is both {existing.type} and {node_type}")
            existing.also_from.append(str(prov))
            existing.attrs.update({k: v for k, v in attrs.items() if k not in existing.attrs})
            return existing
        node = Node(node_id, node_type, text, dict(attrs), prov, revision)
        self._nodes[node_id] = node
        return node

    def link(self, src: str, dst: str, edge_type: str, prov: str,
             revision: Optional[str] = None) -> None:
        require(edge_type in EDGE_TYPES, f"unknown edge type {edge_type}")
        require(src in self._nodes and dst in self._nodes, f"edge {src} -> {dst}: unknown node")
        e = Edge(src, dst, edge_type, prov, revision)
        if e not in self._out[src]:
            self._out[src].append(e)
            self._in[dst].append(e)

    # ---- queries ------------------------------------------------------------------
    def get(self, node_id: str) -> Optional[Node]:
        return self._nodes.get(node_id)

    def has(self, node_id: str) -> bool:
        return node_id in self._nodes

    def nodes(self, node_type: Optional[str] = None) -> list:
        return [n for n in self._nodes.values() if node_type is None or n.type == node_type]

    def out_edges(self, node_id: str, edge_types: Optional[Iterable[str]] = None) -> list:
        types_ = set(edge_types) if edge_types else None
        return [e for e in self._out.get(node_id, []) if types_ is None or e.type in types_]

    def in_edges(self, node_id: str, edge_types: Optional[Iterable[str]] = None) -> list:
        types_ = set(edge_types) if edge_types else None
        return [e for e in self._in.get(node_id, []) if types_ is None or e.type in types_]

    def neighbors(self, node_id: str, edge_types: Optional[Iterable[str]] = None) -> list:
        out = [e.dst for e in self.out_edges(node_id, edge_types)]
        inn = [e.src for e in self.in_edges(node_id, edge_types)]
        return list(dict.fromkeys(out + inn))

    @property
    def concept_ids(self) -> set:
        """Read by A14."""
        return {n.attrs["concept"] for n in self.nodes("Concept")}

    def bindings(self, concept: str, platform: Optional[str] = None) -> list:
        return [n for n in self.nodes("Binding") if n.attrs["concept"] == concept
                and (platform is None or n.attrs["platform"] == platform)]

    def obligations(self, platform: Optional[str] = None) -> list:
        return [n for n in self.nodes("Obligation")
                if platform is None or n.attrs["platform"] == platform]

    def mapping(self, concept: str) -> Optional[Node]:
        return self.get(f"mapping:{concept}")

    def procedures_for(self, concepts: Iterable[str]) -> list:
        wanted = {f"concept:{c}" for c in concepts}
        out = []
        for p in self.nodes("Procedure"):
            if any(e.dst in wanted for e in self.out_edges(p.id, ["APPLIES_TO"])):
                out.append(p)
        return out

    def symbols(self, side: str, revision: Optional[str] = None) -> list:
        return [n for n in self.nodes("Symbol") if n.attrs.get("side") == side
                and (revision is None or n.revision in (None, revision))]

    # ---- revision-stamped evidence (A1) ---------------------------------------------
    def index_candidate(self, snapshot: Any, parse: Any) -> None:
        """Add the candidate's permitted sources as TARGET symbols stamped with its
        revision. Older revisions stay in the graph as history."""
        if snapshot.revision in self.history:
            return
        self.history.append(snapshot.revision)
        parse(self, snapshot)

    def record(self, revision: str, feedback: Any, steps: Iterable[str] = ()) -> None:
        """Store each check result as a TestRun of this revision and link the
        mappings in scope to it (VERIFIED_BY, stamped with the revision)."""
        for r in feedback.results:
            node_id = f"testrun:{revision}:{r.stage.value}:{len(self.nodes('TestRun'))}"
            text = f"{r.stage.value} {r.status.value} on {revision}: " + "; ".join(r.diagnostics)[:600]
            self.add(node_id, "TestRun", text, Provenance("verifier", r.stage.value, "A2", revision),
                     revision=revision, stage=r.stage.value, status=r.status.value,
                     scope=list(r.scope) if r.scope is not None else None,
                     diagnostics=list(r.diagnostics))
            for step_id in steps:
                subject = step_id.split(":", 1)[1]
                for owner in (f"mapping:{subject}", f"obligation:{subject}"):
                    if self.has(owner):
                        self.link(owner, node_id, "VERIFIED_BY", f"A2 {r.stage.value}", revision)
        for ep in feedback.episodes:
            node_id = f"episode:{ep.id}"
            self.add(node_id, "Episode", f"{ep.scenario} trial {ep.trial} {ep.status.value} on {revision}",
                     Provenance(str(ep.trace) if ep.trace else "rig", ep.scenario, "A9", revision),
                     revision=revision, scenario=ep.scenario, status=ep.status.value,
                     origin=ep.origin)

    # ---- copies and output ---------------------------------------------------------
    def copy(self) -> "TypedGraph":
        return copy.deepcopy(self)

    def stats(self) -> dict:
        counts = collections.Counter(n.type for n in self._nodes.values())
        edges = collections.Counter(e.type for es in self._out.values() for e in es)
        return {"nodes": dict(sorted(counts.items())), "edges": dict(sorted(edges.items())),
                "unresolved_calls": len(self.unresolved), "candidate_revisions": len(self.history)}

    def to_json(self, path: pathlib.Path) -> None:
        data = {"manifest_hash": self.manifest_hash, "stats": self.stats(),
                "nodes": [{"id": n.id, "type": n.type, "text": n.text, "attrs": n.attrs,
                           "prov": str(n.prov), "revision": n.revision, "also_from": n.also_from}
                          for n in self._nodes.values()],
                "edges": [dataclasses.asdict(e) for es in self._out.values() for e in es]}
        pathlib.Path(path).write_text(json.dumps(data, indent=1, default=str) + "\n")

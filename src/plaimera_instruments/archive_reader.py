"""Read a run archive written by artifacts.EvidenceArchive, without touching it.

    run = load_run("runs/demo/migration-2026...")
    run.plan["steps"], run.attempts[0]["task"], run.graph.get("concept:ADD_GATT_SERVICE")

Only files that the archive writes are read: plan.json, outcome.json,
graph.json and attempts/NN-STEP-aK/{task,context,feedback,candidate}.json.
"""
from __future__ import annotations

import collections
import dataclasses
import json
import pathlib
from typing import Any, Iterable, Optional


@dataclasses.dataclass(frozen=True)
class ArchivedNode:
    id: str
    type: str
    text: str
    attrs: dict
    revision: Optional[str] = None


@dataclasses.dataclass(frozen=True)
class ArchivedEdge:
    src: str
    dst: str
    type: str


class ArchivedGraph:
    """Read-only view of graph.json with the query methods the instruments use."""

    def __init__(self, data: dict):
        self._nodes = {n["id"]: ArchivedNode(n["id"], n["type"], n.get("text", ""), n.get("attrs") or {},
                                             n.get("revision")) for n in data.get("nodes", [])}
        self._out, self._in = collections.defaultdict(list), collections.defaultdict(list)
        for e in data.get("edges", []):
            edge = ArchivedEdge(e["src"], e["dst"], e["type"])
            self._out[edge.src].append(edge)
            self._in[edge.dst].append(edge)

    def get(self, node_id: str) -> Optional[ArchivedNode]:
        return self._nodes.get(node_id)

    def has(self, node_id: str) -> bool:
        return node_id in self._nodes

    def nodes(self, node_type: Optional[str] = None) -> list:
        return [n for n in self._nodes.values() if node_type is None or n.type == node_type]

    def out_edges(self, node_id: str, edge_types: Optional[Iterable[str]] = None) -> list:
        types = set(edge_types) if edge_types else None
        return [e for e in self._out.get(node_id, []) if types is None or e.type in types]

    def in_edges(self, node_id: str, edge_types: Optional[Iterable[str]] = None) -> list:
        types = set(edge_types) if edge_types else None
        return [e for e in self._in.get(node_id, []) if types is None or e.type in types]

    def __len__(self) -> int:
        return len(self._nodes)


@dataclasses.dataclass
class Run:
    path: pathlib.Path
    plan: dict
    outcome: dict
    attempts: list            # dicts: n, dir, task, context, feedback, candidate (missing files -> None)
    graph: Optional[ArchivedGraph]

    def step_types(self) -> dict:
        return {s["id"]: s.get("type", "UNKNOWN") for s in self.plan.get("steps", [])}


def _read(path: pathlib.Path) -> Any:
    return json.loads(path.read_text()) if path.is_file() else None


def load_run(run_dir: Any) -> Run:
    path = pathlib.Path(run_dir)
    if not path.is_dir():
        raise FileNotFoundError(f"run archive not found: {path}")
    attempts = []
    attempts_dir = path / "attempts"
    for d in sorted(attempts_dir.iterdir()) if attempts_dir.is_dir() else []:
        task = _read(d / "task.json")
        if task is None:
            continue
        attempts.append({"n": int(d.name.split("-", 1)[0]), "dir": d.name, "task": task,
                         "context": _read(d / "context.json"), "feedback": _read(d / "feedback.json"),
                         "candidate": _read(d / "candidate.json")})
    attempts.sort(key=lambda a: a["n"])
    graph_data = _read(path / "graph.json")
    return Run(path=path, plan=_read(path / "plan.json") or {}, outcome=_read(path / "outcome.json") or {},
               attempts=attempts, graph=ArchivedGraph(graph_data) if graph_data else None)


def accepted(attempt: dict) -> bool:
    """An attempt is accepted when its scoped checks passed and nothing was blocked."""
    fb = attempt.get("feedback")
    return bool(fb and fb.get("scope_passed") and not fb.get("blocked"))

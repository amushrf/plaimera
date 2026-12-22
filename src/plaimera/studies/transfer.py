"""A14: cross-platform transfer assessment (TransferStudy.assess_transfer).

    original_concepts = set(graph.concept_ids); adapted = copy(graph)
    authoring = add_platform_bindings_and_obligations(adapted, new_case)
    coverage = measure_transfer_coverage(adapted, new_case)
    outcome = run_guarded(migrate, new_case, graph=adapted)
    return TransferReport(mapping_coverage, new_concepts, authoring_effort, verification_outcome)

The new platform arrives as a file of bindings, obligations and new concepts
written by an engineer. Structural coverage (how many of the case's concepts
have a binding on the new platform) and verified success are reported
separately: zero new concepts says nothing about whether a migration works.
A new platform needs its own pinned case (SDK, toolchain, harness binding,
rig, criteria); without one the migration is BLOCKED and the report says so.
"""
from __future__ import annotations

import dataclasses
import json
import pathlib
from typing import Any, Optional

from ..knowledge.graph import Provenance
from ..domain.models import Blocked, RunOutcome
from ..stages.evaluate.a14_transfer import score_transfer


@dataclasses.dataclass
class TransferReport:
    platform: str
    mapping_coverage: dict
    new_concepts: list
    authoring_effort: Optional[float]
    verification_outcome: str
    reason: str

    def to_dict(self) -> dict:
        return dataclasses.asdict(self)


class TransferStudy:
    @staticmethod
    def add_platform_bindings_and_obligations(graph: Any, platform: dict) -> dict:
        pid = platform["id"]
        for c in platform.get("new_concepts", []):
            graph.add(f"concept:{c['id']}", "Concept", f"{c['id']}: {c['name']}",
                      Provenance(platform["source"], c["id"], "authoring"), concept=c["id"],
                      observables=c.get("observables", []))
        for b in platform["bindings"]:
            cid = f"concept:{b['concept']}"
            if not graph.has(cid):
                continue
            bid = f"binding:{pid}:{b['concept']}"
            graph.add(bid, "Binding", f"{pid} realizes {b['concept']} with {', '.join(b['realization'])}: "
                      f"{b.get('text', '')}", Provenance(platform["source"], bid, "authoring"),
                      concept=b["concept"], platform=pid, realization=b["realization"],
                      reviewed=b.get("reviewed", False))
            graph.link(cid, bid, "BINDS", platform["source"])
        for o in platform.get("obligations", []):
            graph.add(f"obligation:{o['id']}", "Obligation", f"{o['id']} ({pid}): {o['requirement']}",
                      Provenance(platform["source"], o["id"], "authoring"), platform=pid,
                      **{k: v for k, v in o.items() if k not in ("id", "platform")})
        return {"active_minutes": platform.get("authoring_minutes")}

    @staticmethod
    def measure_transfer_coverage(graph: Any, platform: dict, concepts: list) -> dict:
        bindings = {concept: [b.attrs.get("reviewed", False)
                              for b in graph.bindings(concept, platform["id"])]
                    for concept in concepts}
        return score_transfer(concepts, bindings)

    def assess_transfer(self, graph: Any, platform_file: pathlib.Path, migrate: Any) -> TransferReport:
        platform = json.loads(pathlib.Path(platform_file).read_text())
        original = set(graph.concept_ids)
        adapted = graph.copy()
        authoring = self.add_platform_bindings_and_obligations(adapted, platform)
        coverage = self.measure_transfer_coverage(adapted, platform, sorted(original))
        try:
            outcome = migrate(platform, adapted)
            status, reason = outcome.status.value, outcome.reason
        except Blocked as e:
            status, reason = RunOutcome.REVIEW_REQUIRED.value, f"BLOCKED: {e.reason}"
        return TransferReport(platform=platform["id"], mapping_coverage=coverage,
                              new_concepts=sorted(set(adapted.concept_ids) - original),
                              authoring_effort=authoring["active_minutes"],
                              verification_outcome=status, reason=reason)

"""Registry of the fifteen algorithms: where each one lives and which thesis stage it serves.

The package is laid out by stage, so the A-number no longer says where a file
is. This table is the single index from A1..A15 to module and entry point.
`python3 -m plaimera stage-map` renders it; assets/stage-map.md is that
output and tests/architecture/test_architecture.py fails if the two differ or if an entry
point does not import.

`stage` is the thesis stage the algorithm serves. `module` is where the code
lives, and the two can differ: the graph builder (A5) and the planner (A6)
serve preparation and planning but live in knowledge/ and spl/ because other
stages read their types.
"""
from __future__ import annotations

import dataclasses
import importlib

STAGES = ("prepare", "retrieve", "migrate", "evaluate")
ORCHESTRATION = "orchestration"


@dataclasses.dataclass(frozen=True)
class Component:
    id: str
    stage: str
    module: str            # dotted, relative to the plaimera package
    entry: str             # class or function that implements the algorithm
    summary: str

    def load(self):
        return getattr(importlib.import_module(f"{__package__}.{self.module}"), self.entry)

    @property
    def path(self) -> str:
        return "src/plaimera/" + self.module.replace(".", "/") + ".py"


COMPONENTS = (
    Component("A1", ORCHESTRATION, "pipeline", "MigrationController",
              "Dependency-aware controller, attempt budget, accepted-base and repair lifecycle"),
    Component("A2", "migrate", "stages.migrate.verify.a02_verifier", "Verifier",
              "BUILD, STATIC, HOST_TESTS, BEHAVIOR, TIMING, CONFORMANCE, ROBUSTNESS"),
    Component("A3", "retrieve", "stages.retrieve.a03_retriever", "Retriever",
              "BM25 and neural retrieval, typed expansion, mandatory evidence, context packing"),
    Component("A4", "prepare", "stages.prepare.a04_case", "CasePreparer",
              "Pin inputs, create snapshots, build and acquire the baseline and replay inputs"),
    Component("A5", "prepare", "knowledge.a05_graph_builder", "GraphBuilder",
              "Typed graph of symbols, concepts, bindings, obligations and cited SDK facts"),
    Component("A6", "prepare", "spl.a06_planner", "MigrationPlanner",
              "Feature selection, capabilities, mapping strategies and the obligation DAG"),
    Component("A7", "migrate", "stages.migrate.generate.a07_generator", "Generator",
              "Serialize prompt, call the model, check citations and paths, apply edits to copies"),
    Component("A8", "migrate", "stages.migrate.verify.a08_replay", "ReplayModel",
              "Ordered stateful replay of target-stack interactions with explicit unmodeled transitions"),
    Component("A9", "migrate", "stages.migrate.verify.a09_hil", "HilRunner",
              "Execute episodes on the host-model rig or the physical bench"),
    Component("A10", "migrate", "stages.migrate.verify.a10_behavior", "BehaviorComparator",
              "Comparison of canonical peer events against the frozen legacy baseline"),
    Component("A11", "migrate", "stages.migrate.verify.a11_timing", "TimingAssessor",
              "Episode-level timing extraction and the frozen bootstrap decision rule"),
    Component("A12", "retrieve", "knowledge.a12_procedures", "ProcedureMemory",
              "Capture failure/edit/recheck procedures and retrieve them with provenance"),
    Component("A13", "evaluate", "stages.evaluate.a13_prediction", "score_prediction",
              "Score sealed predictions against observed outcomes"),
    Component("A14", "evaluate", "stages.evaluate.a14_transfer", "score_transfer",
              "Score coverage and reviewed bindings on a target platform"),
    Component("A15", "evaluate", "stages.evaluate.a15_evaluation", "score_trial",
              "Score isolated trial outcomes and independent final-check evidence"),
)

SUPPORT = (
    ("src/plaimera/domain/models.py", "Immutable records every stage exchanges"),
    ("src/plaimera/knowledge/graph.py", "TypedGraph and Provenance, used by A3, A5, A6, A12, A14"),
    ("src/plaimera/knowledge/csource.py", "C scanner used by A2, A5, A13"),
    ("src/plaimera/stages/prepare/acquire.py", "Fetch, attach and pin the external inputs of a case"),
    ("src/plaimera/domain/case_checks.py", "Interface a case implements for its protocol, boards and harness"),
    ("src/plaimera/knowledge/drafting.py", "Draft API mappings for review; never read by the pipeline"),
    ("src/plaimera/knowledge/passages.py", "Citable passages of the documents a case indexes"),
    ("src/plaimera/stages/prepare/pins.py", "Pinned dependency verification used by A4"),
    ("src/plaimera/adapters/toolchain/", "Build cache, ARM and host toolchains, host programs"),
    ("src/plaimera/adapters/bench/", "PhysicalRig: explicit devices, flash, readback, capture"),
    ("src/plaimera/adapters/llm/", "FrozenModel: pinned llama.cpp and Ollama endpoints"),
    ("src/plaimera/adapters/embeddings.py", "SentenceEmbedder: pinned MiniLM ONNX inference"),
    ("src/plaimera/artifacts.py", "EvidenceArchive: immutable run directories"),
    ("src/plaimera/domain/manifest.py", "Versioned run and attempt records"),
    ("src/plaimera/domain/ports.py", "Model, index, toolchain and bench interfaces"),
    ("src/plaimera/prompts/", "Versioned migration prompt and patch schema"),
    ("src/plaimera/studies/", "A13–A15 orchestration and evidence collection"),
    ("src/plaimera/system.py", "Assembly: wires adapters, stages and the controller for one case"),
    ("src/plaimera/cli.py", "Command line entry points"),
    ("src/plaimera_instruments/", "Read-only measurements over run archives, outside the pipeline"),
)


def by_id(component_id: str) -> Component:
    for c in COMPONENTS:
        if c.id == component_id:
            return c
    raise KeyError(component_id)


def stage_map() -> str:
    """The registry as markdown. assets/stage-map.md holds exactly this text."""
    lines = [
        "# 08 Stage map",
        "",
        "Generated by `python3 -m plaimera stage-map --write`. Edit `src/plaimera/registry.py`, not this file.",
        "",
        "The four stages are Prepare, Retrieve, Migrate and Evaluate. The first three form the migration "
        "pipeline. Prepare pins the case artifacts and plans the migration. Retrieve assembles cited "
        "evidence for a step. Migrate generates and verifies a patch. A1 repeats Retrieve and Migrate "
        "within the attempt budget. Evaluate compares methods in separate studies.",
        "",
        "## Algorithms by stage",
        "",
        "| Stage | Algorithm | Entry point | Module | Responsibility |",
        "| --- | --- | --- | --- | --- |",
    ]
    order = {s: n for n, s in enumerate((ORCHESTRATION,) + STAGES)}
    for c in sorted(COMPONENTS, key=lambda c: (order[c.stage], int(c.id[1:]))):
        lines.append(f"| {c.stage} | {c.id} | `{c.entry}` | `{c.path}` | {c.summary} |")
    lines += ["", "## Supporting modules", "", "| Module | Role |", "| --- | --- |"]
    lines += [f"| `{path}` | {role} |" for path, role in SUPPORT]
    return "\n".join(lines) + "\n"

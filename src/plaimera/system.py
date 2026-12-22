"""Assembly of the whole system: one place that wires the algorithms,
adapters and records together for a case and a protocol.

    case     = A4 load (pin, freeze protocol, snapshots)
    case     = A4 prepare_case (legacy build, baseline episodes, replay model)
    outcome  = A1 migrate (A5 graph, A6 plan, then A3 -> A7 -> A2 per attempt)
"""
from __future__ import annotations

import dataclasses
import pathlib
from typing import Any, Optional

from .pipeline import MigrationController
from .stages.migrate.verify.a02_verifier import Verifier
from .stages.retrieve.a03_retriever import Retriever
from .stages.prepare.a04_case import CasePreparer
from .stages.prepare.acquire import artifact_identity
from .knowledge.a05_graph_builder import GraphBuilder
from .spl.a06_planner import MigrationPlanner
from .adapters.llm import FrozenModel, RecordedModel
from .stages.migrate.generate.a07_generator import Generator
from .stages.migrate.verify.a09_hil import HilRunner
from .adapters.bench.host import HostModelRig
from .adapters.bench import PhysicalRig
from .stages.migrate.verify.a10_behavior import BehaviorComparator
from .stages.migrate.verify.a11_timing import TimingAssessor
from .knowledge.a12_procedures import ProcedureMemory
from .adapters.toolchain import BuildCache, HostPrograms, Toolchain
from .artifacts import EvidenceArchive
from .domain.case_checks import load_checks
from .domain.models import Case, require


@dataclasses.dataclass
class System:
    case: Case
    toolchain: Toolchain
    programs: HostPrograms
    verifier: Verifier
    preparer: CasePreparer
    builder: GraphBuilder
    planner: MigrationPlanner
    retriever: Retriever
    generator: Generator
    procedures: ProcedureMemory
    behavior: BehaviorComparator
    archive: EvidenceArchive

    def prepare(self) -> Case:
        self.case = self.preparer.prepare_case(self.case, self.behavior.freeze_baseline)
        return self.case

    def controller(self) -> MigrationController:
        return MigrationController(self.builder, self.planner, self.retriever, self.generator,
                                   self.verifier, self.archive)


def assemble(case_dir: pathlib.Path, protocol: str, workdir: pathlib.Path,
             ollama: Optional[str] = None, ollama_model: str = "qwen3:8b",
             retrieval_mode: str = "graphrag", sanitize: bool = True, model_config=None, seed=None, rig_config=None,
             archive_root: Optional[pathlib.Path] = None, replay_run: Optional[pathlib.Path] = None) -> System:
    case_dir = pathlib.Path(case_dir).resolve()
    workdir = pathlib.Path(workdir).resolve()
    workdir.mkdir(parents=True, exist_ok=True)
    spec = CasePreparer.load_spec(case_dir)
    vendor = (case_dir / spec["root"] / spec["vendor"]).resolve()
    cache = BuildCache(workdir, vendor, artifact_identity(case_dir, spec))
    checks = load_checks(case_dir, spec)
    builds = {spec[side]["platform"]: spec[side]["build"] for side in ("legacy", "target")}
    toolchain = checks.make_toolchain(cache, sanitize) or Toolchain(cache, builds, sanitize=sanitize)
    programs = checks.make_programs(cache) or HostPrograms(cache)
    if ollama:
        from .domain.models import Blocked
        raise Blocked("Use a pinned --model-config for a real model")
    model: Any = RecordedModel(case_dir / spec["model"]["path"])
    require(model_config is None or replay_run is None, "choose either live generation or response replay")
    if model_config:
        model = FrozenModel(model_config, seed)
    if replay_run is not None:
        from .adapters.llm.replay import ReplayModel
        model = ReplayModel(replay_run)
    import json
    from .adapters.embeddings import SentenceEmbedder
    embedder=SentenceEmbedder((case_dir / spec["root"]).resolve()/"models/minilm") if spec.get("embedding") else None
    proto = CasePreparer.load_protocol(case_dir, protocol)
    if proto["rig"] == "host_model":
        rig: Any = HostModelRig(toolchain, programs, checks)
    else:
        config = json.loads(pathlib.Path(rig_config).read_text()) if rig_config else {}
        rig = checks.make_physical_rig(config, toolchain) or PhysicalRig(config, toolchain=toolchain)
    hil = HilRunner()
    contract = json.loads((case_dir / spec["contract"]).read_text())
    behavior = checks.make_behavior(contract) or BehaviorComparator()
    verifier = Verifier(toolchain, programs, hil, behavior, TimingAssessor())
    preparer = CasePreparer(hil=hil, verifier=verifier)
    case = preparer.load(case_dir, protocol, workdir, toolchain=toolchain, model=model, rig=rig)
    procedures = ProcedureMemory()
    return System(case=case, toolchain=toolchain, programs=programs, verifier=verifier,
                  preparer=preparer, builder=GraphBuilder(), planner=MigrationPlanner(),
                  retriever=Retriever(procedures, mode=retrieval_mode, embedder=embedder), generator=Generator(model),
                  procedures=procedures, behavior=behavior,
                  archive=EvidenceArchive(archive_root if archive_root is not None else workdir / "runs"))

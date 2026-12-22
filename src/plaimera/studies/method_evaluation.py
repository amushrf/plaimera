"""A15: controlled method evaluation (MethodEvaluation.evaluate_methods).

    require(protocol.frozen)
    for task, method, seed in randomized_trials(tasks, methods, protocol):
        case = fresh_isolated_case(task, protocol, seed)
        outcome = run_guarded(method, case)
        judgment = independent_final_check(outcome, case)
        rows.append(measure_trial(outcome, judgment, case))
    return summarize_methods(rows)

The paired study compares LLM-only migration with GraphRAG and SPL together.
The citation guard applies to every method.
Every trial gets its own work directory, snapshot store and build cache. The
independent final check verifies the candidate against the case without the
arm's plan, then runs a bench scenario held out from repair.

With the RecordedModel the patches do not depend on the context, so a run of
this study checks the accounting and isolation, not the methods. Differences
it shows come from the plan (whether obligations are in it) and from the
citation guard, never from generation quality.
"""
from __future__ import annotations

import json
import os
import pathlib
import random
import time
import uuid
from typing import Any

from ..stages.prepare.a04_case import CasePreparer
from .ledger import append_row, atomic_json, evaluation_lock, read_ledger, study_header
from .design import matrix_settings
from ..stages.retrieve.a03_retriever import Retriever
from ..spl.a06_planner import MigrationPlanner
from ..stages.migrate.generate.a07_generator import Generator
from ..domain.models import Blocked, CodeSnapshot, RunOutcome, require, thaw

from ..stages.evaluate.a15_evaluation import BlockedTrial, FinalJudgment, score_trial, summarize_methods


METHODS = {
    "llm_only": {"retrieval": "none", "spl": False, "require_citations": True},
    "text_rag": {"retrieval": "text_rag", "spl": False, "require_citations": True},
    "graphrag": {"retrieval": "graphrag", "spl": False, "require_citations": True},
    "graphrag_spl": {"retrieval": "graphrag", "spl": True, "require_citations": True},
}


class MethodEvaluation:
    def __init__(self, assemble: Any, design=None):
        self.design = design
        self.settings = METHODS
        self.assemble = assemble          # system.assemble

    measure_trial = staticmethod(score_trial)

    @staticmethod
    def randomized_trials(tasks: list, methods: list, seeds: list) -> list:
        trials = [(t, m, s) for t in tasks for m in methods for s in seeds]
        random.Random(sum(seeds)).shuffle(trials)
        return trials

    def run_method(self, system: Any, method: str) -> Any:
        cfg = self.settings[method]
        system.retriever = Retriever(system.procedures if self.design is None else None,
                                     mode=cfg["retrieval"], embedder=system.retriever.embedder,
                                     study=cfg if self.design is not None else None)
        system.planner = MigrationPlanner(spl=cfg["spl"])
        system.generator = Generator(system.case.model, require_citations=cfg["require_citations"],
                                     include_strategy=self.design is None or cfg["spl_context"])
        case = system.prepare()
        return system.controller().migrate(case, label=f"trial-{method}")

    @staticmethod
    def independent_final_check(system: Any, outcome: Any) -> FinalJudgment:
        if outcome is None or isinstance(outcome, BlockedTrial) or outcome.status != RunOutcome.VERIFIED:
            return {"status": "NOT_RUN", "reason": "no verified candidate"}
        case = system.case
        snap_dir = pathlib.Path(case.workdir) / "snapshots" / outcome.revision / "firmware"
        if not snap_dir.is_dir():
            return {"status": "BLOCKED", "reason": "final candidate snapshot missing"}
        platform = case.target_project.platform
        revision, files = CodeSnapshot.identity(snap_dir, case.manifest.hash, platform)
        if revision != outcome.revision:
            return {"status": "BLOCKED", "reason": "final candidate snapshot does not match its revision",
                    "revision": outcome.revision}
        snap = CodeSnapshot(snap_dir, revision, platform, files)
        # Full software scope without the plan checks every case obligation,
        # including obligations the arm never scheduled.
        out = pathlib.Path(case.workdir) / "final_check"
        judge = case.with_fields(workdir=out)
        feedback = system.verifier.verify(snap, judge, hardware=False)
        judgment = {"revision": snap.revision, "verification": thaw(feedback.to_dict())}
        if not feedback.scope_passed or feedback.blocked:
            return {**judgment, "status": "BLOCKED" if feedback.blocked else "FAIL",
                    "reason": feedback.diagnostics_text()}
        return {**judgment, **case.checks.final_check(system, snap, out)}

    def evaluate_methods(self, case_dir: pathlib.Path, protocol: str, methods: list, seeds: list,
                         workdir: pathlib.Path, model_config=None, archive_root=None) -> dict:
        with evaluation_lock(workdir):
            return self._evaluate_methods(case_dir, protocol, methods, seeds, workdir,
                                          model_config, archive_root)

    def _evaluate_methods(self, case_dir, protocol, methods, seeds, workdir,
                          model_config, archive_root):
        case_dir, workdir = pathlib.Path(case_dir).resolve(), pathlib.Path(workdir).resolve()
        has_spec = any((case_dir / f"case.{ext}").is_file() for ext in ("yaml", "json"))
        case_id = CasePreparer.load_spec(case_dir)["id"] if has_spec else case_dir.name
        proto = CasePreparer.load_protocol(case_dir, protocol)
        require(proto.get("frozen") is True, "protocol is not frozen")
        require(methods and len(methods) == len(set(methods)), "methods must be nonempty and unique")
        require(seeds and all(type(s) is int for s in seeds) and len(seeds) == len(set(seeds)),
                "seeds must be nonempty, unique integers")
        if self.design is not None:
            require(protocol == "pilot", "the exploratory matrix requires --protocol pilot")
            require(model_config and pathlib.Path(model_config).is_file(), "matrix requires a live --model-config")
            config = json.loads(pathlib.Path(model_config).read_text())
            require(config.get("backend") == "ollama", "matrix requires the pinned Ollama model")
            model = config.get("model", "")
            self.settings = matrix_settings(self.design, case_id, proto, seeds, model)
            require(methods == list(self.settings), "run both matrix pipelines together")
        for method in methods:
            require(method in self.settings, f"unknown method {method}")
        trials = self.randomized_trials([str(case_dir)], methods, seeds)
        header = study_header(case_dir, proto, protocol, methods, self.settings, seeds, model_config, trials)
        ledger = workdir / "trials.jsonl"
        done = {}
        expected = {(case_id, method, seed) for _, method, seed in trials}
        if ledger.exists():
            prior, saved = read_ledger(ledger, recover=True)
            require(prior == header,
                    f"{ledger} has different study inputs, methods, seeds, environment or model; use a new --workdir")
            for row in saved:
                key = (row.get("task"), row.get("method"), row.get("seed"))
                require(key in expected and key not in done, "unexpected or duplicate trial in journal")
                done[key] = row
        else:
            append_row(ledger, {"header": header})
        rows = []
        for task, method, seed in trials:
            key = (case_id, method, seed)
            if key in done:
                rows.append(done[key])
                continue
            wd = workdir / f"{case_dir.name}-{method}-s{seed}"
            if wd.exists():
                wd.rename(wd.with_name(wd.name + ".interrupted-" + uuid.uuid4().hex[:8]))
            t0 = time.perf_counter()
            system, outcome, blocked_stage = None, None, "assembly"
            try:
                system = self.assemble(pathlib.Path(task), protocol, wd, model_config=model_config,
                                       seed=seed, archive_root=archive_root)
                blocked_stage = "preparation_or_migration"
                outcome = self.run_method(system, method)
            except Blocked as exc:
                outcome = BlockedTrial(exc.reason)
            try:
                judgment = self.independent_final_check(system, outcome)
            except Blocked as exc:
                blocked_stage = "independent_final_check"
                judgment = {"status": "BLOCKED", "reason": exc.reason}
            row = self.measure_trial(case_id, method, seed, outcome, judgment,
                                     time.perf_counter() - t0)
            archive = getattr(outcome, "archive", None)
            if archive is None and system is not None:
                archive = getattr(getattr(system, "archive", None), "run_dir", None)
            row["accepted_patches"] = sum(bool(attempt.get("accepted"))
                                          for attempt in getattr(outcome, "summary", {}).get("attempts", []))
            checks = getattr(outcome, "summary", {}).get("prechecks", [])
            row["preverified_scopes"] = sum(bool(check["passed"]) for check in checks)
            row["precheck_failures"] = sum(not check["passed"] and not check["blocked"] for check in checks)
            row.update({"trial_workdir": str(wd.relative_to(workdir)),
                        "archive": os.path.relpath(pathlib.Path(archive).resolve(), workdir) if archive else None,
                        "model_origin": "live" if model_config else "recorded",
                        "evidence_origin": getattr(outcome, "evidence_origin", "none"),
                        "evidence_level": "HOST_VALIDATED" if row["verified"] and proto.get("rig") == "host_model"
                        else "VERIFIED" if row["verified"] else "BLOCKED" if row["blocked"] else "REVIEW_REQUIRED"})
            preparation = wd / "legacy_build.json"
            if preparation.is_file():
                build = json.loads(preparation.read_text())
                logs = build.get("evidence", {}).get("logs", {})
                row["legacy_build"] = {"status": build["status"],
                                       "record": os.path.relpath(preparation, workdir),
                                       "logs": {key: os.path.relpath(path, workdir) for key, path in logs.items()},
                                       "failed_component": build.get("evidence", {}).get("failed_component")}
                if build["status"] != "PASS":
                    blocked_stage = "legacy_build"
            if isinstance(outcome, BlockedTrial) and archive is None:
                row["generation_calls"] = 0
            if row["blocked"]:
                row["blocked_stage"] = blocked_stage
                if judgment["status"] == "BLOCKED" and judgment.get("reason"):
                    row["migration_reason"] = row["reason"]
                    row["reason"] = judgment["reason"]
            append_row(ledger, row)
            rows.append(row)
        result = {"rows": rows, "summary": summarize_methods(rows),
                  "scheduled_trials": len(trials), "completed_trials": len(rows),
                  "missing_trials": len(trials) - len(rows),
                  "note": ("Exploratory live-model integration; no physical acceptance or method superiority is established."
                           if model_config else "RecordedModel diagnostic; patches ignore context and cannot compare generation quality.")}
        if self.design is not None:
            result["design"] = self.design
            result["trial_seeds"] = seeds
        atomic_json(workdir / "method_evaluation.json", result)
        return result

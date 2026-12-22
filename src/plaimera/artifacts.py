"""EvidenceArchive: the proposed home of A1's archive_result() (architecture v2).

Every end state is archived, success or not: each attempt's task, retrieved
context, prompt, patch, model configuration, candidate revision and diff,
feedback with its diagnostics, logs and artifact hashes, and the final graph.
archive_result returns the Outcome record.
"""
from __future__ import annotations

import dataclasses
import hashlib
import json
import difflib
import pathlib
import shutil
import tempfile
import time
import uuid
import re
from typing import Any, Optional

from .domain.manifest import AttemptRecord, EvidenceRef, RunManifest
from .domain.models import CodeSnapshot, Outcome, RunOutcome, Stage, require, sha256_file, thaw, to_json


def make_snapshot(src_firmware: pathlib.Path, overlays: dict, platform: str, manifest_hash: str,
                  store: pathlib.Path, parent: Optional[str] = None,
                  patch_errors: tuple = ()) -> CodeSnapshot:
    """Copy a firmware source tree (no build outputs), apply overlays
    {relative path: bytes}, and file it under its revision."""
    store.mkdir(parents=True, exist_ok=True)
    tmp = pathlib.Path(tempfile.mkdtemp(dir=store, prefix="tmp-"))
    tree = tmp / "firmware"
    shutil.copytree(src_firmware, tree, ignore=shutil.ignore_patterns("build", "__pycache__"))
    for rel, data in overlays.items():
        require(not pathlib.Path(rel).is_absolute() and ".." not in pathlib.Path(rel).parts, "overlay path escapes snapshot")
        p = tree / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data if isinstance(data, bytes) else data.encode())
    revision, files = CodeSnapshot.identity(tree, manifest_hash, platform)
    final = store / revision
    if final.exists():
        shutil.rmtree(tmp)
    else:
        tmp.rename(final)
    return CodeSnapshot(final / "firmware", revision, platform, files, tuple(patch_errors), parent)


def unified_diff(base: CodeSnapshot, cand: CodeSnapshot, files: tuple) -> str:
    out = []
    for rel in files:
        a = (base.root / rel).read_text().splitlines(keepends=True) if (base.root / rel).exists() else []
        b = (cand.root / rel).read_text().splitlines(keepends=True) if (cand.root / rel).exists() else []
        out += difflib.unified_diff(a, b, f"a/{rel}", f"b/{rel}")
    return "".join(out)


def edits_fingerprint(patch):
    if patch is None or "edits" not in patch:
        return None
    canonical = json.dumps(thaw(patch["edits"]), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest()


def failure_kind(candidate, feedback, exchange, blocked):
    """Structured failure attribution; BUILD remains the original verifier gate."""
    first = feedback.first_failure() if feedback is not None else None
    if first is not None:
        if first.stage == Stage.BUILD:
            if candidate is not None and candidate.patch_errors:
                return "patch_rejection"
            if first.status.value == "BLOCKED":
                return "build_environment"
            return first.evidence.get("failure_kind", "build_unclassified")
        return first.stage.value.lower()
    if blocked:
        return "patch_guard" if exchange.get("patch") is not None else "generation_or_retrieval_blocked"
    return None


class EvidenceArchive:
    def __init__(self, root: pathlib.Path):
        self.root = pathlib.Path(root)
        self.run_dir: Optional[pathlib.Path] = None
        self.attempts: list = []
        self.phases: list = []
        self.prechecks: list = []

    def start(self, case: Any, label: str) -> pathlib.Path:
        label=re.sub(r"[^A-Za-z0-9_.-]","_",label)
        self.run_dir = self.root / (label+"-"+time.strftime("%Y%m%dT%H%M%SZ",time.gmtime())+"-"+uuid.uuid4().hex[:8])
        self.run_dir.mkdir(parents=True)
        manifest = RunManifest(case.id, case.manifest.hash, case.manifest.entries, case.manifest.paths)
        (self.run_dir / "manifest.json").write_text(to_json(vars(manifest)))
        for directory in ("attempts", "calls", "binaries", "prechecks"):
            (self.run_dir / directory).mkdir()
        (self.run_dir / "protocol.json").write_text(to_json(case.protocol))
        (self.run_dir / "model.json").write_text(to_json(getattr(case.model, "info", {})))
        (self.run_dir / "rig.json").write_text(to_json(case.rig.describe() if case.rig else {}))
        self.attempts, self.phases, self.prechecks = [], [], []
        return self.run_dir

    def phase(self, name: str) -> None:
        self.phases.append({"phase": name, "at": time.strftime("%H:%M:%S")})

    def record_plan(self, plan: Any) -> None:
        (self.run_dir / "plan.json").write_text(to_json(plan.to_dict()))

    def record_precheck(self, step: Any, code: CodeSnapshot, feedback: Any) -> None:
        """Proof about accepted code, never a generated/accepted model patch."""
        d = self.run_dir / "prechecks" / f"{len(self.prechecks) + 1:02d}-{step.id.replace(':', '_')}"
        d.mkdir()
        (d / "feedback.json").write_text(to_json(feedback.to_dict()))
        self.prechecks.append({
            "step": step.id, "revision": code.revision, "scope": feedback.scope,
            "passed": feedback.scope_passed and not feedback.blocked, "blocked": feedback.blocked,
            "feedback": (d / "feedback.json").relative_to(self.run_dir).as_posix(),
        })

    def record_attempt(self, n: int, task: Any, context: Any, exchange: dict, base: CodeSnapshot,
                       candidate: Optional[CodeSnapshot], feedback: Any, accepted: bool,
                       retrieval: dict, blocked: str = "") -> None:
        patch = exchange.get("patch")
        fingerprint = edits_fingerprint(patch)
        duplicate = next((record["n"] for record in self.attempts
                          if fingerprint is not None and not record["accepted"]
                          and record.get("base_revision") == base.revision and record["step"] == task.step.id
                          and record.get("patch_fingerprint") == fingerprint), None)
        repair_status = "STALLED" if duplicate is not None and not accepted else None
        kind = failure_kind(candidate, feedback, exchange, blocked)
        d = self.run_dir / "attempts" / f"{n:02d}-{task.step.id.replace(':', '_')}-a{task.attempt}"
        d.mkdir(parents=True, exist_ok=True)
        (d / "task.json").write_text(to_json({
            "step": task.step.id, "type": task.step.mapping_type, "attempt": task.attempt,
            "base_revision": task.base_revision, "scope": task.verification_scope,
            "integration_target": getattr(task.step, "integration_target", None)}))
        if context is not None:
            (d / "context.json").write_text(to_json({
                "tokens": context.tokens, "budget": context.budget, "retrieval": retrieval,
                "packing": exchange.get("packing"),
                "items": [{"id": i.id, "kind": i.kind, "label": i.label, "required": i.required,
                           "score": i.score, "tokens": i.tokens, "provenance": i.provenance}
                          for i in context.items]}))
        metadata = {
            "model": exchange.get("model"), "usage": exchange.get("usage", {}),
            "patch": exchange.get("patch"), "packed_ids": exchange.get("packed_ids", []),
            "repair_of": exchange.get("repair_of"), "packing": exchange.get("packing"),
            "generation_invoked": exchange.get("generation_invoked"),
            "base_revision": base.revision, "failure_kind": kind,
            "patch_fingerprint": fingerprint, "duplicate_of_attempt": duplicate,
            "repair_status": repair_status,
            "duplicate_rejection": bool(exchange.get("duplicate_rejection")),
        }
        (d / "metadata.json").write_text(to_json(metadata))
        if exchange.get("prompt"):
            (d / "prompt.txt").write_text(exchange["prompt"])
        if exchange.get("response") is not None:
            (d / "model-response.json").write_text(to_json(exchange["response"]))
        # A prompt-budget rejection is an attempt, but never a model invocation.
        # The fallback supports existing recording adapters without this flag.
        if exchange.get("generation_invoked", bool(exchange.get("prompt") or exchange.get("response"))):
            call = self.run_dir / "calls" / d.name
            call.mkdir()
            for name in ("prompt.txt", "model-response.json", "metadata.json"):
                if (d / name).exists():
                    shutil.copy2(d / name, call / name)
        (d / "patch.json").write_text(to_json({"model": exchange.get("model"),
                                               "strategy": exchange.get("strategy"),
                                               "patch": exchange.get("patch")}))
        if candidate is not None:
            files = task.step.permitted_files
            (d / "candidate.diff").write_text(unified_diff(base, candidate, files))
            (d / "candidate.json").write_text(to_json({
                "revision": candidate.revision, "parent": candidate.parent,
                "patch_errors": candidate.patch_errors}))
        if feedback is not None:
            (d / "feedback.json").write_text(to_json(feedback.to_dict()))
        first = feedback.first_failure() if feedback is not None else None
        self.attempts.append(dataclasses.asdict(AttemptRecord(
            n=n, step=task.step.id, attempt=task.attempt, base_revision=base.revision,
            failure_kind=kind, patch_fingerprint=fingerprint, duplicate_of_attempt=duplicate,
            repair_status=repair_status,
            candidate=candidate.revision if candidate else None, accepted=accepted,
            blocked=blocked or (feedback.blocked if feedback is not None else False),
            result="accepted" if accepted else (blocked or (
                f"{first.stage.value} {first.status.value}: {'; '.join(first.diagnostics)[:300]}"
                if first else "not verified")),
            context_tokens=context.tokens if context is not None else 0,
            prompt_chars=len(exchange.get("prompt", "") or ""),
            prompt_tokens=exchange.get("usage", {}).get("prompt_tokens"),
            output_tokens=exchange.get("usage", {}).get("output_tokens"),
            changed_files=sum(candidate is not None and (candidate.root / r).read_bytes() !=
                              (base.root / r).read_bytes() for r in task.step.permitted_files),
        )))

    def record_final(self, label: str, code: CodeSnapshot, feedback: Any) -> None:
        d = self.run_dir / "final" / label
        d.mkdir(parents=True, exist_ok=True)
        (d / "feedback.json").write_text(to_json(feedback.to_dict()))

    def archive_result(self, status: RunOutcome, code: CodeSnapshot, feedback: Any, graph: Any,
                       case: Any, reason: str, attempts_used: int, seed: Optional[CodeSnapshot] = None) -> Outcome:
        d = self.run_dir
        files = tuple(code.files)
        out = d / "result" / "firmware"
        for rel in files:
            src = code.root / rel
            if src.exists():
                (out / rel).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, out / rel)
        (d / "result").mkdir(parents=True, exist_ok=True)
        if seed is not None:
            (d / "result" / "seed_to_result.diff").write_text(unified_diff(seed, code, files))
        if graph is not None:
            graph.to_json(d / "graph.json")
        build = feedback.result_for(Stage.BUILD) if feedback is not None else None
        if build is not None:
            binaries = {}
            for name, artifact in build.evidence.get("artifacts", {}).items():
                path = (d / "binaries") / pathlib.Path(name).name
                shutil.copy2(artifact["path"], path)
                binaries[name] = vars(EvidenceRef(path.relative_to(d).as_posix(), sha256_file(path)))
            (d / "binaries" / "index.json").write_text(to_json(binaries))
        origins = sorted({e.origin for e in feedback.episodes}) if feedback is not None else []
        summary = {"attempts": self.attempts, "phases": self.phases, "prechecks": self.prechecks,
                   "final_feedback": feedback.to_dict() if feedback is not None else None}
        outcome = Outcome(status=status, revision=code.revision, archive=d, reason=reason,
                          protocol_id=case.protocol_id,
                          evidence_origin=",".join(origins) or "none",
                          attempts_used=attempts_used, summary=summary)
        (d / "case.json").write_text(to_json(case.spec))
        (d / "outcome.json").write_text(to_json(outcome.to_dict()))
        return outcome

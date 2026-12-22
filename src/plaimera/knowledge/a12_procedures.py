"""A12: engineering procedure memory (ProcedureMemory.capture_procedures,
retrieve_procedures).

    require(session.recording_consent)
    with record_actions(session) as log: session.run()
    save_log(log)
    for episode in segment_by_activity(log):
        procedure = abstract_supported_procedure(episode)
        if procedure.reusable: graph.add(procedure, provenance=episode.references)

    retrieve: procedures_for(task.concepts) -> filter_allowed_evidence (held-out
    tasks excluded) -> filter_preconditions -> rank_repair_matches -> top_k

A session here is a scripted list of edits and commands run in a scratch copy
of the firmware tree, with timestamps, exit codes and the FAIL lines of each
command. The case ships one session that reconstructs a repair made while
building this package (the attribute-modified layout fix, mutant M-3); it is
labelled as a reconstruction, not a recording of a person at work. A
procedure is reusable only if the log shows a failing check, an edit, and the
same check passing afterwards. Failed paths stay in the log either way.
Model weights are never touched: procedures reach the model only through
retrieved context.
"""
from __future__ import annotations

import contextlib
import json
import pathlib
import re
import shutil
import time
from typing import Any

from ..adapters.toolchain import fail_lines, run
from .graph import Provenance, TypedGraph
from ..domain.models import Task, require, sha256_bytes


class EngineeringSession:
    def __init__(self, spec: dict, tree: pathlib.Path, vendor: pathlib.Path, workdir: pathlib.Path):
        self.spec = spec
        self.recording_consent = spec.get("recording_consent") is True
        self.task_id = spec["task"]
        self.workdir = pathlib.Path(workdir)
        self.tree = self.workdir / "firmware"
        if self.workdir.exists():
            shutil.rmtree(self.workdir)
        shutil.copytree(tree, self.tree, ignore=shutil.ignore_patterns("build", "__pycache__"))
        (self.workdir / "vendor").symlink_to(pathlib.Path(vendor).resolve(), target_is_directory=True)
        self.log: list = []

    def run(self) -> None:
        for n, a in enumerate(self.spec["actions"], 1):
            t0 = time.time()
            rec = {"n": n, "tag": a["tag"], "kind": a["kind"], "start": round(t0, 3)}
            if a["kind"] == "edit":
                p = self.tree / a["file"]
                text = p.read_text()
                ok = text.count(a["old"]) == 1
                if ok:
                    p.write_text(text.replace(a["old"], a["new"], 1))
                rec.update(file=a["file"], applied=ok, why=a.get("why", ""),
                           removed=a["old"], added=a["new"])
            else:
                code, out = run(a["cmd"], self.tree / a.get("cwd", "."), timeout=600)
                rec.update(cmd=a["cmd"], returncode=code, fails=fail_lines(out),
                           output_sha256=sha256_bytes(out.encode())[:16], check=a.get("check", ""))
            rec["end"] = round(time.time(), 3)
            self.log.append(rec)


@contextlib.contextmanager
def record_actions(session: EngineeringSession):
    yield session.log


def segment_by_activity(log: list) -> dict:
    out: dict = {}
    for rec in log:
        out.setdefault(rec["tag"], []).append(rec)
    return out


IDENT = re.compile(r"\b[A-Za-z_]\w{5,}\b")


def abstract_supported_procedure(tag: str, episode: list, graph: TypedGraph, task_id: str,
                                 log_ref: str) -> dict:
    m = re.match(r"\[A\d+:(MAP|OBL):([A-Z0-9_]+)\]", tag)
    concept = m.group(2) if m else None
    runs = [r for r in episode if r["kind"] == "run"]
    edits = [r for r in episode if r["kind"] == "edit" and r["applied"]]
    preconditions = [f for r in runs if r["returncode"] != 0 for f in r["fails"]][:4]
    repairs = []
    for i, r in enumerate(episode):
        if r["kind"] == "run" and r["returncode"] != 0 and r.get("check"):
            later_edit = next((e for e in episode[i + 1:] if e["kind"] == "edit" and e["applied"]), None)
            later_pass = next((x for x in episode[i + 1:] if x["kind"] == "run"
                               and x.get("check") == r["check"] and x["returncode"] == 0), None)
            if later_edit and later_pass:
                known = sorted({w for w in IDENT.findall(later_edit["added"])
                                if any(w in b.text for b in graph.nodes("Binding"))})
                repairs.append({"check": r["check"], "error": r["fails"][:3],
                                "fix": later_edit["why"], "identifiers": known,
                                "verified_by": later_pass["n"]})
    duration = (episode[-1]["end"] - episode[0]["start"]) if episode else 0.0
    active = sum(r["end"] - r["start"] for r in episode)
    return {"id": f"procedure:{task_id}:{concept or 'unknown'}:{sha256_bytes(json.dumps(episode).encode())[:8]}",
            "concept": concept, "origin_task": task_id, "preconditions": preconditions,
            "actions": [{"file": e["file"], "why": e["why"]} for e in edits], "repairs": repairs,
            "outcome": "check passes after the fix" if repairs else "no verified repair",
            "duration_s": round(duration, 3), "active_effort_s": round(active, 3),
            "reusable": bool(repairs) and concept is not None, "log": log_ref}


def _overlap(a: str, b: str) -> float:
    ta = set(re.findall(r"[a-z0-9_]{3,}", a.lower()))
    tb = set(re.findall(r"[a-z0-9_]{3,}", b.lower()))
    return len(ta & tb) / (len(ta) or 1)


class ProcedureMemory:
    def capture_procedures(self, session: EngineeringSession, graph: TypedGraph,
                           log_path: pathlib.Path) -> list:
        require(session.recording_consent, "the session has no recording consent")
        with record_actions(session) as log:
            session.run()
        pathlib.Path(log_path).write_text("\n".join(json.dumps(r) for r in log) + "\n")
        added = []
        for tag, episode in segment_by_activity(log).items():
            p = abstract_supported_procedure(tag, episode, graph, session.task_id, str(log_path))
            if not p["reusable"]:
                continue
            text = (f"Procedure for {p['concept']}: when {'; '.join(p['preconditions'][:2]) or 'a check fails'}, "
                    + " ".join(f"fix: {r['fix']} (identifiers {', '.join(r['identifiers'])}); "
                               f"verified by re-running the {r['check']} check." for r in p["repairs"]))
            graph.add(p["id"], "Procedure", text, Provenance(str(log_path), tag, "A12"),
                      **{k: v for k, v in p.items() if k != "id"})
            concept_node = f"concept:{p['concept']}"
            if graph.has(concept_node):
                graph.link(p["id"], concept_node, "APPLIES_TO", str(log_path))
            added.append(p)
        return added

    @staticmethod
    def retrieve_procedures(graph: TypedGraph, task: Task, feedback: Any) -> list:
        heldout = set(task.case.spec.get("heldout_tasks", ()))
        cands = [p for p in graph.procedures_for(task.concepts)
                 if p.attrs.get("origin_task") not in heldout]
        if feedback is not None and not feedback.scope_passed:
            diag = feedback.diagnostics_text()
            scored = []
            for p in cands:
                pre = " ".join(p.attrs.get("preconditions", [])) + " " + " ".join(
                    r["check"] for r in p.attrs.get("repairs", []))
                s = _overlap(pre, diag)
                if s > 0:
                    scored.append((s, p))
            ranked = [p for _, p in sorted(scored, key=lambda x: -x[0])]
        else:
            ranked = cands
        return ranked[:task.case.procedure_limit()]

"""A13: world-model prediction evaluation (PredictionStudy.evaluate_predictions).

    require(no_heldout_evidence(graph, changes)); frozen_graph = freeze(copy(graph))
    for change in changes:
        prediction = predict_observables(frozen_graph, change); seal_prediction(prediction)
        candidate = apply_change(case.verified_target, change)
        observation = run_guarded(verify, candidate, case)
        scores.append(score_observed_predictions(prediction, observation))
    return summarize_by_observable(scores)

The predictor reads only the frozen graph. It finds the functions a change
touches, follows CALLS edges backwards to the symbols that REALIZE concepts,
and predicts FAIL for the stages tied to those concepts' observables and PASS
for the rest; with no concept reached it abstains. Each prediction is hashed
and timestamped before the change is built. Stages after the first non-PASS
are unobserved and never count as correct, and neither does a BLOCKED stage.
"""
from __future__ import annotations

import hashlib
import json
import pathlib
import re
import time
from typing import Any, Iterable

from ..artifacts import make_snapshot
from ..domain.models import CodeSnapshot, RunOutcome, require
from ..knowledge import csource
from ..stages.evaluate.a13_prediction import STAGES, score_prediction


def run_guarded(fn: Any, *args: Any, **kw: Any) -> Any:
    """Rev 4 run_guarded: a blocked operation becomes a REVIEW_REQUIRED record."""
    from ..domain.models import Blocked
    try:
        return fn(*args, **kw)
    except Blocked as e:
        return {"status": RunOutcome.REVIEW_REQUIRED.value, "blocked": e.reason}


class PredictionStudy:
    def __init__(self, verifier: Any, plan: Any = None):
        self.verifier = verifier
        self.plan = plan

    @staticmethod
    def touched(base: CodeSnapshot, change: dict, skip: tuple = ("build",)) -> dict:
        """What a change touches: functions, call sites whose arguments it
        edits, declarations outside functions, and whether it is only a rename."""
        out = {"functions": set(), "calls": set(), "declarations": set(), "files": [],
               "rename_only": all(csource.is_rename(e["old"], e["new"]) for e in change["edits"])}
        for e in change["edits"]:
            path = base.root / e["file"]
            text = path.read_text()
            require(text.count(e["old"]) == 1, f"change {change['id']}: anchor not unique in {e['file']}")
            offset = text.index(e["old"])
            start = text[:offset].count("\n") + 1
            end = start + e["old"].count("\n")
            out["files"].append(e["file"])
            inside = False
            for f in csource.functions(text):
                if f.line <= end and start <= f.end_line:
                    inside = True
                    out["functions"].add(f.name)
                    for c in f.calls:
                        if c.line <= end and start <= max(c.end_line, c.line):
                            out["calls"].add(c.callee)
            if not inside and not e["file"].endswith(".json"):
                name = csource.enclosing_declaration(text, offset)
                if name:
                    out["declarations"].add(name)
        # users of a changed declaration (variable or macro) in the target sources
        if out["declarations"]:
            for p in base.root.rglob("*.c"):
                rel = p.relative_to(base.root).parts
                if any(part in rel for part in skip):
                    continue
                src = p.read_text()
                lines = src.splitlines()
                for f in csource.functions(src):
                    body = "\n".join(lines[f.line - 1:f.end_line])
                    if any(re.search(r"\b" + re.escape(d) + r"\b", body) for d in out["declarations"]):
                        out["functions"].add(f.name)
        return out

    @staticmethod
    def concepts_of(graph: Any, names: Iterable[str], walk_callers: bool) -> set:
        concepts, seen, frontier = set(), set(), set(names)
        while frontier:
            name = frontier.pop()
            if name in seen or not name:
                continue
            seen.add(name)
            for n in graph.nodes("Symbol"):
                if n.attrs.get("name") != name:
                    continue
                concepts |= {e.dst.split(":", 1)[1] for e in graph.out_edges(n.id, ["REALIZES"])}
                if walk_callers:
                    for e in graph.in_edges(n.id, ["CALLS"]):
                        caller = graph.get(e.src)
                        if caller is not None:
                            frontier.add(caller.attrs.get("name"))
        return concepts

    def predict_observables(self, graph: Any, base: CodeSnapshot, change: dict, checks: Any) -> dict:
        t = self.touched(base, change, ("build", "host", checks.spec["legacy"]["build"]["dir"]))
        stages = {s: "PASS" for s in STAGES}
        if t["rename_only"]:
            basis, concepts = "consistent identifier rename: no observable change", set()
        else:
            concepts = self.concepts_of(graph, t["calls"], walk_callers=False)
            basis = "arguments of realization calls"
            if not concepts:
                names = set(t["functions"])
                if checks.spec["target"].get("integration_edits") in t["files"]:
                    names.update(checks.integration_symbols)
                concepts = self.concepts_of(graph, names, walk_callers=True)
                basis = "functions touched, walked up to realization symbols"
            if not concepts:
                stages = {s: "ABSTAIN" for s in STAGES}
                stages["BUILD"] = "PASS"
                basis = "no concept reached"
            for c in concepts:
                for s in checks.concept_stages.get(c, []):
                    stages[s] = "FAIL"
        return {"change": change["id"], "touched_functions": sorted(t["functions"]),
                "touched_calls": sorted(t["calls"]), "declarations": sorted(t["declarations"]),
                "concepts": sorted(concepts), "basis": basis, "stages": stages,
                "made_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}

    @staticmethod
    def seal_prediction(prediction: dict, out_dir: pathlib.Path) -> str:
        body = json.dumps(prediction, sort_keys=True).encode()
        digest = hashlib.sha256(body).hexdigest()
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / f"{prediction['change']}.prediction.json").write_text(
            json.dumps({**prediction, "sha256": digest}, indent=1) + "\n")
        return digest

    score = staticmethod(score_prediction)

    def evaluate_predictions(self, graph: Any, changes: list, case: Any, verified: CodeSnapshot,
                             out_dir: pathlib.Path) -> dict:
        heldout = set(case.spec.get("heldout_tasks", ()))
        require(not any(c.get("task") in heldout for c in changes), "a change comes from a held-out task")
        frozen = graph.copy()
        rows = []
        for change in changes:
            prediction = self.predict_observables(frozen, verified, change, case.checks)
            digest = self.seal_prediction(prediction, out_dir)
            files = {}
            for e in change["edits"]:
                text = files.get(e["file"], (verified.root / e["file"]).read_text())
                require(text.count(e["old"])==1,"controlled change anchor does not occur once: "+change["id"])
                files[e["file"]] = text.replace(e["old"], e["new"], 1)
            cand = make_snapshot(verified.root, files, verified.platform, case.manifest.hash,
                                 case.workdir / "snapshots", parent=verified.revision)
            observation = run_guarded(self.verifier.verify, cand, case, plan=self.plan)
            row = self.score(prediction, observation)
            row.update(sealed=digest, candidate=cand.revision, description=change["description"])
            rows.append(row)
        summary = {}
        for s in STAGES:
            col = [r["score"][s] for r in rows]
            summary[s] = {k: col.count(k) for k in ("correct", "wrong", "abstain", "unobserved")}
        result = {"rows": rows, "by_stage": summary,
                  "note": "Observations come from the host model; they bound claims to the observable "
                          "types checked here and say nothing about radio behaviour."}
        (out_dir / "prediction_study.json").write_text(json.dumps(result, indent=1) + "\n")
        return result

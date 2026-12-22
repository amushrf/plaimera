"""Independent RQ2/RQ3 annotations. These files never enter a prompt or case."""
from __future__ import annotations

import hashlib
import json
from collections import Counter
from pathlib import Path
from statistics import fmean

from .archive_reader import Run, accepted
from .refinement import first_failure_stage

DIMENSIONS = ("peripheral_exposed", "ownership_crosses_boundary", "transport_changes")
LIVE = {"llama_cpp", "ollama"}


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def document_catalog(case_dir):
    """Unpaired inventory for blinded relevance review. Never include graph edges."""
    knowledge = load(Path(case_dir) / "knowledge.json")
    anchors = [d for x in knowledge["bindings"] + knowledge["obligations"] for d in x.get("docs", [])]
    anchors.extend(x["doc"] for x in knowledge["template_facts"]["isr_roots"] if "doc" in x)
    return sorted({f"doc:{d['repo']}:{d['path']}:{d['line']}" for d in anchors})


def worksheet(case_dir):
    case_dir = Path(case_dir)
    spec = load(case_dir / "case.yaml")
    knowledge = case_dir / spec["knowledge"]
    return {"case": spec["id"], "knowledge_sha256": digest(knowledge), "author": "", "reviewer": "",
            "review_record": "", "frozen_before_outcomes": False, "concepts": {
                c["id"]: {"source_span": "", "dependencies": [], "acceptable_api_sets": [],
                          "relevant_docs": [], **dict.fromkeys(DIMENSIONS), "target_obligations": []}
                for c in load(knowledge)["concepts"]}}


def _strings(items, *, empty=False):
    if (not isinstance(items, list) or not (empty or items)
            or any(not isinstance(s, str) or not s.strip() or s != s.strip() for s in items)
            or len(set(items)) != len(items)):
        raise ValueError("expected distinct, nonblank identifiers")
    return set(items)


def _reviewed(data):
    if not all(isinstance(data.get(k), str) for k in ("author", "reviewer", "review_record")):
        raise ValueError("missing review identity or record")
    names = [data[k].strip().casefold() for k in ("author", "reviewer")]
    if not all(names) or names[0] == names[1] or not data["review_record"].strip():
        raise ValueError("supply independent author and reviewer IDs and a review record")


def validate(case_dir, labels, run: Run):
    expected = worksheet(case_dir)
    _reviewed(labels)
    if labels["frozen_before_outcomes"] is not True:
        raise ValueError("labels and descriptors must be frozen before viewing outcomes")
    manifest = load(run.path / "manifest.json")
    pinned = {e["id"]: e.get("sha256") for e in manifest["entries"]}
    if (labels["case"] != expected["case"] or manifest["case"] != expected["case"]
            or labels["knowledge_sha256"] != expected["knowledge_sha256"]
            or pinned.get("case:knowledge.json") != expected["knowledge_sha256"]
            or labels["concepts"].keys() != expected["concepts"].keys()):
        raise ValueError("review does not cover the exact case and concept inventory")
    if run.graph is None:
        raise ValueError("review requires the archived graph")
    docs = {n.id for n in run.graph.nodes("DocSpan")}
    obligations = {o["id"] for o in load(Path(case_dir) / "knowledge.json")["obligations"]}
    for name, row in labels["concepts"].items():
        if (not isinstance(row["source_span"], str) or not row["source_span"].strip()
                or not isinstance(row["acceptable_api_sets"], list)
                or not row["acceptable_api_sets"]):
            raise ValueError(f"{name} needs a source span and accepted mappings")
        _strings(row["dependencies"])
        for alternative in row["acceptable_api_sets"]:
            _strings(alternative)
        if not _strings(row["relevant_docs"]) <= docs:
            raise ValueError(f"{name} has an unknown DocSpan")
        if (any(type(row[k]) is not bool for k in DIMENSIONS) or
                not _strings(row["target_obligations"], empty=True) <= obligations):
            raise ValueError(f"{name} has incomplete coupling descriptors or unknown obligations")
    if load(run.path / "model.json").get("kind") not in LIVE:
        raise ValueError("reviewed study scoring requires a live model archive")


def _first_calls(run: Run):
    calls = {}
    for a in run.attempts:
        step = a["task"]["step"]
        if not step.startswith("MAP:") or step[4:] in calls:
            continue
        folder = run.path / "attempts" / a["dir"]
        if load(folder / "metadata.json").get("generation_invoked") is True:
            calls[step[4:]] = folder
    return calls


def observation_sheet(run: Run, labels_path):
    """No answer key in this sheet. Transcribe even failed/empty first calls."""
    rows = {}
    for concept, folder in _first_calls(run).items():
        response = folder / "model-response.json"
        if not response.exists():
            response = folder / "metadata.json"
        rows[concept] = {"artifact": response.relative_to(run.path).as_posix(),
                         "sha256": digest(response), "dependencies": None, "apis": None,
                         "disposition": "", "evidence": ""}
    return {"run": run.path.name, "labels_sha256": digest(labels_path), "author": "", "reviewer": "",
            "review_record": "", "concepts": rows}


def _metrics(tp, fp, fn):
    return {"tp": tp, "fp": fp, "fn": fn,
            "precision": tp / (tp + fp) if tp + fp else None,
            "recall": tp / (tp + fn) if tp + fn else None}


def semantic_decisions(run, labels_path, gold, observed):
    expected = observation_sheet(run, labels_path)
    _reviewed(observed)
    if (any(observed[k] != expected[k] for k in ("run", "labels_sha256"))
            or observed["concepts"].keys() != expected["concepts"].keys()
            or not observed["concepts"].keys() <= gold.keys()):
        raise ValueError("observation sheet must cover exactly the first calls of this run and review")
    if not expected["concepts"]:
        return {"status": "NOT_RUN", "reason": "no mapping calls in this archive"}
    rows, counts = {}, Counter()
    for name, row in gold.items():
        pred = observed["concepts"].get(name)
        if pred is None:
            deps, apis, label = set(), set(), "not_invoked"
        else:
            if (any(pred[k] != expected["concepts"][name][k] for k in ("artifact", "sha256"))
                    or not isinstance(pred["evidence"], str) or not pred["evidence"].strip()):
                raise ValueError(f"{name} needs evidence from its original archived call")
            deps, apis = (_strings(pred[k], empty=True) for k in ("dependencies", "apis"))
            artifact = run.path / pred["artifact"]
            if (deps or apis) and (artifact.name == "metadata.json" or not load(artifact)):
                raise ValueError(f"{name} has no archived response to credit")
            label = pred["disposition"]
            if (label not in {"correct", "partial", "incorrect", "unsupported", "abstain"}
                    or (label == "abstain") != (not apis)):
                raise ValueError(f"{name} has an inconsistent disposition")
            if label == "correct" and not any(apis == set(x) for x in row["acceptable_api_sets"]):
                raise ValueError(f"{name} is outside the frozen alternatives")
        required = set(row["dependencies"])
        counts.update(tp=len(deps & required), fp=len(deps - required), fn=len(required - deps),
                      correct=int(label == "correct"), proposed=int(bool(apis)))
        rows[name] = {"disposition": label, "missed": sorted(required - deps), "extra": sorted(deps - required)}
    n = counts["correct"]
    return {"status": "OK", "invocations": len(observed["concepts"]), "required": len(gold),
            "dependency": _metrics(counts["tp"], counts["fp"], counts["fn"]),
            "mapping": _metrics(n, counts["proposed"] - n, len(gold) - n), "rows": rows}


def document_ranking(run, gold, k=5):
    """One query per concept, before expansion, packing, or repairs."""
    first, rows = {}, {}
    for a in run.attempts:
        first.setdefault(a["task"]["step"], a)
    docs = {n.id for n in run.graph.nodes("DocSpan")}
    for name, label in gold.items():
        a = first.get("MAP:" + name)
        trace = ((a or {}).get("context") or {}).get("retrieval") or {}
        seeds = trace.get("document_seeds")
        if not seeds:
            continue
        if len(seeds) < k or not _strings(seeds) <= docs:
            raise ValueError("ranking needs K distinct archived DocSpans")
        relevant = set(label["relevant_docs"])
        hits = len(relevant.intersection(seeds[:k]))
        rows[name] = {"attempt": a["n"], "hits": hits, "relevant": len(relevant),
                      "precision": hits / k, "recall": hits / len(relevant)}
    if not rows:
        return {"status": "NOT_RUN", "reason": "no ranked document queries in this archive"}
    return {"status": "OK", "k": k, "queries": len(rows), "unscored": sorted(gold.keys() - rows.keys()),
            "precision": fmean(r["precision"] for r in rows.values()),
            "recall": fmean(r["recall"] for r in rows.values()), "rows": rows}


def _binding_checks(a, checks):
    """Only the tests belonging to this concept, not the whole accumulated scope."""
    fb = a["feedback"] or {}
    stage = next((s for s in fb.get("results", []) if s["stage"] == "HOST_TESTS"), {})
    tests = {r["test"]: r for r in stage.get("evidence", {}).get("runs", [])}
    relevant = [tests.get(name.replace(":", "-")) for name in checks]
    if stage.get("status") == "BLOCKED":
        return "UNOBSERVED"
    if any(r and r.get("returncode") not in (0, None) for r in relevant):
        return "FAIL"
    if not relevant or any(not r or r.get("returncode") != 0 or
                           (r.get("replay") or {}).get("status") == "BLOCKED" for r in relevant):
        return "UNOBSERVED"
    return "PASS"


def coupling(run, gold):
    plan = {s["id"]: s for s in run.plan["steps"]}
    rows, groups = {}, {}
    for name, label in gold.items():
        step = "MAP:" + name
        attempts = [a for a in run.attempts if a["task"]["step"] == step]
        if not attempts:
            continue
        failures = [first_failure_stage(a["feedback"]) if a["feedback"] else "NO_VERIFICATION"
                    for a in attempts if not accepted(a)]
        rows[name] = {"first_accepted": accepted(attempts[0]), "repairs": len(attempts) - 1,
                      "failures": failures, "first_host": _binding_checks(attempts[0], plan[step]["host_checks"])}
        dims = {k: label[k] for k in DIMENSIONS}
        dims["obligation_count"] = len(label["target_obligations"])
        for dimension, value in dims.items():
            groups.setdefault(f"{dimension}={value}", []).append(name)
    summary = {}
    for key, names in groups.items():
        members = [rows[name] for name in names]
        summary[key] = {"concepts": names, "attempted": len(names),
                        "first_accepted": sum(m["first_accepted"] for m in members),
                        "repairs": sum(m["repairs"] for m in members),
                        "failures": dict(Counter(s for m in members for s in m["failures"])),
                        "first_host": dict(Counter(m["first_host"] for m in members))}
    return {"status": "OK" if rows else "NOT_RUN", "reason": None if rows else "no mapping attempts",
            "groups": summary, "rows": rows, "unattempted": sorted(gold.keys() - rows.keys())}

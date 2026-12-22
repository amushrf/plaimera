"""Audit an archived target migration against A4 source hashes and A15's judgment."""
from __future__ import annotations

import json
import re
from pathlib import Path

from plaimera.domain.models import CodeSnapshot, sha256_file

from .archive_reader import Run, accepted


def audit(run: Run, store: Path, judgment: dict) -> dict:
    """Require a real intermediate change and the independently checked endpoint."""
    if not run.attempts or run.outcome.get("status") != "VERIFIED":
        return {"status": "NOT_RUN", "reason": "no completed migration to audit"}
    if judgment.get("status") != "PASS" or judgment.get("revision") != run.outcome.get("revision"):
        return {"status": "NOT_RUN", "reason": "no independent pass for the terminal revision"}
    manifest = json.loads((run.path / "manifest.json").read_text())
    spec = json.loads((run.path / "case.json").read_text())
    pinned = {e["id"].removeprefix("firmware:"): e["sha256"] for e in manifest["entries"]
              if e["id"].startswith("firmware:")}
    overlay = "case:" + spec["target"]["overlay"] + "/"
    seed_files = {**pinned, **{e["id"][len(overlay):]: e["sha256"] for e in manifest["entries"]
                              if e["id"].startswith(overlay)}}
    common = {k: v for k, v in pinned.items() if k.startswith("common/")}
    if not {"common/temperature_app.c", "common/tsvc.c", "common/tsvc_port.h"} <= common.keys():
        return {"status": "NOT_RUN", "reason": "missing pinned TEMP-1 application sources"}
    seed = current = run.attempts[0]["task"].get("base_revision")
    seen, revisions, unchanged = set(), [], 0
    ledger = run.outcome.get("summary", {}).get("attempts", [])
    if ([r["n"] for r in ledger] != [a["n"] for a in run.attempts]
            or len(ledger) != run.outcome.get("attempts_used", len(ledger))
            or [a["n"] for a in run.attempts] != list(range(1, len(ledger) + 1))):
        return {"status": "NOT_RUN", "reason": "archive and attempt ledger differ"}
    for a, record in zip(run.attempts, ledger):
        task, cand, fb = a["task"], a["candidate"] or {}, a["feedback"] or {}
        if (task.get("base_revision") != current or record.get("base_revision") != current or
                record["accepted"] != accepted(a) or record["step"] != task["step"]):
            return {"status": "FAIL", "reason": f"inconsistent chain at attempt {a['n']}"}
        if not accepted(a):
            continue
        rev = cand.get("revision")
        checks = {r["stage"] for r in fb.get("results", []) if r.get("revision") == rev
                  and r["status"] == "PASS" and r.get("scope") == task.get("scope")}
        if (not rev or rev != record["candidate"] or rev != fb.get("revision")
                or cand.get("parent") != current or cand.get("patch_errors")
                or task["step"] not in (task.get("scope") or []) or fb.get("scope") != task["scope"]
                or not {"BUILD", "STATIC", "HOST_TESTS"} <= checks):
            return {"status": "FAIL", "reason": f"missing scoped proof at attempt {a['n']}"}
        if rev == current:
            unchanged += 1
        elif rev not in seen and rev != seed:
            seen.add(rev)
            revisions.append({"revision": rev, "after_attempt": a["n"], "step": task["step"]})
        current = rev
    if current != run.outcome["revision"]:
        return {"status": "FAIL", "reason": "accepted chain does not reach final judgment"}

    for rev in [seed, *sorted(seen)]:
        if not isinstance(rev, str) or not re.fullmatch(r"r-[0-9a-f]{16}", rev):
            return {"status": "FAIL", "reason": "invalid revision identifier"}
        root = store / rev / "firmware"
        if not root.is_dir():
            return {"status": "NOT_RUN", "reason": f"snapshot {rev} unavailable"}
        actual, files = CodeSnapshot.identity(root, manifest["hash"], spec["target"]["platform"])
        if actual != rev:
            return {"status": "FAIL", "reason": f"snapshot identity mismatch for {rev}"}
        hashes = {f: sha256_file(root / f) for f in files}
        if rev == seed and hashes != seed_files:
            return {"status": "FAIL", "reason": "starting revision is not the pinned target seed"}
        if {f: h for f, h in hashes.items() if f.startswith("common/")} != common:
            return {"status": "FAIL", "reason": f"shared source changed at {rev}"}
        changed = {f for f in seed_files.keys() | hashes.keys() if hashes.get(f) != seed_files.get(f)}
        if not changed <= set(spec["permitted_sources"]):
            return {"status": "FAIL", "reason": f"non-editable source changed at {rev}"}
    intermediate = seen - {current}
    return {"status": "PASS" if intermediate and current != seed else "INCONCLUSIVE",
            "seed": seed, "final": current, "revisions": revisions, "intermediate": len(intermediate),
            "accepted_noops": unchanged, "common_sha256": common,
            "scope": "target snapshots and scoped checks, independent endpoint, no runtime switch"}


def from_evaluation(run: Run, eval_file, rows):
    base = Path(eval_file).resolve().parent
    matches = [r for r in rows if r.get("archive") and (base / r["archive"]).resolve() == run.path.resolve()]
    if len(matches) != 1 or not matches[0].get("trial_workdir"):
        return {"status": "NOT_RUN", "reason": "need one matching A15 trial with its snapshots"}
    row = matches[0]
    work = (base / row["trial_workdir"]).resolve()
    if not work.is_relative_to(base) or not row.get("verified") or row.get("blocked"):
        return {"status": "NOT_RUN", "reason": "trial lacks a validated endpoint or local work directory"}
    return {**audit(run, work / "snapshots", row["final_judgment"]),
            "method": row["method"], "origin": row["model_origin"]}

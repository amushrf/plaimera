"""Refinement trajectories: the attempt loop of A1 read as an iterative process.

The analogy is with the reverse process of a diffusion model: start from a
state that is wrong, apply a bounded number of correction steps, and track a
residual that should fall. Here a step of the plan starts unimplemented, each
attempt proposes a patch, and the residual is the number of scoped checks that
did not pass. The analogy stops there: attempts are discrete, the verifier is
exact, and nothing is sampled from a learned noise schedule.

What the trajectory gives the thesis is the step-level measures of RQ3,
grouped by mapping type: first-attempt acceptance, repairs, and the
verification stage at which rejected attempts failed. The totals serve RQ1.
"""
from __future__ import annotations

import collections

from .archive_reader import Run, accepted
from .stats import wilson_interval


def residual(feedback: dict) -> int:
    """Number of recorded check results that are not PASS."""
    return sum(1 for r in (feedback or {}).get("results", []) if r.get("status") != "PASS")


def first_failure_stage(feedback: dict) -> str:
    for r in (feedback or {}).get("results", []):
        if r.get("status") != "PASS":
            return f"{r.get('stage')} {r.get('status')}"
    return "NONE"


def trajectories(run: Run) -> dict:
    """Per step: the ordered residuals of its attempts and whether it was accepted."""
    types = run.step_types()
    steps: dict = {}
    for a in run.attempts:
        step = a["task"]["step"]
        s = steps.setdefault(step, {"type": a["task"].get("type") or types.get(step, "UNKNOWN"),
                                    "residuals": [], "accepted": False, "first_attempt_accepted": accepted(a), "blocked": False,
                                    "failure_stages": []})
        if a["feedback"] is None:               # blocked before verification
            s["blocked"] = True
            s["residuals"].append(None)
            continue
        ok = accepted(a)
        s["residuals"].append(residual(a["feedback"]))
        s["accepted"] = s["accepted"] or ok
        if not ok:
            s["failure_stages"].append(first_failure_stage(a["feedback"]))
    for s in steps.values():
        s["attempts"] = len(s["residuals"])
        s["repairs"] = max(0, s["attempts"] - 1)
        numeric = [r for r in s["residuals"] if r is not None]
        s["monotone"] = all(b <= a for a, b in zip(numeric, numeric[1:]))
    return steps


def by_mapping_type(steps: dict) -> dict:
    """RQ3 grouping: step-level measures per mapping type."""
    groups: dict = collections.defaultdict(list)
    for s in steps.values():
        groups[s["type"]].append(s)
    out = {}
    for mapping_type, members in sorted(groups.items()):
        n = len(members)
        first = sum(s["first_attempt_accepted"] for s in members)
        stages = collections.Counter(stage for s in members for stage in s["failure_stages"])
        low, high = wilson_interval(first, n)
        out[mapping_type] = {"steps": n, "accepted": sum(s["accepted"] for s in members),
                             "first_attempt_accepted": first,
                             "first_attempt_rate": first / n, "first_attempt_ci95": [low, high],
                             "attempts": sum(s["attempts"] for s in members),
                             "repairs": sum(s["repairs"] for s in members),
                             "failures_by_stage": dict(sorted(stages.items()))}
    return out


def summarize(run: Run) -> dict:
    steps = trajectories(run)
    planned = [s["id"] for s in run.plan.get("steps", [])]
    return {"attempts_used": len(run.attempts), "steps_planned": len(planned),
            "steps_attempted": len(steps), "steps_accepted": sum(s["accepted"] for s in steps.values()),
            "steps_never_attempted": [s for s in planned if s not in steps],
            "non_monotone_steps": sorted(k for k, s in steps.items() if not s["monotone"]),
            "by_mapping_type": by_mapping_type(steps), "steps": steps}


def coexistence(run: Run) -> dict:
    """Legacy scope summary. Only incremental.audit checks the source bytes."""
    revisions, seen, done = [], set(), []
    for a in run.attempts:
        if not accepted(a) or not a.get("candidate"):
            continue
        task, revision = a["task"], a["candidate"].get("revision")
        done = task.get("scope") or [*done, task["step"]]
        revisions.append({"after_attempt": a["n"], "revision": revision,
                          "steps_on_target": list(done)})
        if revision and revision != task.get("base_revision"):
            seen.add(revision)
    seen.discard(run.outcome.get("revision"))
    if run.attempts:
        seen.discard(run.attempts[0]["task"].get("base_revision"))
    return {"verified_intermediate_revisions": len(seen), "revisions": revisions,
            "preverified_scopes": sum(bool(c["passed"]) for c in run.outcome.get("summary", {}).get("prechecks", []))}

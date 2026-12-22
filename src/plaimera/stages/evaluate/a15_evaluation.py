"""A15 scoring of captured outcomes and independent final judgments."""

from __future__ import annotations

import statistics
from dataclasses import dataclass
from typing import NotRequired, TypedDict

from ...domain.models import Outcome, RunOutcome


@dataclass(frozen=True)
class BlockedTrial:
    reason: str


class FinalJudgment(TypedDict):
    status: str
    reason: NotRequired[str]
    revision: NotRequired[str]
    verification: NotRequired[dict]
    result: NotRequired[dict]
    check: NotRequired[str]


def score_trial(task: str, method: str, seed: int, outcome: Outcome | BlockedTrial, judgment: FinalJudgment,
                  runtime: float) -> dict:
    if isinstance(outcome, BlockedTrial):
        return {"task": task, "method": method, "seed": seed, "verified": False, "blocked": True,
                "reason": outcome.reason, "attempts": 0, "context_tokens": 0,
                "prompt_tokens": 0, "runtime_s": round(runtime, 1), "active_human_minutes": None,
                "build_failures": 0, "patch_rejections": 0, "compiler_failures": 0,
                "unclassified_build_failures": 0, "build_environment_blocks": 0, "stalled_attempts": 0,
                "behavior_failures": 0, "final_check": judgment["status"],
                "final_judgment": judgment}
    attempts = outcome.summary.get("attempts", [])
    fails = [a["result"] for a in attempts if not a["accepted"]]
    blocked = judgment["status"] == "BLOCKED" or "BLOCKED" in outcome.reason or any(
        a["blocked"] for a in attempts) or any(
        c["blocked"] for c in outcome.summary.get("prechecks", []))
    output = [a.get("output_tokens") for a in attempts]
    return {"task": task, "method": method, "seed": seed,
            "output_tokens": sum(output) if output and None not in output else None,
            "verified": outcome.status == RunOutcome.VERIFIED and judgment["status"] == "PASS",
            "outcome": outcome.status.value, "blocked": blocked,
            "reason": outcome.reason, "attempts": outcome.attempts_used,
            "context_tokens": sum(a["context_tokens"] for a in attempts),
            "prompt_tokens": sum(a.get("prompt_tokens") or 0 for a in attempts) if all(a.get("prompt_tokens") is not None for a in attempts) else None,
            "runtime_s": round(runtime, 1), "active_human_minutes": None,
            "build_failures": sum(1 for f in fails if f.startswith("BUILD")),
            "patch_rejections": sum(a.get("failure_kind") in ("patch_rejection", "patch_guard") for a in attempts),
            "compiler_failures": sum(a.get("failure_kind") in ("cross_compile", "host_compile") for a in attempts),
            "build_environment_blocks": sum(a.get("failure_kind") == "build_environment" for a in attempts),
            "unclassified_build_failures": sum(not a["accepted"] and a["result"].startswith("BUILD")
                                                and a.get("failure_kind") not in
                                                ("patch_rejection", "cross_compile", "host_compile", "build_environment")
                                                for a in attempts),
            "stalled_attempts": sum(a.get("repair_status") == "STALLED" for a in attempts),
            "behavior_failures": sum(1 for f in fails if f.startswith(("HOST_TESTS", "BEHAVIOR"))),
            "final_check": judgment["status"], "final_judgment": judgment}

def summarize_methods(rows: list) -> dict:
    out = {}
    for m in sorted({r["method"] for r in rows}):
        rs = [r for r in rows if r["method"] == m]
        out[m] = {"trials": len(rs), "verified": sum(r["verified"] for r in rs),
                  "blocked": sum(1 for r in rs if r["blocked"]),
                  "mean_attempts": statistics.fmean(r["attempts"] for r in rs),
                  "mean_prompt_tokens": statistics.fmean(r["prompt_tokens"] for r in rs) if all(r["prompt_tokens"] is not None for r in rs) else None,
                  "mean_runtime_s": statistics.fmean(r["runtime_s"] for r in rs)}
        for count in ("patch_rejections", "compiler_failures", "unclassified_build_failures", "stalled_attempts"):
            out[m][count] = sum(r[count] for r in rs) if all(count in r for r in rs) else None
    return out

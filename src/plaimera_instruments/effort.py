"""RQ1. Matched prospective observations of human effort, separate from A15."""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timezone

PHASES = ("preparation", "analysis", "implementation", "supervision", "review", "completion")
WORKFLOWS = ("manual", "plaimera")


def worksheet(case_id: str) -> dict:
    return {"case": case_id, "sessions": [
        {"pair": "01", "workflow": workflow, "engineer": "", "experience": "", "familiarity": "",
         "task": "", "start_revision": "", "contract": "", "acceptance_check": "",
         "outcome": "", "evidence": "", "human_lines_added": None, "human_lines_deleted": None,
         "intervals": [{"phase": "", "start": "", "end": ""}]}
        for workflow in WORKFLOWS]}


def _time(value: str) -> datetime:
    stamp = datetime.fromisoformat(value)
    if stamp.utcoffset() is None:
        raise ValueError("effort timestamps require UTC offsets")
    return stamp.astimezone(timezone.utc)


def summarize(data: dict, case_id: str) -> dict:
    if data["case"] != case_id:
        raise ValueError("effort worksheet is for a different case")
    pairs, occupied = defaultdict(dict), defaultdict(list)
    match_fields = ("task", "start_revision", "contract", "acceptance_check")
    for session in data["sessions"]:
        for field in (*match_fields, "engineer", "experience", "familiarity", "pair", "evidence"):
            if not isinstance(session.get(field), str) or not session[field].strip():
                raise ValueError(f"missing effort field {field}")
        pair, workflow = session["pair"], session["workflow"]
        if workflow not in WORKFLOWS or workflow in pairs[pair]:
            raise ValueError(f"unknown or duplicate workflow for pair {pair}")
        if session["outcome"] not in ("PASS", "FAIL", "BLOCKED"):
            raise ValueError("record PASS, FAIL or BLOCKED for each observed session")
        phases = dict.fromkeys(PHASES, 0.0)
        for event in session["intervals"]:
            start, end = _time(event["start"]), _time(event["end"])
            if event["phase"] not in phases or start >= end:
                raise ValueError("invalid effort phase or interval")
            occupied[session["engineer"]].append((start, end))
            phases[event["phase"]] += (end - start).total_seconds() / 60
        minutes = sum(phases.values())
        changes = [session["human_lines_added"], session["human_lines_deleted"]]
        if minutes <= 0 or any(type(n) is not int or n < 0 for n in changes):
            raise ValueError("record positive observed person-time and nonnegative integer edit counts")
        pairs[pair][workflow] = {**{k: session[k] for k in (*match_fields, "outcome", "evidence")},
                                 "active_minutes": minutes, "phase_minutes": phases,
                                 "human_lines_changed": sum(changes)}
    for intervals in occupied.values():
        intervals.sort()
        if any(a[1] > b[0] for a, b in zip(intervals, intervals[1:])):
            raise ValueError("overlapping active time for one engineer")

    rows, totals = [], dict.fromkeys(WORKFLOWS, 0.0)
    for pair, sessions in sorted(pairs.items()):
        row = {"pair": pair, "sessions": sessions}
        if len(sessions) != 2:
            row["excluded"] = "missing comparator"
        elif any(s["outcome"] != "PASS" for s in sessions.values()):
            row["excluded"] = "incomplete or blocked task"
        else:
            manual, assisted = (sessions[key] for key in WORKFLOWS)
            if any(manual[k] != assisted[k] for k in match_fields):
                row["excluded"] = "different task boundaries"
            else:
                for key, s in sessions.items():
                    totals[key] += s["active_minutes"]
                row["reduction_pct"] = 100 * (1 - assisted["active_minutes"] / manual["active_minutes"])
                row["human_lines_saved"] = manual["human_lines_changed"] - assisted["human_lines_changed"]
        rows.append(row)
    count = sum("excluded" not in r for r in rows)
    return {"status": "OK" if count else "NOT_RUN", "reason": None if count else "no comparable completed pair",
            "eligible_pairs": count, "excluded_pairs": len(rows) - count, "paired_minutes": totals,
            "reduction_pct": 100 * (1 - totals["plaimera"] / totals["manual"]) if count else None,
            "rows": rows}

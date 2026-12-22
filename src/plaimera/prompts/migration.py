"""Version 3: separate application edits from the verified SDK integration surface."""
from __future__ import annotations

import json
from typing import Any

from ..domain.models import CodeSnapshot, Context, Task


PATCH_SCHEMA = (
    '{"edits": [{"file": "<path from the list>", "op": "replace", "old": "<exact text, occurs '
    'once>", "new": "<replacement>"} | {"file": "<.json path>", "op": "json_append", "key": '
    '"<list key>", "value": {...}}], "rationale": "<why, in two to five sentences>", '
    '"citations": ["<evidence id>", ...]}')


def make_prompt(code: CodeSnapshot, task: Task, strategy: str | None, context: Context,
                feedback: Any, repair: Any = None) -> str:
    case = task.case
    step = task.step
    k = case.data("knowledge")
    legacy = k["platforms"][case.spec["legacy"]["platform"]]["name"]
    target = k["platforms"][case.spec["target"]["platform"]]["name"]
    lines = [
        f"You migrate {case.spec.get('component', 'the application code')} from {legacy} to {target}.",
    ]
    if strategy is None:
        lines.append(f"Step {step.id}.")
    else:
        lines += [f"Step {step.id}: mapping type {step.mapping_type}, strategy {strategy}.",
                  f"Strategy: {case.strategy_text(strategy)}"]
    lines += [
        "Rules:",
        f"- Edit only: {', '.join(step.permitted_files)}.",
        "- Do not change tests, the contract, acceptance criteria or any other file.",
        "- Every replace edit's old text must occur exactly once in the current file.",
        "- Prefer the smallest unambiguous edit; do not repeat whole unchanged files.",
        "- If the supplied code/evidence already meets this step, edits may be empty; verification still decides acceptance.",
        f"- All edits apply to accepted base revision {code.revision}; rejected edits are not applied to it.",
        "- Cite the evidence ids you relied on; cite only ids listed below.",
        f"- Reply with one JSON object: {PATCH_SCHEMA}",
        f"Observable effect of this step: {', '.join(step.observables)}.",
        f"Host checks that must pass for this step: {', '.join(step.host_checks) or 'build and static rules'}.",
    ]
    integration = case.spec.get("target", {}).get("integration_edits")
    if integration in step.permitted_files:
        try:
            entries = json.loads((code.root / integration).read_text()).get("edits", [])
            existing = str(len(entries)) if isinstance(entries, list) else "unknown"
        except (OSError, ValueError, AttributeError):
            existing = "unknown"
        sources = "/".join(sorted(f.rsplit("/", 1)[-1] for f in step.permitted_files if f.endswith(".c")))
        lines += [f"Integration format for {integration}:",
                  f"The current document contains {existing} SDK integration entries. Change it only when this step needs an SDK-template insertion; otherwise leave it alone.",
                  'Its edits array contains objects with exactly three string fields: file, anchor, text.',
                  'For json_append use key="edits" and value={"file":"<relative SDK project path>", '
                  '"anchor":"<exact /* USER CODE BEGIN ... */ marker>", "text":"<C text to insert>"}.',
                  f'This JSON is NOT a log of application edits. Never repeat a {sources} replace edit in it.',
                  'Use outer replace operations for application files and MIGRATE markers shown in Current files.',
                  'Use json_append only for the SDK template file/anchor pairs listed below. Do not invent anchors.']
        catalog = case.get("integration_catalog", {})
        if catalog:
            lines += ["Common SDK integration catalog (structural edit interface, not a reference migration):",
                      json.dumps({file: list(anchors) for file, anchors in catalog.items()})]
    if repair is not None:
        lines += [f"Rejected patch for this step (candidate {repair['candidate_revision']}; not evidence):",
                  json.dumps(repair['patch'], default=str),
                  'The rejected candidate was not accepted. Correct its cause using a complete replacement patch against Current files below, '
                  'not an incremental patch against the rejected text. Cite only the currently allowed evidence identifiers.']
        if repair.get("repetitions", 1) > 1:
            lines.append(f"These edits failed {repair['repetitions']} times on this base. "
                         "Change the failing operation. Return the smallest complete correction. "
                         "Use only declarations supported by the supplied code or SDK evidence.")
    if feedback is not None and not feedback.scope_passed:
        lines.append(f"Authoritative verifier feedback for revision {feedback.revision}: {feedback.diagnostics_text()}")
    lines += ["[task:contract] Requirement, current, frozen case contract", json.dumps(dict(case.data("contract")),default=lambda x:dict(x) if hasattr(x,"items") else list(x)), "Allowed citation identifiers: task:contract, " + ", ".join(sorted(context.ids()))]
    lines.append("Evidence:")
    for it in context.items:
        lines.append(f"[{it.id}] {it.kind}, {it.label}, {it.provenance}")
        lines.append(it.text)
    lines.append("Current files:")
    for rel in step.permitted_files:
        p = code.root / rel
        lines.append(f"=== {rel} ===")
        lines.append(p.read_text() if p.exists() else "(missing)")
    if integration in step.permitted_files:
        lines.append("Before replying: application C edits use replace only; integration entries target SDK files from the catalog only. "
                     "Do not repeat the rejected edits. An empty edits list is permitted if the supplied evidence shows the step is already satisfied.")
    return "\n".join(lines)

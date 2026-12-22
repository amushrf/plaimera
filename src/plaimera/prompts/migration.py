"""Version 5: separate public instructions from verification and scope SDK edits."""
from __future__ import annotations

import json
from typing import Any

from ..domain.patch_contract import marker_spans, step_catalog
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
    target_edit = getattr(step, "integration_target", None)
    schema = PATCH_SCHEMA
    if target_edit:
        file, anchor = target_edit
        schema = json.dumps({"edits": [{"file": step.permitted_files[0], "op": "json_append",
                                       "key": "edits", "value": {"file": file, "anchor": anchor,
                                                                  "text": "<C text to insert>"}}],
                             "rationale": "<why>", "citations": ["<evidence id>"]})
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
        ("- Only json_append to the listed SDK destination is permitted." if target_edit else
         "- For replace, use a listed marker ID or literal old text occurring exactly once in the current file."),
        "- Prefer the smallest unambiguous edit; do not repeat whole unchanged files.",
        "- If the supplied code/evidence already meets this step, edits may be empty; verification still decides acceptance.",
        f"- All edits apply to accepted base revision {code.revision}; rejected edits are not applied to it.",
        "- Cite the evidence ids you relied on; cite only ids listed below.",
        f"- Reply with one JSON object: {schema}",
        f"Observable effect of this step: {', '.join(step.observables)}.",
        f"Host checks that must pass for this step: {', '.join(step.host_checks) or 'build and static rules'}.",
    ]
    integration = case.spec.get("target", {}).get("integration_edits")
    if target_edit:
        lines += ["SPL edit destination from the public SDK documentation:",
                  json.dumps(step_catalog(step, case.get("integration_catalog", {})))]
    elif integration in step.permitted_files:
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
    if repair is not None and repair.get("repetitions", 1) > 1:
        lines += [f"These edits failed {repair['repetitions']} times on this base. Start over from Current files.",
                  "The rejected edits are omitted. Fix the first diagnostic using a different operation or declaration.",
                  "Check that every variable is declared in scope and function arguments match the supplied declarations."]
    elif repair is not None:
        lines += [f"Rejected patch for this step (candidate {repair['candidate_revision']}; not evidence):",
                  json.dumps(repair['patch'], default=str),
                  'The rejected candidate was not accepted. Correct its cause using a complete replacement patch against Current files below, '
                  'not an incremental patch against the rejected text. Cite only the currently allowed evidence identifiers.']
    if feedback is not None and not feedback.scope_passed:
        diagnostic = feedback.diagnostics_text()
        lines.append(f"Authoritative verifier feedback for revision {feedback.revision}: {diagnostic}")
        if "undeclared" in diagnostic or "implicit declaration" in diagnostic:
            lines.append("Locate each missing name in Current files. Use existing names or add declarations "
                         "in the correct scope in this same patch. A local variable cannot serve another function.")
        if "old text found" in diagnostic:
            lines.append("An edit missed its target. Use the displayed IDs for marked code. "
                         "For other code copy the shortest unique literal from Current files, preserving whitespace.")
    lines += ["[task:contract] Requirement, current, frozen case contract", json.dumps(dict(case.data("contract")),default=lambda x:dict(x) if hasattr(x,"items") else list(x)), "Allowed citation identifiers: task:contract, " + ", ".join(sorted(context.ids()))]
    lines.append("Evidence:")
    for it in context.items:
        lines.append(f"[{it.id}] {it.kind}, {it.label}, {it.provenance}")
        lines.append(it.text)
    lines.append("Current files:")
    markers = {}
    for rel in step.permitted_files:
        p = code.root / rel
        lines.append(f"=== {rel} ===")
        source = p.read_text() if p.exists() else "(missing)"
        lines.append(source)
        if rel.endswith((".c", ".h")):
            spans = marker_spans(source, step.id)
            if spans:
                markers[rel] = spans
    if markers:
        lines += ["Accepted base replacement spans by file. Prefer these short IDs in the old field of replace.",
                  'Each ID replaces exactly its displayed span, including any stub lines.',
                  "Use only IDs listed for that file. Supply complete C in new, without the marker. "
                  "Use literal unique old text for other edits. Never copy old text from rejected code.",
                  json.dumps(markers)]
        if repair:
            lines.append("Review every span for this step, including declarations and state. "
                         "Submit all needed edits together against this base.")
    if step.kind == "obligation":
        lines.append("Public obligation for this attempt: " + " ".join(step.observables))
        if case.data("contract").get("target_naming"):
            lines.append(case.data("contract")["target_naming"])
    if target_edit:
        lines.append("Change only the listed SDK insertion. Leave application functions unchanged.")
    elif integration in step.permitted_files:
        lines.append("Before replying: application C edits use replace only; integration entries target SDK files from the catalog only. "
                     "Do not repeat the rejected edits. An empty edits list is permitted if the supplied evidence shows the step is already satisfied.")
    return "\n".join(lines)

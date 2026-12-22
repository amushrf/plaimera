"""A7: candidate generation and repair (Generator.llm_migrate).

    strategy = task.case.strategies[task.step.mapping_type]
    prompt = make_prompt(code, step, strategy, evidence=context, constraints)
    patch = task.case.model.generate_patch(prompt)
    require(patch_has_cited_rationale(patch, context))
    require(edits_only_permitted_sources(patch, task))
    candidate = apply_patch_to_copy(code, patch); candidate.revision = identity

Each attempt yields a replacement patch against the base it was given; a
rejected patch is never applied implicitly to the next attempt.
"""
from __future__ import annotations

import dataclasses
import json
import re
from typing import Any

from ....adapters.llm.recording import RecordingModel
from ....artifacts import edits_fingerprint, make_snapshot
from ....domain.models import Blocked, CodeSnapshot, Context, Patch, Task, require
from ....domain.ports import ModelClient
from ....domain.patch_contract import integration_document_errors, marker_spans
from ....prompts.migration import make_prompt

def patch_has_cited_rationale(patch: Patch, context: Context) -> bool:
    ids = set(context.ids()) | {"task:contract"}
    return bool(patch.rationale) and bool(patch.citations) and all(c in ids for c in patch.citations)


def edits_only_permitted_sources(patch: Patch, task: Task) -> bool:
    return all(e.get("file") in task.step.permitted_files for e in patch.edits)


def apply_edits(code: CodeSnapshot, edits: tuple, *, step_id: str = "") -> tuple:
    """Changed files {rel: text} and a list of errors (all-or-nothing)."""
    files, errors, spans = {}, [], {}
    for n, e in enumerate(edits, 1):
        rel = e.get("file", "")
        if rel not in files:
            p = code.root / rel
            if not p.exists():
                errors.append(f"edit {n}: {rel} does not exist")
                continue
            files[rel] = p.read_text()
            if step_id and rel.endswith((".c", ".h")):
                spans[rel] = marker_spans(files[rel], step_id)
        op = e.get("op", "replace")
        if op == "replace":
            old = e.get("old", "")
            if step_id and re.fullmatch(r"@M[0-9]+", old):
                span = spans.get(rel, {}).pop(old, None)
                if span is None:
                    errors.append(f"edit {n}: unknown or reused marker {old} for {rel} on this base")
                    continue
                old = span
            count = files[rel].count(old)
            if not old or count != 1:
                errors.append(f"edit {n}: old text found {count} times in {rel}")
                continue
            files[rel] = files[rel].replace(old, e.get("new", ""), 1)
        elif op == "json_append":
            try:
                data = json.loads(files[rel])
                data[e["key"]].append(e["value"])
                files[rel] = json.dumps(data, indent=2) + "\n"
            except (json.JSONDecodeError, KeyError, AttributeError, TypeError) as ex:
                errors.append(f"edit {n}: json_append on {rel} failed: {ex}")
        else:
            errors.append(f"edit {n}: unknown op {op}")
    return (files if not errors else {}), errors


class Generator:
    def __init__(self, model: ModelClient, require_citations: bool = True, *,
                 include_strategy: bool = True):
        self.model = model
        self.include_strategy = include_strategy
        require(require_citations,"the citation guard is mandatory for every method")
        self.require_citations = True
        self.last: dict = {}
        self.rejections: dict = {}
        self.causes: dict = {}

    def llm_migrate(self, code: CodeSnapshot, context: Context, task: Task,
                    feedback: Any = None) -> CodeSnapshot:
        strategy = task.case.strategy_for(task.step.mapping_type) if self.include_strategy else None
        repair = None
        previous = self.last
        scope = (task.step.id, code.revision, tuple(task.verification_scope))
        if (feedback is not None and not feedback.scope_passed
                and previous.get("scope") == scope
                and previous.get("candidate_revision") == feedback.revision and previous.get("patch") is not None
                and not feedback.blocked):
            key = (*scope, edits_fingerprint(previous["patch"]))
            self.causes.setdefault(key, feedback.diagnostics_text()[:500])
            self.rejections[key] = self.rejections.get(key, 0) + 1
            repair = {"candidate_revision": previous["candidate_revision"],
                      "repetitions": self.rejections[key],
                      "patch": {"edits": previous["patch"]["edits"]}}
        prompt = make_prompt(code, task, strategy, context, feedback, repair)
        self.last = {"scope": scope, "prompt": prompt, "patch": None, "model": dict(self.model.info),
                     "strategy": strategy, "step": task.step.id, "base_revision": code.revision,
                     "generation_invoked": False,
                     "repair_of": repair["candidate_revision"] if repair else None}
        retrieved = context
        initial_prompt = prompt
        config = getattr(self.model, "config", {})

        def count_prompt(text):
            if not hasattr(self.model, "prompt_tokens"):
                return None
            try:
                return self.model.prompt_tokens(text)
            except Blocked:
                return None  # The authoritative fits/generation call still blocks.

        try:
            if hasattr(self.model, "fits"):
                kept = list(context.items)
                while not self.model.fits(prompt):
                    optional = [i for i, item in enumerate(kept) if not item.required]
                    require(optional, "mandatory evidence, current files and output reserve exceed the full prompt budget")
                    kept.pop(optional[-1])
                    context = dataclasses.replace(context, items=tuple(kept),
                                                  tokens=sum(item.tokens for item in kept),
                                                  citations=tuple(dict.fromkeys(item.provenance for item in kept)))
                    prompt = make_prompt(code, task, strategy, context, feedback, repair)
        finally:
            self.last["prompt"] = prompt
            self.last["packed_ids"] = sorted(context.ids())
            limit, reserve = config.get("context_tokens"), config.get("output_tokens")
            self.last["packing"] = {
                "retrieved_ids": [item.id for item in retrieved.items],
                "packed_ids": [item.id for item in context.items],
                "dropped_ids": [item.id for item in retrieved.items if item.id not in context.ids()],
                "required_ids": [item.id for item in retrieved.items if item.required],
                "retrieved_evidence_tokens": retrieved.tokens,
                "packed_evidence_tokens": context.tokens,
                "initial_prompt_tokens": count_prompt(initial_prompt),
                "final_prompt_tokens": count_prompt(prompt),
                "context_limit": limit, "output_reserve": reserve,
                "prompt_limit": limit - reserve if isinstance(limit, int) and isinstance(reserve, int) else None,
                "trimming_reason": "prompt_context_limit" if context.ids() != retrieved.ids() else None,
            }
        patch = RecordingModel(self.model, self.last).generate_patch(prompt, task)
        self.last["patch"] = patch.to_dict()
        require(not self.require_citations or patch_has_cited_rationale(patch, context),
                f"patch for {task.step.id} lacks a rationale or cites evidence outside the context: "
                f"{[c for c in patch.citations if c not in context.ids()]}")
        require(edits_only_permitted_sources(patch, task),
                f"patch for {task.step.id} edits files outside {list(task.step.permitted_files)}")
        integration = task.case.spec.get("target", {}).get("integration_edits")
        errors = []
        key = (*scope, edits_fingerprint(self.last["patch"]))
        if key in self.rejections:
            # Keep the call and its cost. Return a failed snapshot rather than
            # rebuilding identical rejected code or consuming an extra call.
            self.last["duplicate_rejection"] = True
            errors.append("identical edits already rejected for this step and base. "
                          "Rebuild the patch from Current files. First failure: " + self.causes[key])
        for number, edit in enumerate(patch.edits, 1):
            if task.step.integration_target:
                value = edit.get("value")
                if not isinstance(value, dict) or (value.get("file"), value.get("anchor")) != task.step.integration_target:
                    errors.append(f"edit {number}: insertion outside the public SDK destination for this step")
                    continue
            if edit["file"] == integration and (edit.get("op") != "json_append" or edit.get("key") != "edits"):
                errors.append(f"edit {number}: use json_append with file, anchor and text for each SDK insertion")
            elif edit["file"].endswith((".c", ".h")) and edit.get("op", "replace") != "replace":
                errors.append(f"edit {number}: application code requires replace")
        if errors:
            files = {}
        else:
            files, errors = apply_edits(code, patch.edits, step_id=task.step.id)
        if integration in files:
            errors += [f"{integration}: {error}" for error in integration_document_errors(files[integration], task.case.get("integration_catalog", {}))]
        if errors:
            # Nothing is applied; the error file gives the candidate its own revision,
            # so its failed verification is never recorded against the base.
            files = {"PATCH_ERRORS.txt": f"{task.step.id} attempt {task.attempt}\n" + "\n".join(errors)}
        manifest_hash = task.case.manifest.hash
        candidate = make_snapshot(code.root, files, code.platform, manifest_hash,
                                  task.case.workdir / "snapshots", parent=code.revision,
                                  patch_errors=tuple(errors))
        self.last["candidate_revision"] = candidate.revision
        return candidate

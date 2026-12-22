"""A1: GraphRAG-assisted migration (MigrationController.migrate).

    require(case.max_attempts > 0)
    graph = build_graph(case.manifest) if graph is None else copy(graph)
    plan = plan_migration(graph, case)
    code, feedback = case.target_project, []; candidate = code
    while True:
        if plan.complete():
            feedback = verify(code, case)  # full checks remain mandatory
            if feedback.all_required_checks_passed: return archive_result(VERIFIED, ...)
            if feedback.blocked or not plan.reopen_impacted(feedback): break
        if generation_budget_exhausted: break
        step = plan.next_ready_step()
        if protocol.verify_before_generate and current_scope_not_yet_checked:
            feedback = verify(code, case, scope=accepted_steps + step, hardware=False)
            archive_existing_scope_proof(feedback)
            if feedback.blocked: break
            if feedback.scope_passed: plan.mark_complete(step); continue
        task = plan.for_step(step, base_revision=code.revision)
        context = graphrag_retrieve(graph, task, feedback)
        candidate = llm_migrate(code, context, task); graph.index_candidate(candidate)
        feedback = verify(candidate, case, scope=task.verification_scope, hardware=False)
        graph.record(candidate.revision, feedback)
        if feedback.blocked: break
        if not feedback.scope_passed: continue
        code = candidate; plan.mark_complete(step)
    return archive_result(REVIEW_REQUIRED, candidate, feedback, graph, case)

MigrationController is a state-dependent control object (architecture v2): its
phase moves PREPARING -> MIGRATING -> VERIFYING (-> MIGRATING after a
repairable final failure) -> DONE, and every transition is archived. One
preregistered budget covers every generation, including repairs. A candidate
becomes the base only after its scoped checks pass, so a rejected patch never
changes the base (invariant 1). A require() that fails inside retrieval or
generation ends the run with REVIEW_REQUIRED and the reason; it is never
converted into a pass. An opt-in protocol can verify the accepted code before
requesting an edit. These checks use A2 unchanged, consume no generation attempt,
and are archived separately from model-generated patches. Full verification is
still required after every step completes. A protocol can also set
max_attempts_per_step, which ends the run when that many patches for one step were
rejected on the same accepted code. Later steps cannot start before it passes, so
the remaining budget would only repeat the failure.
"""
from __future__ import annotations

import collections
import enum
from typing import Any

from .domain.models import Blocked, Case, CodeSnapshot, Outcome, RunOutcome, require


class Phase(str, enum.Enum):
    PREPARING = "PREPARING"
    MIGRATING = "MIGRATING"
    VERIFYING = "VERIFYING"
    DONE = "DONE"


class MigrationController:
    def __init__(self, builder: Any, planner: Any, retriever: Any, generator: Any, verifier: Any,
                 archive: Any):
        self.builder = builder
        self.planner = planner
        self.retriever = retriever
        self.generator = generator
        self.verifier = verifier
        self.archive = archive
        self.phase = Phase.PREPARING

    def _enter(self, phase: Phase) -> None:
        self.phase = phase
        self.archive.phase(phase.value)

    def _index(self, case: Case):
        def parse(graph, snap: CodeSnapshot) -> None:
            files = [f for f in case.permitted_sources() if f.endswith(".c")]
            self.builder.parse_sources(graph, snap.root, files, "TARGET", revision=snap.revision,
                                       artifact_prefix="firmware/")
        return parse

    def migrate(self, case: Case, graph: Any = None, label: str = "migration") -> Outcome:
        self.archive.start(case, label)
        self._enter(Phase.PREPARING)
        require(case.budget() > 0, "case.max_attempts must be positive")
        graph = self.builder.build_graph(case) if graph is None else graph.copy()
        try:
            plan = self.planner.plan_migration(graph, case)
        except Blocked as e:
            self._enter(Phase.DONE)
            return self.archive.archive_result(RunOutcome.REVIEW_REQUIRED, case.target_project, None,
                                               graph, case, f"planning blocked: {e.reason}", 0,
                                               seed=case.target_project)
        self.archive.record_plan(plan)
        index = self._index(case)
        code: CodeSnapshot = case.target_project
        candidate: CodeSnapshot = code
        feedback = None
        graph.index_candidate(code, index)
        reason = "budget exhausted before every step passed"
        used = 0
        self._enter(Phase.MIGRATING)
        # Explicit exploratory policy; the original protocols retain generation-first execution.
        prechecked = set()
        step_limit = case.protocol.get("max_attempts_per_step")
        tried = collections.Counter()       # generations per (step, accepted revision)
        while True:
            if plan.complete():
                self._enter(Phase.VERIFYING)
                feedback = self.verifier.verify(code, case, plan=plan)
                graph.record(code.revision, feedback, tuple(s.id for s in plan.steps))
                self.archive.record_final(f"after-attempt-{used:02d}", code, feedback)
                if feedback.all_required_checks_passed:
                    self._enter(Phase.DONE)
                    return self.archive.archive_result(
                        RunOutcome.VERIFIED, code, feedback, graph, case,
                        f"every required check passed under {case.protocol_id}", used,
                        seed=case.target_project)
                if feedback.blocked:
                    reason = f"full verification blocked: {feedback.diagnostics_text()}"
                    break
                if not plan.reopen_impacted(feedback):
                    reason = f"full verification failed and no step could be implicated: " \
                             f"{feedback.diagnostics_text()}"
                    break
                # A full-scope failure requires repair; do not repeatedly pass the
                # same scoped checks on the unchanged revision after reopening.
                prechecked.update((s.id, code.revision) for s in plan.steps)
                self._enter(Phase.MIGRATING)
            if used >= case.budget():
                break
            step = plan.next_ready_step()
            if step is None:
                reason = "no ready step"
                break
            key = (step.id, code.revision)
            if case.protocol.get("verify_before_generate") and key not in prechecked:
                prechecked.add(key)
                scope = tuple(plan.accepted()) + (step.id,)
                feedback = self.verifier.verify(code, case, scope=scope, hardware=False, plan=plan)
                graph.record(code.revision, feedback, scope)
                self.archive.record_precheck(step, code, feedback)
                if feedback.blocked:
                    reason = f"{step.id}: precheck BLOCKED: {feedback.diagnostics_text()}"
                    break
                if feedback.scope_passed:
                    plan.mark_complete(step)
                    candidate = code
                    continue
            if step_limit and tried[key] >= step_limit:
                reason = f"{step.id}: no patch accepted in {step_limit} attempts on the same code"
                break
            tried[key] += 1
            used += 1
            attempt = used
            task = plan.for_step(step, base_revision=code.revision)
            context, exchange, cand = None, {}, None
            try:
                context = self.retriever.graphrag_retrieve(graph, task, feedback)
                cand = self.generator.llm_migrate(code, context, task, feedback)
            except Blocked as e:
                # A retrieval block occurs before A7 and has no model exchange.
                exchange = dict(getattr(self.generator, "last", {})) if context is not None else {}
                self.archive.record_attempt(attempt, task, context, exchange, code, None, None,
                                            False, dict(self.retriever.last_trace), blocked=e.reason)
                reason = f"{task.step.id}: {e.reason}"
                break
            candidate = cand
            exchange = dict(self.generator.last)
            graph.index_candidate(candidate, index)
            feedback = self.verifier.verify(candidate, case, scope=task.verification_scope,
                                            hardware=False, plan=plan)
            graph.record(candidate.revision, feedback, task.verification_scope)
            accepted = feedback.scope_passed and not feedback.blocked
            self.archive.record_attempt(attempt, task, context, exchange, code, candidate, feedback,
                                        accepted, dict(self.retriever.last_trace))
            if feedback.blocked:
                reason = f"{task.step.id}: {feedback.diagnostics_text()}"
                break
            if not feedback.scope_passed:
                continue
            code = candidate
            plan.mark_complete(step)
        self._enter(Phase.DONE)
        return self.archive.archive_result(RunOutcome.REVIEW_REQUIRED, candidate, feedback, graph,
                                           case, reason, used, seed=case.target_project)

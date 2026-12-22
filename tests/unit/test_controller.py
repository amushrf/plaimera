"""A1 with fake collaborators: budget, base movement, blocking, repair."""
import pathlib
import tempfile
import unittest

from plaimera.pipeline import MigrationController
from plaimera.artifacts import EvidenceArchive
from plaimera.domain.models import (Blocked, Case, CheckResult, CheckStatus, CodeSnapshot, Context,
                              Feedback, MigrationStep, RunOutcome, Stage, Task)


class FakeRig:
    def describe(self):
        return {"rig": "fake"}


def snap(root, rev):
    return CodeSnapshot(root, rev, "WB55", ())


class FakeGraph:
    def __init__(self):
        self.history, self.records = [], []

    def copy(self):
        return self

    def index_candidate(self, s, parse):
        self.history.append(s.revision)

    def record(self, rev, fb, steps=()):
        self.records.append(rev)

    def to_json(self, path):
        pathlib.Path(path).write_text("{}")


class FakeBuilder:
    def build_graph(self, case):
        return FakeGraph()

    def parse_sources(self, *a, **k):
        pass


class FakePlan:
    def __init__(self, ids, case):
        self.steps = [MigrationStep(i, "mapping", i, "ONE_TO_ONE", (i,), ("x",), (), (), (), (), ())
                      for i in ids]
        self.done, self.case, self.attempts, self.reopened = [], case, {}, 0

    def accepted(self):
        return list(self.done)

    def next_ready_step(self):
        return next((s for s in self.steps if s.id not in self.done), None)

    def for_step(self, step, base_revision):
        self.attempts[step.id] = self.attempts.get(step.id, 0) + 1
        return Task(step, base_revision, tuple(self.done) + (step.id,), step.concepts, self.case,
                    self.attempts[step.id])

    def mark_complete(self, step):
        self.done.append(step.id)

    def complete(self):
        return len(self.done) == len(self.steps)

    def reopen_impacted(self, fb):
        if self.reopened:
            return False
        self.reopened += 1
        self.done.pop()
        return True

    def to_dict(self):
        return {}


class FakePlanner:
    def __init__(self, ids):
        self.ids = ids

    def plan_migration(self, graph, case):
        return FakePlan(self.ids, case)


class FakeRetriever:
    last_trace = {}

    def graphrag_retrieve(self, graph, task, feedback):
        return Context((), (), 0, 100)


class FakeGenerator:
    def __init__(self, root):
        self.root, self.n, self.last = root, 0, {}
        self.tasks, self.feedback = [], []

    def llm_migrate(self, code, context, task, feedback=None):
        self.n += 1
        self.tasks.append(task)
        self.feedback.append(feedback)
        self.last = {"prompt": "p", "patch": {"n": self.n}, "model": {}}
        return CodeSnapshot(self.root, f"r{self.n}", "WB55", (), (), code.revision)


class FakeVerifier:
    """Scoped verdicts by candidate number; the final verdict from a list."""

    def __init__(self, scoped_fail=(), finals=(), blocked_at=None):
        self.scoped_fail, self.finals, self.blocked_at = set(scoped_fail), list(finals), blocked_at
        self.calls = []

    def verify(self, code, case, scope=None, hardware=True, plan=None):
        self.calls.append((code.revision, scope is None))
        fb = Feedback(code.revision, scope, hardware)
        n = int(code.revision[1:])
        if scope is None:
            status = self.finals.pop(0) if self.finals else CheckStatus.PASS
            for s in Stage:
                fb.record(CheckResult(s, CheckStatus.PASS if s != Stage.BEHAVIOR else status,
                                      code.revision, None, ("x",) if status != CheckStatus.PASS else ()))
            return fb
        status = CheckStatus.BLOCKED if n == self.blocked_at else (
            CheckStatus.FAIL if n in self.scoped_fail else CheckStatus.PASS)
        for s in (Stage.BUILD, Stage.STATIC, Stage.HOST_TESTS):
            fb.record(CheckResult(s, status, code.revision, scope))
            if status != CheckStatus.PASS:
                break
        return fb


def make(budget, steps, verifier, tmp):
    root = pathlib.Path(tmp)
    case = Case(id="c", protocol={"id": "p", "max_attempts": budget}, spec={"permitted_sources": []},
                target_project=snap(root, "r0"), model=None, rig=FakeRig(), workdir=str(root),
                manifest=type("M", (), {"hash": "h", "entries": (), "paths": {}})())
    ctl = MigrationController(FakeBuilder(), FakePlanner(steps), FakeRetriever(), FakeGenerator(root),
                              verifier, EvidenceArchive(root / "runs"))
    return ctl, case


class ControllerTest(unittest.TestCase):
    def test_retrieval_block_does_not_reuse_previous_model_exchange(self):
        with tempfile.TemporaryDirectory() as tmp:
            ctl, case = make(4, ["A", "B"], FakeVerifier(), tmp)
            def retrieve(graph, task, feedback):
                if task.step.id == "B":
                    raise Blocked("context overflow")
                return Context((), (), 0, 100)
            ctl.retriever.graphrag_retrieve = retrieve
            out = ctl.migrate(case)
            self.assertEqual(ctl.generator.n, 1)
            self.assertEqual(out.summary["attempts"][-1]["prompt_chars"], 0)
            self.assertEqual(out.status, RunOutcome.REVIEW_REQUIRED)

    def test_verified_after_all_steps_and_full_pass(self):
        v = FakeVerifier()
        ctl, case = make(5, ["A", "B"], v, tempfile.mkdtemp())
        out = ctl.migrate(case)
        self.assertEqual(out.status, RunOutcome.VERIFIED)
        self.assertEqual(out.revision, "r2")
        self.assertEqual(v.calls[-1], ("r2", True))        # full verification once, at the end

    def test_failed_candidate_does_not_move_the_base(self):
        v = FakeVerifier(scoped_fail={1})
        ctl, case = make(5, ["A", "B"], v, tempfile.mkdtemp())
        out = ctl.migrate(case)
        self.assertEqual(out.status, RunOutcome.VERIFIED)
        attempts = out.summary["attempts"]
        self.assertEqual([a["accepted"] for a in attempts], [False, True, True])

    def test_budget_is_shared_and_exhaustion_is_review_required(self):
        v = FakeVerifier(scoped_fail={1, 2, 3})
        ctl, case = make(3, ["A", "B"], v, tempfile.mkdtemp())
        out = ctl.migrate(case)
        self.assertEqual(out.status, RunOutcome.REVIEW_REQUIRED)
        self.assertEqual(out.attempts_used, 3)

    def test_blocked_feedback_stops_the_run(self):
        v = FakeVerifier(blocked_at=1)
        ctl, case = make(9, ["A", "B"], v, tempfile.mkdtemp())
        out = ctl.migrate(case)
        self.assertEqual((out.status, out.attempts_used), (RunOutcome.REVIEW_REQUIRED, 1))

    def test_final_failure_reopens_then_passes(self):
        v = FakeVerifier(finals=[CheckStatus.FAIL, CheckStatus.PASS])
        ctl, case = make(9, ["A", "B"], v, tempfile.mkdtemp())
        out = ctl.migrate(case)
        self.assertEqual(out.status, RunOutcome.VERIFIED)
        self.assertEqual(sum(1 for c in v.calls if c[1]), 2)

    def test_final_failure_without_repair_target(self):
        v = FakeVerifier(finals=[CheckStatus.FAIL, CheckStatus.FAIL])
        ctl, case = make(9, ["A"], v, tempfile.mkdtemp())
        out = ctl.migrate(case)
        self.assertEqual(out.status, RunOutcome.REVIEW_REQUIRED)


if __name__ == "__main__":
    unittest.main()

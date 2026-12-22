import unittest

from plaimera.domain.models import (Blocked, Case, CheckResult, CheckStatus, Episode, Feedback, Stage,
                              TimingSpec, require)


def result(stage, status, rev="r1", scope=None):
    return CheckResult(stage=stage, status=status, revision=rev, scope=scope, tests_run=("t",))


class FeedbackTest(unittest.TestCase):
    def test_flags_start_false_and_derive_from_results(self):
        fb = Feedback("r1", ("S1",), hardware=False)
        self.assertFalse(fb.scope_passed)
        self.assertFalse(fb.all_required_checks_passed)
        for s in (Stage.BUILD, Stage.STATIC):
            fb.record(result(s, CheckStatus.PASS, scope=("S1",)))
        self.assertFalse(fb.scope_passed)            # HOST_TESTS missing
        fb.record(result(Stage.HOST_TESTS, CheckStatus.PASS, scope=("S1",)))
        self.assertTrue(fb.scope_passed)
        self.assertFalse(fb.all_required_checks_passed)   # scoped, no hardware

    def test_full_pass_needs_hardware_stages(self):
        fb = Feedback("r1", None, hardware=True)
        for s in Stage:
            fb.record(result(s, CheckStatus.PASS))
        self.assertTrue(fb.all_required_checks_passed)

    def test_blocked_result_or_episode(self):
        fb = Feedback("r1", None, hardware=True)
        fb.record(result(Stage.BUILD, CheckStatus.BLOCKED))
        self.assertTrue(fb.blocked)
        fb2 = Feedback("r1", None, hardware=True)
        fb2.attach([Episode("e", "r1", "fixture", 1, "b", "hil", CheckStatus.BLOCKED, None, None, {})])
        self.assertTrue(fb2.blocked)

    def test_evidence_of_another_revision_is_refused(self):
        fb = Feedback("r1", None, hardware=False)
        with self.assertRaises(Blocked):
            fb.record(result(Stage.BUILD, CheckStatus.PASS, rev="r2"))


class TimingSpecTest(unittest.TestCase):
    def spec(self, kind):
        return TimingSpec("x", "o", kind, "difference", "median", -10.0, 10.0, 0.05, 100, 3, 1)

    def test_equivalence_needs_both_bounds(self):
        s = self.spec("EQUIVALENCE")
        self.assertEqual(s.decide((-5, 5)), CheckStatus.PASS)
        self.assertEqual(s.decide((-11, 5)), CheckStatus.FAIL)
        self.assertEqual(s.decide((-5, 10)), CheckStatus.FAIL)     # strict inequality

    def test_non_inferiority_upper_only(self):
        s = self.spec("NON_INFERIORITY")
        self.assertEqual(s.decide((-100, 9)), CheckStatus.PASS)
        self.assertEqual(s.decide((0, 11)), CheckStatus.FAIL)

    def test_unsupported_design_blocks(self):
        with self.assertRaises(Blocked):
            self.spec("SUPERIORITY").decide((0, 1))


class CaseTest(unittest.TestCase):
    def test_case_is_frozen(self):
        c = Case(id="x", protocol={"max_attempts": 3})
        with self.assertRaises(AttributeError):
            c.id = "y"
        self.assertEqual(c.with_fields(id="y").id, "y")

    def test_require(self):
        require(True, "ok")
        with self.assertRaises(Blocked) as cm:
            require(False, "reason")
        self.assertEqual(cm.exception.reason, "reason")


if __name__ == "__main__":
    unittest.main()

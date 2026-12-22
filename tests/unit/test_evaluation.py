import json
import pathlib
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from tests import ble_checks
from plaimera.domain.models import (Case, CheckResult, CheckStatus, CodeSnapshot,
                                     Feedback, RunOutcome, Stage)
from plaimera.studies.method_evaluation import MethodEvaluation


class FinalJudgmentTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.workdir = pathlib.Path(tmp.name)
        firmware = self.workdir / "firmware"
        firmware.mkdir()
        self.source = firmware / "target.c"
        self.source.write_text("/* candidate */\n")
        revision, _ = CodeSnapshot.identity(firmware, "case-hash", "WB55")
        snapshot_dir = self.workdir / "snapshots" / revision
        snapshot_dir.mkdir(parents=True)
        self.source = firmware.rename(snapshot_dir / "firmware") / self.source.name
        spec = {"target": {"integration_edits": "integration.json"}}
        self.case = Case(
            workdir=self.workdir, manifest=SimpleNamespace(hash="case-hash"),
            target_project=SimpleNamespace(platform="WB55"),
            spec=spec, checks=ble_checks().Checks(spec),
        )
        self.outcome = SimpleNamespace(status=RunOutcome.VERIFIED, revision=revision,
                                       summary={}, reason="", attempts_used=1)
        self.verifier = Mock()
        self.toolchain = Mock()
        self.programs = Mock()
        self.system = SimpleNamespace(case=self.case, verifier=self.verifier,
                                      toolchain=self.toolchain, programs=self.programs)

    def software_feedback(self, static_status):
        revision = self.outcome.revision
        feedback = Feedback(revision, None, False)
        feedback.record(CheckResult(Stage.BUILD, CheckStatus.PASS, revision, None))
        diagnostics = () if static_status == CheckStatus.PASS else ("obligation CPU2_BRINGUP failed",)
        feedback.record(CheckResult(Stage.STATIC, static_status, revision, None,
                                    diagnostics=diagnostics))
        if static_status == CheckStatus.PASS:
            feedback.record(CheckResult(Stage.HOST_TESTS, CheckStatus.PASS, revision, None))
        return feedback

    def test_omitted_obligation_prevents_a_verified_trial(self):
        self.verifier.verify.return_value = self.software_feedback(CheckStatus.FAIL)
        judgment = MethodEvaluation.independent_final_check(self.system, self.outcome)

        snap, judge = self.verifier.verify.call_args.args
        self.assertEqual(snap.revision, self.outcome.revision)
        self.assertEqual(judge.workdir, self.workdir / "final_check")
        self.assertEqual(self.verifier.verify.call_args.kwargs, {"hardware": False})
        self.assertEqual(judgment["status"], "FAIL")
        self.assertIn("CPU2_BRINGUP", judgment["reason"])
        self.programs.harness.assert_not_called()
        row = MethodEvaluation.measure_trial("t", "llm_only", 1, self.outcome, judgment, 0)
        self.assertFalse(row["verified"])
        self.assertEqual(json.loads(json.dumps(row))["final_judgment"], judgment)

    def test_changed_candidate_blocks_judgment_before_build(self):
        self.source.write_text("/* changed after migration */\n")
        judgment = MethodEvaluation.independent_final_check(self.system, self.outcome)

        self.assertEqual(judgment["status"], "BLOCKED")
        self.assertIn("does not match", judgment["reason"])
        self.verifier.verify.assert_not_called()
        self.toolchain.build_host.assert_not_called()

    def test_passing_software_checks_still_run_the_held_out_scenario(self):
        self.verifier.verify.return_value = self.software_feedback(CheckStatus.PASS)
        self.toolchain.build_host.return_value = SimpleNamespace(ok=True, blocked=None)
        self.programs.harness.return_value = SimpleNamespace(passed=True, trace=None)
        judgment = MethodEvaluation.independent_final_check(self.system, self.outcome)

        self.assertEqual(judgment["status"], "PASS")
        self.assertEqual(judgment["verification"]["revision"], self.outcome.revision)
        self.assertIn("7", self.programs.harness.call_args.args[2])

    def test_unavailable_verifier_blocks_the_trial(self):
        self.verifier.verify.return_value = self.software_feedback(CheckStatus.BLOCKED)
        judgment = MethodEvaluation.independent_final_check(self.system, self.outcome)
        row = MethodEvaluation.measure_trial("t", "llm_only", 1, self.outcome, judgment, 0)

        self.assertTrue(row["blocked"])
        self.assertFalse(row["verified"])
        self.programs.harness.assert_not_called()

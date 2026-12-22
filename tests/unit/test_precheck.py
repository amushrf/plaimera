"""Verification-first control: existing proof is distinct from model success."""
import json
import pathlib
import tempfile
import unittest

from plaimera.domain.models import CheckStatus, RunOutcome
from plaimera.stages.evaluate.a15_evaluation import score_trial
from scripts.pilot_summary import pilot_exit_status
from tests.unit.test_controller import FakeVerifier, make


class ExistingVerifier(FakeVerifier):
    def __init__(self, passing=(), blocked=False, **kw):
        super().__init__(scoped_fail={0}, **kw)
        self.passing, self.blocked = set(passing), blocked

    def verify(self, code, case, scope=None, **kw):
        # Candidate checks use the regular fake verifier; the unchanged seed can
        # satisfy specified scopes, fail a scope, or have a missing build input.
        if scope is not None and code.revision == 'r0':
            self.scoped_fail = set() if scope[-1] in self.passing else {0}
            self.blocked_at = 0 if self.blocked else None
        return super().verify(code, case, scope=scope, **kw)


def setup(verifier, steps=('A', 'B'), budget=1):
    ctl, case = make(budget, steps, verifier, tempfile.mkdtemp())
    return ctl, case.with_fields(protocol={**dict(case.protocol), 'verify_before_generate': True})


class PrecheckTest(unittest.TestCase):
    def test_existing_step_is_proven_then_only_unmet_scope_is_generated(self):
        v = ExistingVerifier(passing={'A'})
        ctl, case = setup(v)
        out = ctl.migrate(case)
        self.assertEqual(out.status, RunOutcome.VERIFIED)
        self.assertEqual(out.attempts_used, 1)
        self.assertEqual([t.step.id for t in ctl.generator.tasks], ['B'])
        self.assertEqual(ctl.generator.tasks[0].verification_scope, ('A', 'B'))
        self.assertEqual(ctl.generator.tasks[0].attempt, 1)
        self.assertEqual(ctl.generator.feedback[0].revision, 'r0')
        self.assertFalse(ctl.generator.feedback[0].scope_passed)
        checks = out.summary['prechecks']
        self.assertEqual([c['passed'] for c in checks], [True, False])
        self.assertEqual([c['revision'] for c in checks], ['r0', 'r0'])
        self.assertEqual(len(out.summary['attempts']), 1)
        self.assertEqual(v.calls[-1], ('r1', True))
        for c in checks:
            proof = json.loads((out.archive / c['feedback']).read_text())
            self.assertEqual(proof['revision'], c['revision'])
            self.assertEqual(proof['scope'], list(c['scope']))
        self.assertEqual(len(list((out.archive / 'calls').iterdir())), 1)

    def test_all_existing_steps_still_require_full_verification(self):
        ctl, case = setup(ExistingVerifier(passing={'A', 'B'}))
        out = ctl.migrate(case)
        self.assertEqual((out.status, out.attempts_used), (RunOutcome.VERIFIED, 0))
        self.assertEqual(out.revision, 'r0')
        self.assertEqual(ctl.generator.n, 0)
        self.assertEqual(out.summary['attempts'], [])
        self.assertEqual(ctl.verifier.calls[-1], ('r0', True))
        # Existing scopes are not accepted model patches or a successful model probe.
        result = {'rows': [{'accepted_patches': 0, 'preverified_scopes': 2, 'blocked': False}],
                  'missing_trials': 0}
        self.assertEqual(pilot_exit_status(result, 'model_precheck')[0], 2)
        result['rows'][0]['accepted_patches'] = 1
        status, message = pilot_exit_status(result, 'model_precheck')
        self.assertEqual(status, 0)
        self.assertIn('NOT assessed', message)
        self.assertNotIn('HOST_VALIDATED', message)

    def test_blocked_precheck_stops_without_model_attempt(self):
        ctl, case = setup(ExistingVerifier(blocked=True))
        out = ctl.migrate(case)
        self.assertEqual((out.status, out.attempts_used), (RunOutcome.REVIEW_REQUIRED, 0))
        self.assertEqual(ctl.generator.n, 0)
        self.assertIn('precheck BLOCKED', out.reason)
        row = score_trial('c', 'graphrag_spl', 1, out, {'status': 'NOT_RUN'}, 1)
        self.assertTrue(row['blocked'])
        self.assertEqual(row['build_failures'], 0)

    def test_full_failure_reopens_for_real_repair_not_repeated_seed_pass(self):
        ctl, case = setup(ExistingVerifier(passing={'A'}, finals=[CheckStatus.FAIL, CheckStatus.PASS]),
                          steps=('A',))
        out = ctl.migrate(case)
        self.assertEqual((out.status, out.attempts_used), (RunOutcome.VERIFIED, 1))
        self.assertEqual(ctl.generator.n, 1)
        self.assertEqual(len(out.summary['prechecks']), 1)
        self.assertEqual(sum(final for _, final in ctl.verifier.calls), 2)

    def test_full_failure_at_budget_cannot_consume_an_extra_attempt(self):
        ctl, case = setup(ExistingVerifier(finals=[CheckStatus.FAIL]), steps=('A',))
        out = ctl.migrate(case)
        self.assertEqual((out.status, out.attempts_used), (RunOutcome.REVIEW_REQUIRED, 1))
        self.assertEqual(ctl.generator.n, 1)

    def test_failed_precheck_not_repeated_and_repair_feedback_preserved(self):
        v = FakeVerifier(scoped_fail={0, 1, 2})
        ctl, case = setup(v, steps=('A',), budget=2)
        out = ctl.migrate(case)
        self.assertEqual(out.attempts_used, 2)
        self.assertEqual(len(out.summary['prechecks']), 1)
        self.assertEqual([f.revision for f in ctl.generator.feedback], ['r0', 'r1'])
        self.assertFalse(any(a['accepted'] for a in out.summary['attempts']))

    def limited(self, verifier, steps, budget, limit):
        ctl, case = make(budget, steps, verifier, tempfile.mkdtemp())
        return ctl, case.with_fields(protocol={**dict(case.protocol), 'max_attempts_per_step': limit})

    def test_stuck_step_ends_the_trial_before_the_budget(self):
        ctl, case = self.limited(FakeVerifier(scoped_fail=set(range(30))), ['A', 'B'], 26, 5)
        out = ctl.migrate(case)
        self.assertEqual((out.status, out.attempts_used, ctl.generator.n), (RunOutcome.REVIEW_REQUIRED, 5, 5))
        self.assertIn('A: no patch accepted in 5 attempts', out.reason)

    def test_limit_counts_each_step_on_its_own(self):
        # Two rejected patches, then an accepted one, for each step.
        ctl, case = self.limited(FakeVerifier(scoped_fail={1, 2, 4, 5}), ['A', 'B'], 26, 3)
        out = ctl.migrate(case)
        self.assertEqual((out.status, out.attempts_used), (RunOutcome.VERIFIED, 6))

    def test_pilot_applies_both_rules_and_other_protocols_do_not(self):
        root = pathlib.Path(__file__).resolve().parents[2] / 'cases' / 'legacy' / 'case1_ble_temperature_oled_baseline_v4tov5'
        pilot = json.loads((root / 'protocol_pilot.json').read_text())
        self.assertTrue(pilot['verify_before_generate'])
        self.assertEqual((pilot['max_attempts'], pilot['max_attempts_per_step']), (26, 5))
        for name in ('rehearsal', 'acceptance', 'model_smoke'):
            other = json.loads((root / f'protocol_{name}.json').read_text())
            self.assertFalse({'verify_before_generate', 'max_attempts_per_step'} & set(other))

    def test_old_protocols_remain_generation_first(self):
        ctl, case = make(1, ['A'], FakeVerifier(), tempfile.mkdtemp())
        out = ctl.migrate(case)
        self.assertEqual(out.attempts_used, 1)
        self.assertEqual(out.summary['prechecks'], [])
        self.assertEqual(ctl.generator.tasks[0].step.id, 'A')

    def test_probe_protocol_is_distinct_frozen_and_requires_real_model(self):
        root = pathlib.Path(__file__).resolve().parents[2] / 'cases' / 'legacy' / 'case1_ble_temperature_oled_baseline_v4tov5'
        probe = json.loads((root / 'protocol_model_precheck.json').read_text())
        original = json.loads((root / 'protocol_model_smoke.json').read_text())
        self.assertEqual(probe['max_attempts'], 1)
        self.assertTrue(probe['verify_before_generate'])
        self.assertTrue(probe['require_actual_model'])
        self.assertTrue(probe['frozen'])
        self.assertNotEqual(probe['id'], original['id'])
        self.assertNotIn('verify_before_generate', original)
        for gate in ('baseline_suite', 'suite', 'timing_specs', 'accepted_evidence_origins'):
            self.assertEqual(probe[gate], original[gate])

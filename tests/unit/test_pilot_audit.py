"""Pilot measurements: trimming, repeated rejected edits, and failure attribution."""
import dataclasses
import json
import pathlib
import tempfile
import unittest
from types import SimpleNamespace

from plaimera.artifacts import EvidenceArchive, failure_kind
from plaimera.adapters.toolchain import build_failure_kind
from plaimera.domain.models import (Blocked, CheckResult, CheckStatus, Context, ContextItem,
                                    Feedback, RunOutcome, Stage)
from plaimera.prompts.migration import make_prompt
from plaimera.stages.evaluate.a15_evaluation import score_trial
from plaimera.stages.migrate.generate.a07_generator import Generator
from tests import ble_checks

startup_ownership_diagnostics = ble_checks().startup_ownership_diagnostics
from tests.unit import test_controller, test_generator


class BudgetModel(test_generator.Recorded):
    def __init__(self):
        super().__init__({'edits': [], 'rationale': 'test', 'citations': ['task:contract']})
        self.calls = 0
        self.config = {'context_tokens': 100000, 'output_tokens': 128}

    def prompt_tokens(self, prompt):
        return len(prompt) + 17  # Include a known wrapper overhead in this fixture.

    def fits(self, prompt):
        return self.prompt_tokens(prompt) + self.config['output_tokens'] <= self.config['context_tokens']

    def generate_patch(self, prompt, task):
        self.calls += 1
        return super().generate_patch(prompt, task)


class PackingTest(unittest.TestCase):
    setUp = test_generator.GeneratorTest.setUp

    def context(self):
        return Context((ContextItem('required', 'DocSpan', 'must retain', 'r', True, 1, tokens=3),
                        ContextItem('optional1', 'DocSpan', 'x' * 600, 'o1', False, .8, tokens=150),
                        ContextItem('optional2', 'DocSpan', 'y' * 700, 'o2', False, .7, tokens=175)),
                       ('r', 'o1', 'o2'), 328, 1000)

    def model(self, margin=40):
        model = BudgetModel()
        task = test_generator.task(self.case)
        required = dataclasses.replace(self.context(), items=self.context().items[:1])
        prompt = make_prompt(self.code, task, 'TRANSLATE', required, None)
        model.config['context_tokens'] = model.prompt_tokens(prompt) + 128 + margin
        return model, task

    def test_actual_trimming_reports_retrieved_packed_dropped_and_token_limits(self):
        model, task = self.model()
        g = Generator(model)
        g.llm_migrate(self.code, self.context(), task)
        p = g.last['packing']
        self.assertEqual(p['retrieved_ids'], ['required', 'optional1', 'optional2'])
        self.assertEqual(p['packed_ids'], ['required'])
        self.assertEqual(p['dropped_ids'], ['optional1', 'optional2'])
        self.assertTrue(set(p['required_ids']) <= set(p['packed_ids']))
        self.assertGreater(p['initial_prompt_tokens'], p['prompt_limit'])
        self.assertLessEqual(p['final_prompt_tokens'], p['prompt_limit'])
        self.assertEqual((p['retrieved_evidence_tokens'], p['packed_evidence_tokens']), (328, 3))
        self.assertEqual(p['trimming_reason'], 'prompt_context_limit')
        self.assertEqual(model.calls, 1)

    def test_near_limit_alone_is_not_reported_as_trimming(self):
        model, task = self.model(margin=100000)
        g = Generator(model)
        g.llm_migrate(self.code, self.context(), task)
        self.assertEqual(g.last['packing']['dropped_ids'], [])
        self.assertIsNone(g.last['packing']['trimming_reason'])
        self.assertEqual(g.last['packing']['initial_prompt_tokens'], g.last['packing']['final_prompt_tokens'])

    def test_mandatory_overflow_preserves_packing_proof_without_model_call(self):
        model, task = self.model(margin=-1)
        g = Generator(model)
        with self.assertRaisesRegex(Blocked, 'mandatory evidence'):
            g.llm_migrate(self.code, self.context(), task)
        self.assertEqual(model.calls, 0)
        self.assertEqual(g.last['packing']['packed_ids'], ['required'])
        self.assertEqual(g.last['packing']['dropped_ids'], ['optional1', 'optional2'])
        self.assertFalse(g.last['generation_invoked'])
        archive = EvidenceArchive(pathlib.Path(self.tmp) / 'audit')
        case = self.case.with_fields(manifest=SimpleNamespace(hash='h', entries=(), paths={}), model=None, rig=None)
        archive.start(case, 'overflow')
        archive.record_attempt(1, task, self.context(), g.last, self.code, None, None, False, {},
                               blocked='mandatory evidence overflow')
        self.assertEqual(list((archive.run_dir / 'calls').iterdir()), [])
        proof = json.loads(next((archive.run_dir / 'attempts').glob('*/metadata.json')).read_text())
        self.assertFalse(proof['generation_invoked'])
        self.assertEqual(proof['packing']['packed_ids'], ['required'])


class RepairAuditTest(unittest.TestCase):
    def test_repeated_rejected_edits_are_recorded_without_early_stopping(self):
        ctl, case = test_controller.make(26, ['A'], test_controller.FakeVerifier(scoped_fail=set(range(1, 27))),
                                         tempfile.mkdtemp())
        original = ctl.generator.llm_migrate

        def generate(*args, **kwargs):
            candidate = original(*args, **kwargs)
            # Rationale and model attempt metadata change; ordered edits stay equal.
            ctl.generator.last['patch'] = {'edits': [], 'rationale': str(ctl.generator.n), 'attempt': ctl.generator.n}
            ctl.generator.last['packing'] = {'retrieved_ids': ['a', 'b'], 'packed_ids': ['a'], 'dropped_ids': ['b']}
            return candidate

        ctl.generator.llm_migrate = generate
        outcome = ctl.migrate(case)
        records = outcome.summary['attempts']
        self.assertEqual(outcome.status, RunOutcome.REVIEW_REQUIRED)
        self.assertEqual((outcome.attempts_used, ctl.generator.n), (26, 26))
        self.assertIsNone(records[0]['repair_status'])
        self.assertEqual([r['duplicate_of_attempt'] for r in records[1:]], [1] * 25)
        self.assertEqual([r['repair_status'] for r in records[1:]], ['STALLED'] * 25)
        self.assertEqual(len({r['patch_fingerprint'] for r in records}), 1)
        metadata = json.loads(next((outcome.archive / 'calls').glob('26-*/metadata.json')).read_text())
        self.assertEqual(metadata['repair_status'], 'STALLED')
        self.assertEqual(metadata['packing']['dropped_ids'], ['b'])
        row = score_trial('t', 'graphrag_spl', 1, outcome, {'status': 'NOT_RUN'}, 1)
        self.assertEqual(row['stalled_attempts'], 25)
        self.assertEqual(row['compiler_failures'], 0)
        self.assertEqual(row['unclassified_build_failures'], 26)

    def test_fingerprint_ignores_key_order_but_respects_base_scope_and_edit_order(self):
        root = pathlib.Path(tempfile.mkdtemp())
        ctl, case = test_controller.make(6, ['A', 'B'], test_controller.FakeVerifier(), str(root))
        archive = EvidenceArchive(root / 'audit')
        archive.start(case, 'test')
        plan = test_controller.FakePlan(['A', 'B'], case)
        base = test_controller.snap(root, 'r0')
        edits = [{'file': 'a.c', 'op': 'replace', 'old': 'x', 'new': 'y'},
                 {'file': 'a.c', 'op': 'replace', 'old': 'y', 'new': 'z'}]
        for n, step, revision, patch_edits, accepted in (
                (1, 0, 'r0', edits, False),
                (2, 0, 'r0', list(reversed(edits)), False),
                (3, 0, 'r1', edits, False),
                (4, 1, 'r0', edits, False),
                (5, 0, 'r0', [dict(reversed(list(e.items()))) for e in edits], False),
                (6, 0, 'r0', edits, True)):
            task = plan.for_step(plan.steps[step], revision)
            archive.record_attempt(n, task, None, {'patch': {'edits': patch_edits}},
                                   test_controller.snap(root, revision), None, None, accepted, {})
        self.assertEqual([r['duplicate_of_attempt'] for r in archive.attempts], [None, None, None, None, 1, 1])
        self.assertEqual([r['repair_status'] for r in archive.attempts], [None] * 4 + ['STALLED', None])


class FailureKindTest(unittest.TestCase):
    def feedback(self, component=None, status=CheckStatus.FAIL):
        fb = Feedback('r', ('A',), False)
        fb.record(CheckResult(Stage.BUILD, status, 'r', ('A',), ('error',),
                              {'failed_component': component, 'failure_kind': component + '_compile'} if component else {}))
        return fb

    def test_patch_errors_cross_compile_host_compile_and_environment_are_distinct(self):
        candidate = SimpleNamespace(patch_errors=('bad anchor',))
        self.assertEqual(failure_kind(candidate, self.feedback(), {}, ''), 'patch_rejection')
        candidate.patch_errors = ()
        self.assertEqual(failure_kind(candidate, self.feedback('cross'), {}, ''), 'cross_compile')
        self.assertEqual(failure_kind(candidate, self.feedback('host'), {}, ''), 'host_compile')
        self.assertEqual(failure_kind(candidate, self.feedback('host', CheckStatus.BLOCKED), {}, ''), 'build_environment')
        self.assertEqual(failure_kind(None, None, {'patch': {'edits': []}}, 'bad citation'), 'patch_guard')

    def test_python_integration_failure_is_not_a_compiler_failure(self):
        self.assertEqual(build_failure_kind("ERROR: invalid integration edits: bad anchor", "cross"), 'patch_rejection')
        self.assertEqual(build_failure_kind("Traceback (most recent call last):\nKeyError: 'anchor'", "cross"), 'build_unclassified')
        self.assertEqual(build_failure_kind("make: *** [Makefile:80: project] Error 1", "cross"), 'build_unclassified')
        self.assertEqual(build_failure_kind("custom_app.c:24:3: error: implicit declaration of function 'APP_BLE_Init'", "cross"), 'cross_compile')
        self.assertEqual(build_failure_kind("/usr/sbin/ld: cannot find libasan.so\ncollect2: error: ld returned 1 exit status", "host"), 'host_compile')

    def test_trial_counts_and_legacy_unknowns_never_invent_compiler_errors(self):
        attempts = [{'accepted': False, 'blocked': False, 'result': 'BUILD FAIL', 'context_tokens': 0,
                     'failure_kind': k} for k in ('patch_rejection', 'cross_compile', 'host_compile', None)]
        outcome = SimpleNamespace(summary={'attempts': attempts}, status=RunOutcome.REVIEW_REQUIRED,
                                  reason='budget exhausted', attempts_used=4)
        row = score_trial('t', 'm', 1, outcome, {'status': 'NOT_RUN'}, 0)
        self.assertEqual((row['patch_rejections'], row['compiler_failures'], row['unclassified_build_failures']), (1, 2, 1))
        self.assertEqual(row['build_failures'], 4)  # Historical aggregate retained for old consumers.


class StartupOwnershipTest(unittest.TestCase):
    rules = {'CPU2_BRINGUP': {'forbidden_application_symbols': ['APP_BLE_Init', 'SHCI_C2_BLE_Init']}}

    def test_calls_aliases_and_integration_inserts_cannot_restart_ble(self):
        for snippet in ('void init(void) { APP_BLE_Init(); }',
                        'void helper(void) { SHCI_C2_BLE_Init(0); }',
                        'void (*again)(void) = APP_BLE_Init;',
                        '#define RESTART APP_BLE_Init\nvoid f(void) { RESTART(); }'):
            self.assertTrue(startup_ownership_diagnostics({'app.c': snippet}, [], self.rules), snippet)
            self.assertTrue(startup_ownership_diagnostics({}, [{'file': 'app_ble.c', 'text': snippet}], self.rules), snippet)

    def test_comments_literals_includes_and_normal_application_calls_pass(self):
        text = ('/* APP_BLE_Init owns startup */\n#include "app_ble.h"\n'
                'const char *s = "SHCI_C2_BLE_Init()";\n'
                'void init(void) { temperature_init(); Custom_STM_Init(); }')
        self.assertEqual(startup_ownership_diagnostics({'app.c': text}, [], self.rules), [])

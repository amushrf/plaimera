"""Failure and resume cases that would invalidate the exploratory comparison."""
import contextlib
import io
import json
import pathlib
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from plaimera.domain.models import Blocked, RunOutcome
from plaimera.studies.ledger import append_row, evaluation_lock, read_ledger
from plaimera.studies.method_evaluation import MethodEvaluation
from scripts import pilot_runtime, pilot_summary
from tests.unit import test_pilot


class RuntimeAccountingTest(unittest.TestCase):
    setUp = test_pilot.PilotAdapterTest.setUp
    model = test_pilot.PilotAdapterTest.model

    def test_missing_and_invalid_counts_block_even_with_cache_enabled(self):
        for value in (None, -1, True, '3'):
            with self.subTest(value=value):
                model = self.model(allow_prompt_cache=True)
                original = model.request

                def response(route, body=None):
                    data = original(route, body)
                    if route == '/api/generate':
                        data['prompt_eval_count'] = value
                    return data

                model.request = response
                with self.assertRaises(Blocked):
                    model.generate_patch('a prompt', self.task)

    def test_cached_accounting_is_labelled_as_inferred(self):
        model = self.model(allow_prompt_cache=True)
        model.evaluated_delta = -3
        model.generate_patch('a prompt', self.task)
        self.assertEqual(model.usage['prompt_accounting'], 'cache_inferred')

    def test_runtime_version_is_pinned_across_restarts(self):
        with self.assertRaisesRegex(Blocked, 'version differs'):
            self.model(runtime_version='another-version')

    def test_failed_identity_check_does_not_reuse_previous_response(self):
        model = self.model()
        model.generate_patch('a prompt', self.task)
        model.check_identity = lambda: (_ for _ in ()).throw(Blocked('changed'))
        with self.assertRaises(Blocked):
            model.generate_patch('next prompt', self.task)
        self.assertEqual(model.last_response, {})
        self.assertEqual(model.usage, {})


class JournalIntegrityTest(unittest.TestCase):
    setUp = test_pilot.ResumableEvaluationTest.setUp
    evaluation = test_pilot.ResumableEvaluationTest.evaluation

    def test_methods_seeds_and_case_changes_cannot_mix_with_finished_trials(self):
        self.evaluation().evaluate_methods(self.case, 'p', ['llm_only'], [1], self.workdir)
        for methods, seeds in ((['graphrag'], [1]), (['llm_only'], [2])):
            with self.subTest(methods=methods, seeds=seeds), self.assertRaises(Blocked):
                self.evaluation().evaluate_methods(self.case, 'p', methods, seeds, self.workdir)
        (self.case / 'seed.c').write_text('changed input')
        with self.assertRaises(Blocked):
            self.evaluation().evaluate_methods(self.case, 'p', ['llm_only'], [1], self.workdir)

    def test_torn_last_row_is_preserved_and_completed_trials_are_kept(self):
        self.evaluation().evaluate_methods(self.case, 'p', ['llm_only'], [1], self.workdir)
        ledger = self.workdir / 'trials.jsonl'
        with ledger.open('ab') as stream:
            stream.write(b'{"task":"unfinished')
        self.evaluation().evaluate_methods(self.case, 'p', ['llm_only'], [1], self.workdir)
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(len(read_ledger(ledger)[1]), 1)
        backup, = self.workdir.glob('trials.jsonl.incomplete-*')
        self.assertEqual(backup.read_bytes(), b'{"task":"unfinished')

    def test_duplicate_finished_trial_is_refused(self):
        self.evaluation().evaluate_methods(self.case, 'p', ['llm_only'], [1], self.workdir)
        ledger = self.workdir / 'trials.jsonl'
        append_row(ledger, read_ledger(ledger)[1][0])
        with self.assertRaisesRegex(Blocked, 'duplicate'):
            self.evaluation().evaluate_methods(self.case, 'p', ['llm_only'], [1], self.workdir)

    def test_second_writer_is_refused(self):
        with evaluation_lock(self.workdir):
            with self.assertRaisesRegex(Blocked, 'another evaluation'):
                with evaluation_lock(self.workdir):
                    self.fail('second writer acquired the journal')

    def test_assembly_block_is_recorded_for_every_scheduled_trial(self):
        def assemble(*args, **kwargs):
            raise Blocked('endpoint unavailable')
        result = MethodEvaluation(assemble).evaluate_methods(
            self.case, 'p', ['llm_only', 'graphrag_spl'], [1], self.workdir)
        self.assertEqual(result['completed_trials'], 2)
        self.assertEqual(result['missing_trials'], 0)
        self.assertTrue(all(r['blocked'] and r['blocked_stage'] == 'assembly' for r in result['rows']))
        self.assertTrue(all(r['evidence_level'] == 'BLOCKED' for r in result['rows']))

    def test_blocked_final_check_keeps_migration_attempts_and_archive(self):
        archive = self.workdir / 'external-archive'
        archive.mkdir(parents=True)
        outcome = SimpleNamespace(status=RunOutcome.VERIFIED, attempts_used=2, summary={'attempts': []},
                                  reason='migration completed', archive=archive, evidence_origin='host_model')
        evaluation = self.evaluation()
        evaluation.run_method = lambda *a: outcome
        evaluation.independent_final_check = lambda *a: (_ for _ in ()).throw(Blocked('judge unavailable'))
        result = evaluation.evaluate_methods(self.case, 'p', ['llm_only'], [1], self.workdir)
        row, = result['rows']
        self.assertEqual(row['attempts'], 2)
        self.assertEqual(row['blocked_stage'], 'independent_final_check')
        self.assertFalse(row['verified'])
        self.assertEqual((self.workdir / row['archive']).resolve(), archive)


class SummaryIsolationTest(unittest.TestCase):
    def test_reads_exact_external_archive_and_reports_missing_evidence(self):
        with tempfile.TemporaryDirectory() as directory:
            root = pathlib.Path(directory)
            evaldir = root / 'eval'
            evaldir.mkdir()
            archive = root / 'outside' / 'trial-graphrag_spl-test'
            call = archive / 'calls' / '1'
            call.mkdir(parents=True)
            (call / 'metadata.json').write_text(json.dumps({'usage': {'prompt_tokens': 123, 'output_tokens': 7}}))
            append_row(evaldir / 'trials.jsonl', {'header': {'trial_order': [['case', 'graphrag_spl', 1]]}})
            append_row(evaldir / 'trials.jsonl', {'method': 'graphrag_spl', 'seed': 1, 'verified': False,
                                                'blocked': False, 'attempts': 1, 'final_check': 'NOT_RUN',
                                                'build_failures': 0, 'behavior_failures': 0, 'runtime_s': 1,
                                                'archive': str(archive)})
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                self.assertEqual(pilot_summary.main(evaldir), 0)
            self.assertIn('graphrag_spl: 1 archived calls, mean prompt 123', output.getvalue())
            (call / 'metadata.json').unlink()
            call.rmdir()
            call.parent.rmdir()
            archive.rmdir()
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(pilot_summary.main(evaldir), 2)

    def test_summary_fits_every_case_and_states_what_llm_only_was_shown(self):
        row = {'seed': 1, 'verified': True, 'blocked': False, 'attempts': 3, 'final_check': 'PASS',
               'build_failures': 0, 'behavior_failures': 0, 'runtime_s': 1, 'archive': None}
        # The study pipeline a_llm_only does receive the legacy source.
        for method, warned in (('llm_only', True), ('a_llm_only', False), ('graphrag_spl', False)):
            with self.subTest(method=method), tempfile.TemporaryDirectory() as directory:
                ledger = pathlib.Path(directory) / 'trials.jsonl'
                append_row(ledger, {'header': {'trial_order': [['case', method, 1]]}})
                append_row(ledger, {**row, 'method': method})
                output = io.StringIO()
                with contextlib.redirect_stdout(output):
                    self.assertEqual(pilot_summary.main(directory), 0)
                self.assertNotIn('BLE', output.getvalue())
                self.assertEqual('no legacy source' in output.getvalue(), warned)


class GpuReadinessTest(unittest.TestCase):
    def config(self):
        return {'endpoint': 'http://localhost:1', 'model': 'qwen3:8b', 'model_digest': 'abc',
                'context_tokens': 20480, 'output_tokens': 4096}

    def test_cpu_spill_and_context_clipping_block_before_trials(self):
        base = {'digest': 'abc', 'size': 100, 'size_vram': 100, 'context_length': 20480,
                'details': {'family': 'qwen3', 'parameter_size': '8.2B', 'quantization_level': 'Q4_K_M'}}
        for changes in ({'size_vram': 90}, {'context_length': 4096}, {'details': {'family': 'other'}}):
            with self.subTest(changes=changes), tempfile.TemporaryDirectory() as directory:
                with patch.object(pilot_runtime, 'request', side_effect=[{'done': True}, {'models': [{**base, **changes}]}]):
                    with self.assertRaises(Blocked):
                        pilot_runtime.warmup(self.config(), pathlib.Path(directory))

    def test_resume_never_overwrites_pinned_model_config(self):
        with tempfile.TemporaryDirectory() as directory:
            out = pathlib.Path(directory)
            existing = out / 'model-config.json'
            existing.write_text('{"model_digest": "old"}\n')
            before = existing.read_bytes()
            with patch.object(pilot_runtime, 'request', side_effect=[{'models': [{'name': 'qwen3:8b', 'digest': 'new'}]}, {'version': 'v1'}]):
                with self.assertRaisesRegex(Blocked, 'settings changed'):
                    pilot_runtime.pin_config(out, 'http://localhost:1', 'qwen3:8b', 20480, 4096)
            self.assertEqual(existing.read_bytes(), before)

"""Preserve real linker causes and distinguish host setup from MCU failures."""
import contextlib
import io
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from tests import ble_checks
from plaimera.adapters.toolchain import BuildResult, fail_lines, run
from plaimera.domain.models import Blocked, Case, CheckStatus
from plaimera.stages.migrate.verify.a02_verifier import Verifier
from plaimera.stages.prepare.a04_case import CasePreparer
from plaimera.studies.method_evaluation import MethodEvaluation
from scripts import pilot_summary

ROOT = pathlib.Path(__file__).resolve().parents[2]
HOST_ERROR = ('/usr/sbin/ld: cannot find /usr/lib64/libasan.so.8.0.0: No such file or directory\n'
              '/usr/sbin/ld: cannot find /usr/lib64/libubsan.so.1.0.0: No such file or directory\n'
              'collect2: error: ld returned 1 exit status\n')


SPEC = {'legacy': {'platform': 'F407_BNRG', 'binding': 'bnrg'}, 'target': {'platform': 'WB55', 'binding': 'wb'}}


class CompilerNotesTest(unittest.TestCase):
    def test_type_note_follows_error_within_budget(self):
        error = "main.c:8: error: passing argument 2 from incompatible pointer type"
        note = "api.h:12: note: expected const Service_UUID_t * but argument is uint8_t *"
        log = "\n".join(["header.h:4: note: unrelated", error, "  ^", note, "another error: x"])
        self.assertEqual(fail_lines(log, 2), [error, note])
        self.assertEqual(fail_lines(note), [])


class BuildDiagnosticsTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = pathlib.Path(tmp.name)
        self.code = SimpleNamespace(platform='F407_BNRG', revision='r-test', patch_errors=())
        self.case = Case(workdir=self.root, legacy_project=self.code,
                         spec=SPEC, checks=ble_checks().Checks(SPEC))
        self.case = self.case.with_fields(protocol={})
        self.toolchain = Mock()
        self.toolchain.build_board.return_value = BuildResult(
            True, None, 'both ARM firmware variants built\n', {}, {},
            ['make VARIANT=fixture', 'make VARIANT=live'])
        self.toolchain.build_host.return_value = BuildResult(False, None, HOST_ERROR, {}, {}, ['make host'])
        self.verifier = Verifier(self.toolchain, None, None, None, None)

    def test_native_linker_error_is_visible_after_successful_arm_build(self):
        result = self.verifier.build_exact(self.code, self.case)
        self.assertEqual(result.status, CheckStatus.FAIL)
        self.assertEqual(result.evidence['failed_component'], 'host')
        self.assertIn('libasan.so.8.0.0', result.diagnostics[0])
        self.assertIn('host build:', result.diagnostics[0])
        self.assertTrue(any('libubsan' in line for line in result.diagnostics))
        self.assertEqual(pathlib.Path(result.evidence['log']).read_text(), HOST_ERROR)
        self.assertEqual(set(result.evidence['logs']), {'board', 'host'})

    def test_unavailable_cross_compiler_retains_log_and_blocked_verdict(self):
        self.toolchain.build_board.return_value = BuildResult(False, 'arm gcc not found', 'compiler missing\n', {}, {}, [])
        result = self.verifier.build_exact(self.code, self.case)
        self.assertEqual(result.status, CheckStatus.BLOCKED)
        self.assertEqual(result.evidence['failed_component'], 'cross')
        self.assertEqual(pathlib.Path(result.evidence['log']).read_text(), 'compiler missing\n')
        self.toolchain.build_host.assert_not_called()

    def test_failed_preparation_is_durable_before_any_migration(self):
        with self.assertRaisesRegex(Blocked, 'host build: .*libasan'):
            CasePreparer(verifier=self.verifier).prepare_case(self.case, None)
        record = json.loads((self.root / 'legacy_build.json').read_text())
        self.assertEqual(record['status'], 'FAIL')
        self.assertEqual(record['evidence']['failed_component'], 'host')

    def test_failed_trial_reports_log_paths_and_zero_generation_calls(self):
        case_dir = self.root / 'input'
        case_dir.mkdir()
        (case_dir / 'protocol_p.json').write_text('{"frozen":true,"id":"p"}')

        def assemble(task, protocol, wd, **kwargs):
            return SimpleNamespace(case=self.case.with_fields(workdir=wd), archive=None)

        evaluation = MethodEvaluation(assemble)
        evaluation.run_method = lambda system, method: CasePreparer(verifier=self.verifier).prepare_case(system.case, None)
        result = evaluation.evaluate_methods(case_dir, 'p', ['llm_only'], [1], self.root / 'eval')
        row, = result['rows']
        self.assertEqual(row['blocked_stage'], 'legacy_build')
        self.assertEqual(row['generation_calls'], 0)
        self.assertEqual(row['legacy_build']['failed_component'], 'host')
        record = (self.root / 'eval' / row['legacy_build']['record']).resolve()
        self.assertTrue(record.is_file())
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            self.assertEqual(pilot_summary.main(self.root / 'eval'), 0)
        self.assertIn('0 migration generation calls', output.getvalue())
        self.assertIn('host log:', output.getvalue())
        self.assertIn('libasan', output.getvalue())

    @unittest.skipUnless(shutil.which('cc'), 'native C compiler unavailable')
    def test_real_linker_error_survives_diagnostic_filter(self):
        source = self.root / 'missing.c'
        source.write_text('extern int plaimera_missing_dependency(void); int main(void) { return plaimera_missing_dependency(); }\n')
        code, output = run(['cc', str(source), '-o', str(self.root / 'missing')], self.root)
        self.assertNotEqual(code, 0)
        self.assertTrue(any('plaimera_missing_dependency' in line for line in fail_lines(output)))

    def test_subprocess_output_keeps_stderr_in_chronological_order(self):
        script = 'import sys; print("before",flush=True); print("linker cause",file=sys.stderr,flush=True); print("after",flush=True)'
        code, output = run([sys.executable, '-c', script], self.root)
        self.assertEqual(code, 0)
        self.assertEqual(output.splitlines(), ['before', 'linker cause', 'after'])

    def test_failed_legacy_preflight_stops_before_any_ollama_command(self):
        scripts = self.root / 'scripts'
        scripts.mkdir()
        shutil.copyfile(ROOT / 'scripts/pilot_pc.sh', scripts / 'pilot_pc.sh')
        (self.root / 'cases/legacy/case1_ble_temperature_oled_baseline_v4tov5').mkdir(parents=True, exist_ok=True)
        model = self.root / 'models/minilm/model.onnx'
        model.parent.mkdir(parents=True)
        model.touch()
        binaries = self.root / 'bin'
        binaries.mkdir()
        marker = self.root / 'ollama-called'
        commands = {'nvidia-smi': 'echo 0', 'arm-none-eabi-gcc': 'exit 0',
                    'ollama': 'touch "' + str(marker) + '"',
                    'fake-python': 'case "$*" in *" fetch "*) exit 0;; esac; echo "host build: cannot find libasan"; exit 7'}
        for name, command in commands.items():
            p = binaries / name
            p.write_text('#!/bin/sh\n' + command + '\n')
            p.chmod(0o755)
        out = self.root / 'pilot'
        env = {**os.environ, 'PATH': str(binaries) + os.pathsep + os.environ['PATH'],
               'PY': str(binaries / 'fake-python'), 'OUT': str(out)}
        result = subprocess.run(['bash', str(scripts / 'pilot_pc.sh')], env=env, capture_output=True, text=True)
        self.assertEqual(result.returncode, 7, result.stdout + result.stderr)
        self.assertFalse(marker.exists())
        self.assertIn('legacy-preflight', (out / 'launch-status.txt').read_text())
        self.assertIn('libasan', (out / 'legacy-preflight.log').read_text())

"""Regressions from the first live pilot: malformed integration edits and blind repairs."""
import contextlib
import dataclasses
import importlib.util
import io
import json
import pathlib
import subprocess
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch
from types import SimpleNamespace

from plaimera.domain.models import CheckResult, CheckStatus, Feedback, Patch, Stage
from plaimera.domain.patch_contract import integration_document_errors, marker_spans
from plaimera.stages.migrate.generate.a07_generator import Generator, apply_edits
from tests.unit import test_generator, test_pilot

ROOT = pathlib.Path(__file__).resolve().parents[2]
INTEGRATOR = ROOT / 'cases/legacy/case1_ble_temperature_oled_baseline_v4tov5/source/wb55_cubewb/integrate.py'
VALID = {'file': 'Core/Inc/app_conf.h', 'anchor': '/* USER CODE BEGIN Test */', 'text': 'int new_value;'}


def load_integrator():
    spec = importlib.util.spec_from_file_location('wb_integrator_test', INTEGRATOR)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class IntegrationContractTest(unittest.TestCase):
    def test_valid_documents_empty_or_populated_are_accepted(self):
        for entries in ([], [VALID]):
            self.assertEqual(integration_document_errors(json.dumps({'edits': entries})), [])

    def test_missing_anchor_and_whole_document_replacement_are_rejected(self):
        invalid = json.dumps({'edits': [{'file': VALID['file'], 'text': VALID['text']}]})
        self.assertIn('anchor', '; '.join(integration_document_errors(invalid)))
        with tempfile.TemporaryDirectory() as directory:
            path = pathlib.Path(directory) / 'edits.json'
            path.write_text(invalid)
            with self.assertRaisesRegex(ValueError, 'missing required field.*anchor'):
                load_integrator().load_edits(path)

    def test_paths_types_and_wrong_field_names_are_rejected(self):
        for entry in ({**VALID, 'file': '../outside.c'}, {**VALID, 'file': '/outside.c'},
                      {**VALID, 'anchor': None}, {**VALID, 'old': 'wrong operation field'},
                      {**VALID, 'anchor': 'invented marker'}):
            self.assertTrue(integration_document_errors(json.dumps({'edits': [entry]}), {VALID['file']: [VALID['anchor']]}), entry)

    def test_standalone_invalid_entry_reports_error_instead_of_keyerror(self):
        with tempfile.TemporaryDirectory() as directory:
            root = pathlib.Path(directory) / 'project' / 'wb55'
            (root / 'App').mkdir(parents=True)
            script = root / 'integrate.py'
            script.write_text(INTEGRATOR.read_text())
            (root / 'App/integration_edits.json').write_text(json.dumps({'edits': [{'file': 'a.c', 'text': 'x'}]}))
            result = subprocess.run([sys.executable, str(script)], capture_output=True, text=True)
            self.assertEqual(result.returncode, 3)
            self.assertIn('ERROR: invalid integration edits', result.stderr)
            self.assertIn('anchor', result.stderr)
            self.assertNotIn('Traceback', result.stderr)
            self.assertNotIn('BLOCKED', result.stderr)

    def test_absent_template_anchor_remains_a_repairable_build_failure(self):
        module = load_integrator()
        with tempfile.TemporaryDirectory() as directory:
            root = pathlib.Path(directory)
            template = root / 'sdk' / module.EXAMPLE
            (template / 'Core/Inc').mkdir(parents=True)
            (template / 'Core/Inc/app_conf.h').write_text('/* no matching anchor */\n')
            (template / 'STM32_WPAN/App').mkdir(parents=True)
            edits = root / 'edits.json'
            edits.write_text(json.dumps({'edits': [VALID]}))
            args = ['integrate.py', '--sdk', str(root / 'sdk'), '--out', str(root / 'project')]
            stderr = io.StringIO()
            with patch.object(module, 'EDITS_FILE', edits), patch.object(module, 'git_head', return_value=module.PINNED_COMMIT):
                with patch.object(sys, 'argv', args), contextlib.redirect_stderr(stderr):
                    self.assertEqual(module.main(), 3)
            self.assertIn('ERROR: anchor', stderr.getvalue())
            self.assertNotIn('BLOCKED', stderr.getvalue())


class RepairContextTest(unittest.TestCase):
    def setUp(self):
        test_generator.GeneratorTest.setUp(self)
        self.addCleanup(shutil.rmtree, self.tmp)
        self.case = self.case.with_fields(spec={**dict(self.case.spec),
                                               'target': {'platform': 'WB55', 'integration_edits': 'app/e.json'}})

    def task(self, attempt=1):
        return dataclasses.replace(test_generator.task(self.case), attempt=attempt)

    def payload(self, entry):
        return {'edits': [{'file': 'app/e.json', 'op': 'json_append', 'key': 'edits', 'value': entry}],
                'rationale': 'A generated integration edit.', 'citations': ['doc:1']}

    def feedback(self, candidate):
        feedback = Feedback(candidate.revision, ('MAP:X',), False)
        feedback.record(CheckResult(Stage.BUILD, CheckStatus.FAIL, candidate.revision, ('MAP:X',),
                                    diagnostics=candidate.patch_errors))
        return feedback

    def test_repeated_edits_trigger_targeted_feedback(self):
        model = test_generator.Recorded(self.payload({"file": "unknown"}))
        gen = Generator(model)
        first = gen.llm_migrate(self.code, test_generator.CTX, self.task())
        second = gen.llm_migrate(self.code, test_generator.CTX, self.task(2), self.feedback(first))
        self.assertNotIn("failed 2 times", gen.last["prompt"])
        gen.llm_migrate(self.code, test_generator.CTX, self.task(3), self.feedback(second))
        self.assertIn("failed 2 times", gen.last["prompt"])

    def test_duplicate_is_charged_without_rebuilding_and_repair_can_recover(self):
        failed = {"file": "app/a.c", "old": "return 0;", "new": "return undeclared;"}
        model = test_generator.Recorded({"edits": [failed], "rationale": "try", "citations": ["doc:1"]})
        gen = Generator(model)
        first = gen.llm_migrate(self.code, test_generator.CTX, self.task())
        feedback = Feedback(first.revision, ("MAP:X",), False)
        feedback.record(CheckResult(Stage.BUILD, CheckStatus.FAIL, first.revision, ("MAP:X",),
                                    diagnostics=("missing declaration",)))
        model.patch = dict(model.patch, rationale="different explanation")
        second = gen.llm_migrate(self.code, test_generator.CTX, self.task(2), feedback)
        self.assertTrue(gen.last["generation_invoked"])
        self.assertTrue(gen.last["duplicate_rejection"])
        self.assertIn("missing declaration", second.patch_errors[0])
        self.assertEqual((second.root / "app/a.c").read_text(), (self.code.root / "app/a.c").read_text())
        model.patch = dict(model.patch, edits=[dict(failed, new="return 2;")])
        third = gen.llm_migrate(self.code, test_generator.CTX, self.task(3), self.feedback(second))
        self.assertNotIn("return undeclared;", gen.last["prompt"])
        self.assertIn("return 2;", (third.root / "app/a.c").read_text())
        self.assertFalse(third.patch_errors)

    def test_marker_ids_are_scoped_and_show_the_exact_stub(self):
        source = "int f(void) {\n  /* MIGRATE[X]: result */\n  return -1;\n}\n"
        path = self.code.root / "app/a.c"
        path.write_text(source)
        span = "  /* MIGRATE[X]: result */\n  return -1;"
        self.assertEqual(marker_spans(source, "MAP:X"), {"@M2": span})
        self.assertEqual(marker_spans(source + source, "MAP:X"), {})
        edit = {"file": "app/a.c", "op": "replace", "old": "@M2", "new": "  return 8;"}
        model = test_generator.Recorded({"edits": [edit], "rationale": "test", "citations": ["doc:1"]})
        gen = Generator(model, include_strategy=False)
        cand = gen.llm_migrate(self.code, test_generator.CTX, self.task())
        self.assertIn(json.dumps({"@M2": span}), gen.last["prompt"])
        self.assertEqual((cand.root / "app/a.c").read_text(), source.replace(span, edit["new"]))
        self.assertEqual(path.read_text(), source)
        for step, edits in [("MAP:Y", (edit,)), ("MAP:X", (edit, edit)),
                            ("MAP:X", (edit, dict(edit, old="@M999")))]:
            files, errors = apply_edits(self.code, edits, step_id=step)
            self.assertTrue(errors)
            self.assertEqual(files, {})

    def test_reject_wrong_destination_even_if_model_bypasses_schema(self):
        task = self.task()
        step = dataclasses.replace(task.step, permitted_files=("app/e.json",),
                                   integration_target=(VALID["file"], VALID["anchor"]))
        task = dataclasses.replace(task, step=step)
        for field, wrong in [("file", "Core/Inc/unrelated.h"), ("anchor", "other")]:
            model = test_generator.Recorded(self.payload({**VALID, field: wrong}))
            candidate = Generator(model).llm_migrate(self.code, test_generator.CTX, task)
            self.assertIn("outside the public SDK destination", str(candidate.patch_errors))
            self.assertEqual((candidate.root / "app/e.json").read_text(), (self.code.root / "app/e.json").read_text())

    def test_duplicate_sdk_entry_rejected_atomically(self):
        payload = self.payload(VALID)
        payload["edits"] *= 2
        gen = Generator(test_generator.Recorded(payload))
        candidate = gen.llm_migrate(self.code, test_generator.CTX, self.task())
        self.assertIn("duplicate SDK insertion", str(candidate.patch_errors))
        self.assertEqual((candidate.root / "app/e.json").read_bytes(), (self.code.root / "app/e.json").read_bytes())

    def test_bad_append_then_repair_uses_rejected_patch_and_original_base(self):
        invalid = {key: value for key, value in VALID.items() if key != 'anchor'}
        model = test_generator.Recorded(self.payload(invalid))
        generator = Generator(model)
        rejected = generator.llm_migrate(self.code, test_generator.CTX, self.task())
        self.assertTrue(rejected.patch_errors)
        self.assertIn('anchor', '; '.join(rejected.patch_errors))
        self.assertEqual(json.loads((self.code.root / 'app/e.json').read_text())['edits'], [])
        model.patch = self.payload(VALID)
        repaired = generator.llm_migrate(self.code, test_generator.CTX, self.task(2), self.feedback(rejected))
        self.assertFalse(repaired.patch_errors)
        self.assertEqual(json.loads((repaired.root / 'app/e.json').read_text())['edits'], [VALID])
        self.assertEqual(generator.last['repair_of'], rejected.revision)
        self.assertIn('Rejected patch for this step', generator.last['prompt'])
        self.assertIn('not an incremental patch against the rejected text', generator.last['prompt'])
        self.assertEqual(json.loads((self.code.root / 'app/e.json').read_text())['edits'], [])

    def test_invalid_replace_of_integration_document_is_also_rejected(self):
        payload = self.payload(VALID)
        payload['edits'] = [{'file': 'app/e.json', 'op': 'replace',
                             'old': (self.code.root / 'app/e.json').read_text(),
                             'new': '{"edits":[{"file":"x.c","text":"x"}]}'}]
        candidate = Generator(test_generator.Recorded(payload)).llm_migrate(self.code, test_generator.CTX, self.task())
        self.assertIn('anchor', '; '.join(candidate.patch_errors))

    def test_unrelated_step_does_not_inherit_the_previous_rejected_patch(self):
        generator = Generator(test_generator.Recorded(self.payload({**VALID, 'anchor': ''})))
        rejected = generator.llm_migrate(self.code, test_generator.CTX, self.task())
        task = self.task(2)
        task = dataclasses.replace(task, step=dataclasses.replace(task.step, id='MAP:OTHER'))
        generator.llm_migrate(self.code, test_generator.CTX, task, self.feedback(rejected))
        self.assertIsNone(generator.last['repair_of'])
        self.assertNotIn('Rejected patch for this step', generator.last['prompt'])


class RecordedSpanTest(unittest.TestCase):
    def test_marker_shortcuts_reproduce_recorded_ble_sources(self):
        # Only the test reads reference edits. Production sees the current files alone.
        case = INTEGRATOR.parents[2]
        recorded = json.loads((case / "model/recorded_patches.json").read_text())
        latest = {p["step"]: p["edits"] for p in recorded["patches"]}
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp) / "seed"
            shutil.copytree(case / "seed", root)
            base = SimpleNamespace(root=root)
            for step, edits in latest.items():
                translated = []
                for edit in edits:
                    item = dict(edit)
                    if "old" in item:
                        spans = marker_spans((root / item["file"]).read_text(), step)
                        for tag, span in spans.items():
                            if span == item["old"]:
                                item["old"] = tag
                                break
                    translated.append(item)
                with self.subTest(step=step):
                    expected, errors = apply_edits(base, edits)
                    self.assertFalse(errors)
                    if step.startswith("MAP:") and edits:
                        self.assertNotEqual(translated, edits)
                    actual, errors = apply_edits(base, translated, step_id=step)
                    self.assertFalse(errors)
                    self.assertEqual(actual, expected)
                    for rel, text in expected.items():
                        (root / rel).write_text(text)


class DecoderContractTest(unittest.TestCase):
    setUp = test_pilot.PilotAdapterTest.setUp
    model = test_pilot.PilotAdapterTest.model

    def test_live_schema_limits_spl_task_to_documented_insertion(self):
        model = self.model()
        step = SimpleNamespace(id="OBL:X", permitted_files=("integration.json",),
                               integration_target=("a.h", "marker"))
        case = SimpleNamespace(spec={"target": {"integration_edits": "integration.json"}},
                               get=lambda *args: {"a.h": ["marker", "other"], "b.h": ["unrelated"]})
        model.generate_patch("a prompt", SimpleNamespace(step=step, case=case, attempt=1))
        op, = model.sent["format"]["properties"]["edits"]["items"]["anyOf"]
        self.assertEqual(op["properties"]["op"]["enum"], ["json_append"])
        fields = op["properties"]["value"]["properties"]
        self.assertEqual(fields["file"]["enum"], ["a.h"])
        self.assertEqual(fields["anchor"]["enum"], ["marker"])

    def test_live_request_requires_integration_anchor_and_operation_fields(self):
        model = self.model()
        task = SimpleNamespace(step=SimpleNamespace(permitted_files=('a.c', 'integration_edits.json'), id='MAP:X'),
                               attempt=1, case=SimpleNamespace(spec={'target': {'integration_edits': 'integration_edits.json'}}))
        model.generate_patch('a prompt', task)
        operations = model.sent['format']['properties']['edits']['items']['anyOf']
        append, = [op for op in operations if op['properties']['op']['enum'] == ['json_append']]
        self.assertEqual(set(append['properties']['value']['required']), {'file', 'anchor', 'text'})
        self.assertFalse(append['properties']['value']['additionalProperties'])
        replace, = [op for op in operations if op['properties']['op']['enum'] == ['replace']]
        self.assertTrue({'old', 'new'} <= set(replace['required']))
        self.assertEqual(replace['properties']['file']['enum'], ['a.c'])
        self.assertEqual(model.info['patch_contract_version'], 5)

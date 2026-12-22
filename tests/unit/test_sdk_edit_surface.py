"""Real edit-surface values replace invented anchors; probes cannot claim full success."""
import contextlib
import io
import json
import pathlib
import tempfile
import unittest
from types import SimpleNamespace

from plaimera.adapters.toolchain.integration import integration_catalog
from plaimera.domain.patch_contract import integration_document_errors, patch_schema
from scripts.pilot_summary import pilot_exit_status
from tests.unit import test_patch_repairs, test_pilot


class SdkEditSurfaceTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = pathlib.Path(temporary.name)
        self.firmware = self.root / 'firmware'
        self.firmware.mkdir()
        self.sdk = self.root / 'vendor/SDK/Template'
        (self.sdk / 'Core/Inc').mkdir(parents=True)
        self.markers = ['/* USER CODE BEGIN Includes */', '/* USER CODE BEGIN tSecurityParams*/']
        (self.sdk / 'Core/Inc/app_conf.h').write_text('\n'.join(self.markers) + '\nvoid hidden_body(void);\n')
        (self.firmware / 'targets.json').write_text(json.dumps({'repo': 'SDK', 'root': 'Template', 'files': ['Core/Inc/app_conf.h']}))
        self.catalog = integration_catalog(self.firmware, self.root / 'vendor', 'targets.json')

    def test_catalog_uses_unique_pinned_sdk_markers_and_excludes_code(self):
        self.assertEqual(self.catalog, {'Core/Inc/app_conf.h': self.markers})
        self.assertNotIn('hidden_body', str(self.catalog))

    def test_valid_sdk_marker_without_space_before_comment_end_is_accepted(self):
        entry = {'file': 'Core/Inc/app_conf.h', 'anchor': self.markers[1], 'text': 'int x;'}
        self.assertEqual(integration_document_errors(json.dumps({'edits': [entry]}), self.catalog), [])

    def test_observed_application_path_and_migrate_marker_get_actionable_feedback(self):
        entry = {'file': 'wb55_cubewb/App/custom_app.c',
                 'anchor': '/* MIGRATE[APP_TICK]: start the application */', 'text': 'HAL_Delay(100);'}
        errors = integration_document_errors(json.dumps({'edits': [entry]}), self.catalog)
        self.assertIn('outer replace', '; '.join(errors))
        self.assertIn('Core/Inc/app_conf.h', '; '.join(errors))

    def test_decoder_exposes_only_valid_sdk_file_anchor_pairs(self):
        schema = patch_schema(['app.c', 'integration_edits.json'], ['task:contract'], 'integration_edits.json', self.catalog)
        append, = [op for op in schema['properties']['edits']['items']['anyOf'] if op['properties']['op']['enum'] == ['json_append']]
        value = append['properties']['value']['properties']
        self.assertEqual(value['file']['enum'], ['Core/Inc/app_conf.h'])
        self.assertEqual(value['anchor']['enum'], self.markers)
        self.assertNotIn('wb55_cubewb/App/custom_app.c', value['file']['enum'])

    def test_duplicate_sdk_markers_are_not_advertised_as_editable(self):
        path = self.sdk / 'Core/Inc/app_conf.h'
        path.write_text(path.read_text() + self.markers[0])
        catalog = integration_catalog(self.firmware, self.root / 'vendor', 'targets.json')
        self.assertEqual(catalog['Core/Inc/app_conf.h'], [self.markers[1]])

    def test_standalone_integrator_does_not_treat_application_edits_as_sdk_edits(self):
        module = test_patch_repairs.load_integrator()
        invalid = self.root / 'edits.json'
        invalid.write_text(json.dumps({'edits': [{'file': 'wb55_cubewb/App/custom_app.c',
                                                'anchor': '/* MIGRATE[APP_TICK] */', 'text': 'x'}]}))
        from unittest.mock import patch
        import sys
        error = io.StringIO()
        with patch.object(module, 'EDITS_FILE', invalid), patch.object(sys, 'argv', ['integrate.py']):
            with contextlib.redirect_stderr(error):
                self.assertEqual(module.main(), 3)
        self.assertIn('outer replace', error.getvalue())
        self.assertNotIn('Traceback', error.getvalue())


class ProbeVerdictTest(unittest.TestCase):
    def test_accepted_scoped_probe_is_never_reported_as_full_validation(self):
        result = {'rows': [{'verified': False, 'blocked': False, 'accepted_patches': 1}], 'missing_trials': 0}
        code, message = pilot_exit_status(result, 'model_smoke')
        self.assertEqual(code, 0)
        self.assertIn('NOT assessed', message)
        self.assertNotIn('HOST_VALIDATED', message)
        self.assertEqual(pilot_exit_status(result, 'pilot')[0], 2)

    def test_probe_with_no_accepted_patch_stays_unsuccessful(self):
        result = {'rows': [{'verified': False, 'blocked': False, 'accepted_patches': 0}], 'missing_trials': 0}
        self.assertEqual(pilot_exit_status(result, 'model_smoke')[0], 2)


class CatalogRequestTest(unittest.TestCase):
    setUp = test_pilot.PilotAdapterTest.setUp
    model = test_pilot.PilotAdapterTest.model

    def test_live_backend_receives_the_case_catalog(self):
        catalog = {'Core/Inc/app_conf.h': ['/* USER CODE BEGIN Test*/']}
        case = SimpleNamespace(spec={'target': {'integration_edits': 'integration_edits.json'}},
                               get=lambda name, default=None: catalog if name == 'integration_catalog' else default)
        task = SimpleNamespace(case=case, step=SimpleNamespace(id='MAP:X', permitted_files=('app.c', 'integration_edits.json')), attempt=1)
        model = self.model()
        model.generate_patch('a prompt', task)
        choices = model.sent['format']['properties']['edits']['items']['anyOf']
        append, = [choice for choice in choices if choice['properties']['op']['enum'] == ['json_append']]
        value = append['properties']['value']['properties']
        self.assertEqual(value['file']['enum'], ['Core/Inc/app_conf.h'])
        self.assertEqual(value['anchor']['enum'], ['/* USER CODE BEGIN Test*/'])

"""Exercise repository-root configuration and archive entry points."""

import json
import pathlib
import tempfile
import unittest

from plaimera.adapters.llm.replay import ReplayModel
from plaimera.artifacts import EvidenceArchive
from plaimera.domain.manifest import Manifest
from plaimera.domain.models import Blocked, Case, CodeSnapshot, MigrationStep, Task
from plaimera.stages.prepare.a04_case import CasePreparer
from plaimera.studies.design import load_design

ROOT = pathlib.Path(__file__).resolve().parents[2]


class RootLayoutTest(unittest.TestCase):
    def test_root_case_and_planned_arms(self):
        case_dir = ROOT / "cases" / "legacy" / "case1_ble_temperature_oled_baseline_v4tov5"
        spec = CasePreparer.load_spec(case_dir)
        self.assertEqual((case_dir / spec["root"]).resolve(), ROOT)
        self.assertTrue((ROOT / spec["firmware"] / "host" / "Makefile").is_file())
        self.assertTrue((case_dir / spec["verification_obligations"]).is_file())
        design = load_design(ROOT / "experiments/matrix.yaml")
        self.assertEqual(design["status"], "planned")
        self.assertEqual(list(design["arms"]), ["a_llm_only", "b_full_plaimera"])
        self.assertEqual({a["max_attempts_per_trial"] for a in design["arms"].values()}, {26})

    def test_recorded_live_exchange_can_be_replayed_by_exact_request(self):
        with tempfile.TemporaryDirectory() as directory:
            root = pathlib.Path(directory)
            case = Case(id="test", manifest=Manifest("test", (), "hash", {}),
                        protocol={}, model=None, rig=None)
            archive = EvidenceArchive(root / "runs")
            run = archive.start(case, "test")
            step = MigrationStep("MAP:TEST", "mapping", "TEST", "ONE_TO_ONE", (),
                                 (), (), (), (), (), ())
            task = Task(step, "base", (), (), case, 1)
            code = CodeSnapshot(root, "base", "WB55", ())
            patch = {"step": step.id, "attempt": 1, "edits": [],
                     "rationale": "example", "citations": ["task:contract"]}
            archive.record_attempt(1, task, None,
                                   {"prompt": "example", "patch": patch,
                                    "model": {"kind": "llama_cpp"}, "response": {"content": "recorded"}},
                                   code, None, None, False, {})
            self.assertEqual(json.loads((run / "manifest.json").read_text())["schema_version"], 1)
            self.assertTrue((run / "binaries").is_dir())
            replay = ReplayModel(run)
            self.assertEqual(replay.generate_patch("example", task).to_dict(), patch)
            with self.assertRaises(Blocked):
                replay.generate_patch("different request", task)

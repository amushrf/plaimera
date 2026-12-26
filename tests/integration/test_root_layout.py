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
    def test_root_case_and_planned_pipelines(self):
        case_dir = ROOT / "cases" / "legacy" / "case1_ble_temperature_oled_baseline_v4tov5"
        spec = CasePreparer.load_spec(case_dir)
        self.assertEqual((case_dir / spec["root"]).resolve(), ROOT)
        self.assertTrue((ROOT / spec["firmware"] / "host" / "Makefile").is_file())
        self.assertTrue((case_dir / spec["verification_obligations"]).is_file())
        design = load_design(ROOT / "experiments/matrix.yaml")
        self.assertEqual(design["status"], "planned")
        self.assertEqual(design["cases"], [spec["id"]])
        self.assertEqual(list(design["pipelines"]), ["a_llm_only", "b_full_plaimera"])
        self.assertEqual({a["max_attempts_per_trial"] for a in design["pipelines"].values()}, {26})

    def test_every_case_resolves_its_own_paths(self):
        specs = sorted((ROOT / "cases").glob("*/*/case.yaml"))
        self.assertEqual({p.parent.parent.name for p in specs}, {"legacy", "modern"})
        # Case 4 exists once, under legacy; only the older cases have a copy.
        self.assertLessEqual({p.parent.name for p in specs if p.parent.parent.name == "modern"},
                             {p.parent.name for p in specs if p.parent.parent.name == "legacy"})
        for path in specs:
            with self.subTest(str(path.relative_to(ROOT))):
                spec = CasePreparer.load_spec(path.parent)
                self.assertEqual((path.parent / spec["root"]).resolve(), ROOT)
                self.assertEqual(spec["id"], path.parent.name)
                self.assertEqual(ROOT / spec["firmware"], path.parent / "source")
                self.assertEqual(ROOT / spec["vendor"], path.parent / "artifacts")
                for document in spec["documents"]:
                    resolved = (ROOT / document["path"]).resolve()
                    self.assertTrue(resolved.is_relative_to(path.parent), resolved)
                    self.assertTrue(resolved.is_file(), resolved)

    def test_public_ble_contract_agrees_with_independent_insertion_check(self):
        from plaimera.stages.migrate.verify.a02_verifier import Verifier
        for group in ("legacy", "modern"):
            folder = ROOT / "cases" / group / "case1_ble_temperature_oled_baseline_v4tov5"
            spec = CasePreparer.load_spec(folder)
            rule = json.loads((folder / spec["verification_obligations"]).read_text())["ACI_TASK_LIST"]
            contract = json.loads((folder / spec["contract"]).read_text())
            self.assertIn(rule["contains"], contract["target_naming"])
            knowledge = json.loads((folder / spec["knowledge"]).read_text())
            ob = next(o for o in knowledge["obligations"] if o["id"] == "ACI_TASK_LIST")
            doc, = [d for d in ob["docs"] if d.get("edit_target")]
            self.assertTrue(doc["path"].endswith("/" + rule["file"]))
            self.assertEqual(doc["text"], rule["anchor"])
            entry = dict(file=rule["file"], anchor=doc["text"], text=rule["contains"] + ",")
            self.assertTrue(Verifier._has_insertion(rule, [entry]))
            for change in (dict(file="wrong.h"), dict(anchor="wrong"),
                           dict(text="// " + entry["text"]), dict(text="OTHER_" + entry["text"])):
                self.assertFalse(Verifier._has_insertion(rule, [{**entry, **change}]))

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

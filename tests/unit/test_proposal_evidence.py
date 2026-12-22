"""Synthetic records exercise the arithmetic, not thesis outcomes."""
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from plaimera.artifacts import make_snapshot
from plaimera.domain.models import sha256_file
from plaimera.spl.a06_planner import FeatureModel
from plaimera_instruments import effort, incremental, questions, report, review
from plaimera_instruments.archive_reader import Run, load_run
from tests.unit.test_instruments import write_run

CASE = Path(__file__).resolve().parents[2] / "cases/legacy/case1_ble_temperature_oled_baseline_v4tov5"


def save(path, data):
    path.write_text(json.dumps(data))


class EffortTest(unittest.TestCase):
    def setUp(self):
        self.data = effort.worksheet("case1_ble_temperature_oled_baseline_v4tov5")
        self.manual, self.ai = self.data["sessions"]
        for i, session in enumerate(self.data["sessions"]):
            session.update(engineer="D1", experience="5 years", familiarity="new", task="port",
                           start_revision="v1", contract="TEMP-1", acceptance_check="suite1", outcome="PASS",
                           evidence=f"log-{i}", human_lines_added=12 - 6 * i, human_lines_deleted=2,
                           intervals=[{"phase": "analysis", "start": f"2026-01-01T0{8+i}:00+03:00",
                                       "end": f"2026-01-01T0{8+i}:{40-10*i}+03:00"}])

    def test_recorded_minutes_and_changes_only(self):
        self.ai["runtime_s"] = 36000
        result = effort.summarize(self.data, "case1_ble_temperature_oled_baseline_v4tov5")
        self.assertEqual(result["reduction_pct"], 25)
        self.assertEqual(result["rows"][0]["human_lines_saved"], 6)

    def test_missing_failed_and_mismatched_pairs_are_retained(self):
        for key, value in [("outcome", "FAIL"), ("start_revision", "v2"), ("pair", "02")]:
            with self.subTest(key=key):
                data = {"case": "case1_ble_temperature_oled_baseline_v4tov5", "sessions": [self.manual, {**self.ai, key: value}]}
                result = effort.summarize(data, "case1_ble_temperature_oled_baseline_v4tov5")
                self.assertIsNone(result["reduction_pct"])
                self.assertEqual(result["excluded_pairs"], 2 if key == "pair" else 1)

    def test_invalid_and_double_counted_records_fail(self):
        for key, value in [("workflow", "manual"), ("human_lines_added", -1), ("intervals", []),
                           ("intervals", self.manual["intervals"]), ("human_lines_deleted", True)]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                data = {"case": "case1_ble_temperature_oled_baseline_v4tov5", "sessions": [self.manual, {**self.ai, key: value}]}
                effort.summarize(data, "case1_ble_temperature_oled_baseline_v4tov5")


class StudyTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.path = write_run(self.base)
        self.labels = review.worksheet(CASE)
        self.names = list(self.labels["concepts"])
        self.labels.update(author="a", reviewer="b", review_record="record-1", frozen_before_outcomes=True)
        self.docs = review.document_catalog(CASE)
        for i, row in enumerate(self.labels["concepts"].values()):
            row.update(source_span="legacy.c:1", dependencies=["d"], acceptable_api_sets=[["x"], ["y", "z"]],
                       relevant_docs=[self.docs[0], self.docs[6]], peripheral_exposed=False,
                       transport_changes=bool(i % 2), ownership_crosses_boundary=False)
        self.labels_path = self.base / "labels.json"
        save(self.labels_path, self.labels)
        save(self.path / "manifest.json", {"case": "case1_ble_temperature_oled_baseline_v4tov5", "entries": [
            {"id": "case:knowledge.json", "sha256": self.labels["knowledge_sha256"]}]})
        save(self.path / "graph.json", {"nodes": [{"id": i, "type": "DocSpan"} for i in self.docs]})
        save(self.path / "model.json", {"kind": "llama_cpp"})
        steps = [{"id": "MAP:" + c, "type": "ONE_TO_ONE", "host_checks": ["link"]} for c in self.names]
        save(self.path / "plan.json", {"steps": steps})
        for a, idx in zip(load_run(self.path).attempts, (0, 1, 1, 2)):
            d = self.path / "attempts" / a["dir"]
            save(d / "task.json", {**a["task"], "step": steps[idx]["id"]})
            save(d / "metadata.json", {"generation_invoked": idx != 2})
            save(d / "model-response.json", {"text": a["n"]})
            save(d / "context.json", {"retrieval": {"document_seeds": self.docs[:14],
                                                    "seeds": [self.docs[6]]}, "items": []})
            for r in a["feedback"]["results"]:
                if r["stage"] == "HOST_TESTS":
                    r["evidence"] = {"runs": [{"test": "link", "returncode": int(r["status"] == "FAIL")}]}
            save(d / "feedback.json", a["feedback"])
        self.run = load_run(self.path)
        self.obs = review.observation_sheet(self.run, self.labels_path)
        self.obs.update(author="c", reviewer="d", review_record="record-2")
        one, two = self.obs["concepts"].values()
        one.update(apis=["z", "y"], dependencies=["d"], disposition="correct", evidence="line 1")
        two.update(apis=["x"], dependencies=["bad"], disposition="partial", evidence="line 2")

    def test_reviewed_report_and_first_call_denominators(self):
        save(self.base / "observations.json", self.obs)
        result = report.build(CASE, self.path, labels_file=self.labels_path,
                              observations_file=self.base / "observations.json")
        s = result["sections"]
        decisions = s["decisions"]
        self.assertEqual(decisions["invocations"], 2)
        self.assertEqual(decisions["mapping"]["precision"], 1 / 2)
        self.assertEqual(decisions["mapping"]["recall"], 1 / 9)
        self.assertEqual(decisions["dependency"]["fn"], 8)
        self.assertIn("02-MAP_SEND-a1", self.obs["concepts"][self.names[1]]["artifact"])
        self.assertEqual(s["document_ranking"]["queries"], 3)
        self.assertAlmostEqual(s["document_ranking"]["precision"], 1 / 5)
        self.assertEqual(s["document_ranking"]["recall"], 1 / 2)
        self.assertEqual(s["coupling"]["groups"]["transport_changes=True"]["first_host"], {"FAIL": 1})
        self.assertEqual(s["coupling"]["groups"]["transport_changes=False"]["first_host"],
                         {"PASS": 1, "UNOBSERVED": 1})
        self.assertEqual(len(s["coupling"]["unattempted"]), 6)
        self.assertIn(questions.CASE_RQ4, report.to_markdown(result))
        json.dumps(result, allow_nan=False)

    def test_empty_call_cannot_be_credited(self):
        first = self.obs["concepts"][self.names[0]]
        save(self.path / first["artifact"], {})
        first["sha256"] = review.digest(self.path / first["artifact"])
        with self.assertRaisesRegex(ValueError, "no archived response"):
            review.semantic_decisions(self.run, self.labels_path, self.labels["concepts"], self.obs)

    def test_review_is_independent_and_complete(self):
        for key, value in [("reviewer", " A "), ("frozen_before_outcomes", False), ("concepts", {}),
                           ("knowledge_sha256", "other")]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                review.validate(CASE, {**self.labels, key: value}, self.run)
        save(self.path / "model.json", {"kind": "recorded"})
        with self.assertRaisesRegex(ValueError, "live"):
            review.validate(CASE, self.labels, self.run)

    def test_reject_cherry_picking_changed_responses_and_unapproved_mapping(self):
        def score():
            review.semantic_decisions(self.run, self.labels_path, self.labels["concepts"], self.obs)
        one = self.obs["concepts"][self.names[0]]
        one["apis"] = ["invented"]
        with self.assertRaisesRegex(ValueError, "alternatives"):
            score()
        one["apis"] = ["x"]
        save(self.path / one["artifact"], {"text": "changed"})
        with self.assertRaisesRegex(ValueError, "archived"):
            score()
        del self.obs["concepts"][self.names[0]]
        with self.assertRaisesRegex(ValueError, "exactly"):
            score()

    def test_no_retrieval_and_missing_gold_are_not_zeros(self):
        for a in self.run.attempts:
            a["context"]["retrieval"]["document_seeds"] = []
        self.assertEqual(review.document_ranking(self.run, self.labels["concepts"])["status"], "NOT_RUN")
        self.labels["concepts"][self.names[0]]["relevant_docs"] = ["not-a-doc"]
        with self.assertRaisesRegex(ValueError, "DocSpan"):
            review.validate(CASE, self.labels, self.run)

    def test_blank_forms_cannot_replace_filled_forms(self):
        folder = self.base / "review"
        report.main(CASE, None, None, None, init_worksheets=folder)
        self.assertEqual(len(review.load(folder / "labels.json")["concepts"]), 9)
        self.assertNotIn("acceptable_api_sets", (folder / "documents.json").read_text())
        with self.assertRaises(FileExistsError):
            report.main(CASE, None, None, None, init_worksheets=folder)


class IncrementalTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        source = self.base / "firmware"
        (source / "common").mkdir(parents=True)
        for name in ("temperature_app.c", "tsvc.c", "tsvc_port.h"):
            (source / "common" / name).write_text("fixed")
        (source / "port.c").write_text("legacy")
        self.store = self.base / "trial" / "snapshots"
        seed = make_snapshot(source, {"port.c": "seed"}, "WB55", "m", self.store)
        self.seed = seed
        entries = [{"id": "firmware:" + f, "sha256": sha256_file(source / f)} for f in seed.files]
        entries.append({"id": "case:seed/port.c", "sha256": sha256_file(seed.root / "port.c")})
        save(self.base / "manifest.json", {"hash": "m", "entries": entries})
        save(self.base / "case.json", {"target": {"platform": "WB55", "overlay": "seed"},
                                       "permitted_sources": ["port.c"]})

    def chain(self, *edits):
        current, attempts, ledger = self.seed, [], []
        for n, change in enumerate(edits, 1):
            step = f"MAP:{n}"
            cand = make_snapshot(current.root, change, "WB55", "m", self.store)
            checks = [{"stage": stage, "status": "PASS", "scope": [step], "revision": cand.revision}
                      for stage in ("BUILD", "STATIC", "HOST_TESTS")]
            attempts.append({"n": n, "task": {"base_revision": current.revision, "step": step, "scope": [step]},
                             "candidate": {"revision": cand.revision, "parent": current.revision},
                             "feedback": {"scope_passed": True, "blocked": False, "results": checks,
                                          "revision": cand.revision, "scope": [step]}})
            ledger.append({"n": n, "candidate": cand.revision, "base_revision": current.revision,
                           "step": step, "accepted": True})
            current = cand
        outcome = {"status": "VERIFIED", "revision": current.revision, "summary": {"attempts": ledger}}
        return Run(self.base, {}, outcome, attempts, None), {"revision": current.revision, "status": "PASS"}

    def test_seed_noop_and_final_do_not_count_as_intermediate(self):
        run, judgment = self.chain({}, {"port.c": "first"}, {}, {"port.c": "last"})
        row = {"archive": ".", "trial_workdir": "trial", "final_judgment": judgment, "model_origin": "recorded",
               "method": "graphrag_spl", "verified": True, "blocked": False}
        result = incremental.from_evaluation(run, self.base / "eval.json", [row])
        self.assertEqual((result["status"], result["intermediate"], result["accepted_noops"]), ("PASS", 1, 2))
        run, judgment = self.chain({}, {"port.c": "last"})
        self.assertEqual(incremental.audit(run, self.store, judgment)["status"], "INCONCLUSIVE")

    def test_temporary_shared_edit_cannot_be_hidden_by_the_final_revision(self):
        run, judgment = self.chain({"common/tsvc.c": "changed"}, {"common/tsvc.c": "fixed", "port.c": "last"})
        self.assertEqual(incremental.audit(run, self.store, judgment)["status"], "FAIL")

    def test_unrelated_file_does_not_count_as_a_migration_step(self):
        run, judgment = self.chain({"extra.txt": "marker"}, {"port.c": "last"})
        self.assertEqual(incremental.audit(run, self.store, judgment)["status"], "FAIL")

    def test_missing_stale_or_disconnected_evidence_cannot_pass(self):
        run, judgment = self.chain({"port.c": "first"}, {"port.c": "last"})
        self.assertEqual(incremental.audit(run, self.store, {"status": "PASS"})["status"], "NOT_RUN")
        self.assertEqual(incremental.audit(run, self.base / "missing", judgment)["status"], "NOT_RUN")
        run.attempts[1]["candidate"]["parent"] = "other"
        self.assertEqual(incremental.audit(run, self.store, judgment)["status"], "FAIL")


class BindingTest(unittest.TestCase):
    def test_one_transport_per_build(self):
        fm = FeatureModel(review.load(CASE / "feature_model.json"))
        common = set(review.load(CASE / "case.yaml")["features"]) - {"IPCC_STM32WB"}
        self.assertFalse(fm.structural_problems(common | {"SPI_BlueNRG_MS"}))
        self.assertFalse(fm.structural_problems(common | {"IPCC_STM32WB"}))
        self.assertTrue(fm.structural_problems(common))
        self.assertTrue(fm.structural_problems(common | {"SPI_BlueNRG_MS", "IPCC_STM32WB"}))

    @unittest.skipUnless(shutil.which("cc"), "requires a host compiler")
    def test_host_rejects_ambiguous_or_missing_selection(self):
        for flags in ([], ["-DBINDING_BNRG", "-DBINDING_WB"]):
            result = subprocess.run(["cc", "-E", "-I.", "-I../common", "-Istubs/bnrg", "-Istubs/wb",
                                     "-I../f407_bluenrgms/Core/Inc", "-I../wb55_cubewb/App", *flags, "harness.c"],
                                    cwd=CASE / "source/host", capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("Select exactly one BLE service binding", result.stderr)

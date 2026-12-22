"""Paired treatment tests using case metadata. No SDK, live model or board needed."""
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from plaimera.domain.models import Blocked, Case, CodeSnapshot, Context
from plaimera.prompts.migration import make_prompt
from plaimera.spl.a06_planner import MigrationPlanner
from plaimera.knowledge.graph import TypedGraph, Provenance
from plaimera.stages.migrate.verify.a02_verifier import Verifier
from plaimera.stages.prepare.a04_case import CasePreparer
from plaimera.studies.design import load_design, matrix_settings
from plaimera.studies.method_evaluation import MethodEvaluation
from plaimera_instruments.contrast import contrasts, paired

ROOT = Path(__file__).resolve().parents[2]
CASE = ROOT / "cases/legacy/case1_ble_temperature_oled_baseline_v4tov5"


class MatrixLoadingTest(unittest.TestCase):
    def test_obsolete_and_malformed_matrices_are_blocked(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "matrix.yaml"
            for body, reason in (("arms: []", "pipelines"), ("pipelines: [{}]", "pipelines"),
                                 ("pipelines: [", "cannot load"), ("[]", "mapping")):
                with self.subTest(body=body), self.assertRaisesRegex(Blocked, reason):
                    path.write_text(body)
                    load_design(path)

    def test_wrong_case_and_missing_pipeline_are_blocked_before_execution(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "matrix.yaml"
            path.write_text((ROOT / "experiments/matrix.yaml").read_text())
            base = path.with_name("base.yaml")
            base.write_text("case: old_case")
            with self.assertRaisesRegex(Blocked, "case ID"):
                load_design(path)
            base.write_text((ROOT / "experiments/base.yaml").read_text())
            with self.assertRaisesRegex(Blocked, "a_llm_only.yaml"):
                load_design(path)


class MatrixTest(unittest.TestCase):
    def setUp(self):
        self.design = load_design(ROOT / "experiments/matrix.yaml")
        self.names = list(self.design["pipelines"])
        self.protocol = json.loads((CASE / "protocol_pilot.json").read_text())
        self.case_id = CasePreparer.load_spec(CASE)["id"]
        self.settings = matrix_settings(self.design, self.case_id, self.protocol, [7])
        data = {k: json.loads((CASE / (k + ".json")).read_text())
                for k in ("knowledge", "taxonomy", "feature_model", "contract")}
        root = CASE / "source"
        legacy = SimpleNamespace(root=root, files=CodeSnapshot.identity(root, "fixture", "F407_BNRG")[1])
        self.case = Case(model=None, legacy_project=legacy,
                         integration_catalog={"Core/Inc/app_conf.h": ["/* USER CODE BEGIN CFG_Task_Id_With_HCI_Cmd_t */"]},
                         spec=CasePreparer.load_spec(CASE), data=data, protocol=self.protocol)
        g = self.g = TypedGraph()
        g.feature_model, g.taxonomy = data["feature_model"], data["taxonomy"]
        prov = Provenance("fixture", "1", "test")
        for f in g.feature_model["features"]:
            g.add("feature:" + f, "Feature", f, prov, name=f)
        for item in data["knowledge"]["concepts"]:
            name = item["id"]
            g.add("concept:" + name, "Concept", name, prov, **item)
            g.add("mapping:" + name, "Mapping", name, prov, concept=name, type=item["mapping_type"])
            for feature in item["features"]:
                g.link("feature:" + feature, "concept:" + name, "ENABLES", "fixture")
            for platform in data["knowledge"]["platforms"]:
                key = f"binding:{platform}:{name}"
                g.add(key, "Binding", name, prov, platform=platform, concept=name)
                g.link("concept:" + name, key, "BINDS", "fixture")
        for item in data["knowledge"]["obligations"]:
            oid = "obligation:" + item["id"]
            g.add(oid, "Obligation", item["requirement"], prov, **item)
            g.link("feature:" + item["trigger"], oid, "TRIGGERS", "fixture")
        for n in range(18):
            g.add(f"doc:{n}", "DocSpan", f"service {n}", prov)
        g.add("proc:heldout", "Procedure", "forbidden", prov)
        g.link("proc:heldout", "doc:0", "APPLIES_TO", "fixture")
        g.link(oid, "doc:0", "DOCUMENTED_IN", "fixture")

    def test_two_treatments_and_repairs(self):
        ev = MethodEvaluation(None, self.design)
        ev.settings = self.settings
        embedder = SimpleNamespace(info={"model": "Xenova/all-MiniLM-L6-v2"},
                                   scores=lambda query, docs: dict.fromkeys(docs, 1))
        system = SimpleNamespace(retriever=SimpleNamespace(embedder=embedder),
                                 case=self.case, prepare=lambda: self.case,
                                 controller=lambda: SimpleNamespace(migrate=lambda *a, **kw: None))
        base = CodeSnapshot(CASE / "seed", "base", "WB55", ())
        feedback = SimpleNamespace(revision="bad", scope_passed=False, diagnostics_text=lambda: "failed")
        seeds, guidance, surfaces = {}, {}, set()
        for arm in self.names:
            full = arm == "b_full_plaimera"
            ev.run_method(system, arm)
            plan = system.planner.plan_migration(self.g, self.case)
            self.assertEqual(sum(s.kind == "obligation" for s in plan.steps), 3 if full else 0)
            obligations = Verifier._obligation_ids(self.case.data("knowledge"), plan, None)
            self.assertEqual(obligations, {"CPU2_BRINGUP", "MAILBOX_IN_SHARED_RAM", "ACI_TASK_LIST"})
            self.assertFalse(Verifier._obligation_ids(self.case.data("knowledge"), plan, ()))
            surfaces.add(frozenset(f for s in plan.steps for f in s.permitted_files))
            mappings = [s for s in plan.steps if s.kind == "mapping"]
            self.assertEqual(len(mappings), 9)
            for step in mappings:
                for fb in (None, feedback):
                    task = plan.for_step(step, "base")
                    ctx = system.retriever.graphrag_retrieve(self.g, task, fb)
                    self.assertNotIn("proc:heldout", ctx.ids())
                    self.assertEqual(ctx.items[0].kind, "LegacySource")
                    self.assertTrue(ctx.items[0].required)
                    system.generator.model = SimpleNamespace(info={})
                    with patch("plaimera.stages.migrate.generate.a07_generator.RecordingModel.generate_patch",
                               side_effect=Blocked("stop before inference")):
                        with self.assertRaisesRegex(Blocked, "stop before inference"):
                            system.generator.llm_migrate(base, ctx, task, fb)
                    prompt = system.generator.last["prompt"]
                    self.assertIn(self.case.data("contract")["target_naming"], prompt)
                    self.assertEqual("Strategy:" in prompt, full)
                    self.assertEqual("mapping type " in prompt, full)
                    self.assertEqual("Authoritative verifier feedback" in prompt, fb is not None)
                    if not full:
                        self.assertEqual(len(ctx.items), 1)
                        self.assertEqual(system.retriever.last_trace["document_seeds"], [])
                        self.assertNotIn("[obligation:", prompt)
                        self.assertNotIn("[feature:", prompt)
                        self.assertNotIn("[doc:", prompt)
                        continue
                    ids = system.retriever.last_trace["document_seeds"]
                    self.assertEqual(len(ids), 14)
                    self.assertEqual(seeds.setdefault(step.id, ids), ids)
                    explicit = {i.id for i in ctx.items if i.kind in ("Feature", "Obligation")}
                    self.assertTrue(explicit)
                    self.assertEqual(guidance.setdefault(step.id, explicit), explicit)
                    self.assertTrue(all(i.required for i in ctx.items if i.id in explicit))
                    self.assertIn("[obligation:CPU2_BRINGUP]", prompt)
                    self.assertIn("[feature:", prompt)
        self.assertEqual(len(surfaces), 1)
        self.assertEqual(len(seeds), 9)

    def test_spl_insertion_uses_only_public_metadata_and_survives_retries(self):
        case = self.case
        step_id = "OBL:ACI_TASK_LIST"
        plan = MigrationPlanner().plan_migration(self.g, case)
        step = plan.step(step_id)
        self.assertEqual(step.permitted_files, (case.spec["target"]["integration_edits"],))
        file, anchor = step.integration_target
        self.assertEqual((file, anchor), ("Core/Inc/app_conf.h", "/* USER CODE BEGIN CFG_Task_Id_With_HCI_Cmd_t */"))
        self.assertIsNone(plan.step("MAP:ADD_GATT_SERVICE").integration_target)
        self.assertFalse(any(s.integration_target for s in MigrationPlanner(False).plan_migration(self.g, case).steps))
        base = CodeSnapshot(CASE / "seed", "base", "WB55", ())
        fb = SimpleNamespace(revision="failed", scope_passed=False, diagnostics_text=lambda: "BUILD FAIL")
        for _ in range(3):
            prompt = make_prompt(base, plan.for_step(step, base.revision), None,
                                 Context((), (), 0, 1000), fb)
            self.assertIn("Public obligation for this attempt: " + step.observables[0], prompt)
            self.assertIn(case.data("contract")["target_naming"], prompt.split("Current files:")[-1])
            self.assertIn(file, prompt)
            self.assertIn(anchor, prompt)
            self.assertNotIn("app_ble.c", prompt)
            self.assertNotIn("custom_app.c", prompt)
        with self.assertRaisesRegex(Blocked, "permitted SDK marker"):
            MigrationPlanner().plan_migration(self.g, case.with_fields(integration_catalog={}))

    def test_matrix_rejects_treatment_drift(self):
        for key, val in [("planner", "legacy_bindings"), ("procedures", True), ("bm25_weight", 0.5)]:
            design = load_design(ROOT / "experiments/matrix.yaml")
            design["pipelines"]["b_full_plaimera"][key] = val
            with self.assertRaises(Blocked):
                matrix_settings(design, self.case_id, self.protocol, [7])

    def test_rejects_missing_extra_or_augmented_baseline(self):
        for change in ("missing", "extra", "retrieval", "spl"):
            design = load_design(ROOT / "experiments/matrix.yaml")
            arms = design["pipelines"]
            if change == "missing":
                arms.pop("b_full_plaimera")
            elif change == "extra":
                arms["c_graphrag"] = arms["b_full_plaimera"]
            elif change == "retrieval":
                arms["a_llm_only"]["retriever"] = "graphrag"
            else:
                arms["a_llm_only"]["context_sources"].append("spl")
            with self.subTest(change=change), self.assertRaises(Blocked):
                matrix_settings(design, self.case_id, self.protocol, [7])

    def test_journal_retains_distinct_methods_and_resumes(self):
        def assemble(*args, **kwargs):
            raise Blocked("offline test")
        with tempfile.TemporaryDirectory() as tmp:
            ev = MethodEvaluation(assemble, self.design)
            with self.assertRaisesRegex(Blocked, "model-config"):
                ev.evaluate_methods(CASE, "pilot", self.names, [7], Path(tmp))
            config = Path(tmp) / "model.json"
            config.write_text(json.dumps({"backend": "ollama", "model": "qwen3:8b"}))
            for _ in range(2):
                report = ev.evaluate_methods(CASE, "pilot", self.names, [7], Path(tmp), config)
                self.assertEqual(len(report["rows"]), 2)
                self.assertEqual(set(report["summary"]), set(self.names))
                self.assertEqual(report["trial_seeds"], [7])
                self.assertTrue(all(row["blocked"] for row in report["rows"]))

    def test_primary_difference_uses_only_matched_nonblocked_pairs(self):
        baseline, full = self.names
        rows = [dict(method=m, task="t", seed=i, attempts=2, verified=passed,
                     blocked=(i == 3 and m == full))
                for i, flags in enumerate([(True, False), (True, True), (False, False), (False, True)])
                for m, passed in zip(self.names, flags)]
        rows.append(dict(method=full, task="t", seed=4, attempts=2, verified=True))
        result = paired(rows, full, baseline)
        self.assertEqual((result["pairs"], result["blocked_pairs"], result["unpaired_trials"]), (3, 1, 1))
        self.assertAlmostEqual(result["verified_rate_difference_pp"], -100 / 3)
        self.assertIsNone(paired(rows[6:], full, baseline)["verified_rate_difference_pp"])

    def test_costs_use_all_nonblocked_pairs_and_reject_duplicate_trials(self):
        rows = [dict(method=m, task="t", seed=i, blocked=i == 2 and j == 1, attempts=10-j,
                     prompt_tokens=20+j, verified=j == 1) for i in range(3)
                for j, m in enumerate(self.names)]
        result = contrasts(rows)["contrasts"]
        self.assertEqual(len(result), 1)
        c = result[0]
        self.assertEqual((c["method"], c["baseline"]), ("b_full_plaimera", "a_llm_only"))
        self.assertEqual((c["pairs"], c["blocked_pairs"]), (2, 1))
        self.assertEqual(c["costs"]["attempts"]["bootstrap_ci95"], [-1, -1])
        self.assertEqual(c["costs"]["prompt_tokens"]["mean_difference"], 1)
        self.assertIsNone(c["costs"]["output_tokens"]["mean_difference"])
        with self.assertRaises(ValueError):
            paired(rows + [rows[0]], self.names[1], self.names[0])

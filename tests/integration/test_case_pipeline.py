"""Tests on the real case data. They need the pinned vendor repositories
(python -m plaimera fetch); the end-to-end test also needs the ARM toolchain
and a host C compiler, and runs only with PLAIMERA_SLOW=1."""
import os
import pathlib
import shutil
import tempfile
import unittest

from plaimera.stages.retrieve.a03_retriever import Retriever
from plaimera.stages.prepare.a04_case import CasePreparer
from plaimera.knowledge.a05_graph_builder import GraphBuilder
from plaimera.spl.a06_planner import FeatureModel, MigrationPlanner
from plaimera.domain.models import Blocked, RunOutcome

ROOT = pathlib.Path(__file__).resolve().parents[2]
CASE = ROOT / "cases" / "legacy" / "case1_ble_temperature_oled_baseline_v4tov5"
HAVE_VENDOR = (CASE / "artifacts" / "STM32CubeWB" / "Middlewares").exists()


@unittest.skipUnless(HAVE_VENDOR, "vendor repositories not fetched")
class CaseTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        cls.case = CasePreparer().load(CASE, "rehearsal", pathlib.Path(cls.tmp))
        cls.graph = GraphBuilder().build_graph(cls.case)

    def test_graph_anchors_and_layouts_verified(self):
        stats = self.graph.stats()
        k = self.case.data("knowledge")
        anchors = {(d["repo"], d["path"], d["line"]) for group in
                   [o["docs"] for o in k["obligations"]] + [b.get("docs", []) for b in k["bindings"]]
                   + [[r["doc"]] for r in k["template_facts"]["isr_roots"] if "doc" in r]
                   for d in group}
        graph_anchors = {(node.attrs["repo"], node.attrs["path"], node.attrs["line"])
                         for node in self.graph.nodes("DocSpan") if node.attrs.get("line") is not None}
        self.assertEqual(graph_anchors, anchors)
        self.assertEqual(stats["nodes"]["Concept"], 9)
        # legacy and target aci_gatt_add_char stay distinct
        self.assertTrue(self.graph.has("sym:LEGACY:aci_gatt_add_char"))
        self.assertTrue(self.graph.has("sym:TARGET:aci_gatt_add_char"))

    def test_matrix_on_pinned_graph(self):
        from plaimera.adapters.embeddings import SentenceEmbedder
        from plaimera.studies.design import load_design, matrix_settings
        import json
        design = load_design(ROOT / "experiments/matrix.yaml")
        cfg = matrix_settings(design, self.case.id,
                              json.loads((CASE / "protocol_pilot.json").read_text()), [1])
        model = SentenceEmbedder(ROOT / "models/minilm")
        for name, arm in cfg.items():
            plan = MigrationPlanner(spl=arm["spl"]).plan_migration(self.graph, self.case)
            retriever = Retriever(mode=arm["retrieval"], embedder=model, study=arm)
            for step in plan.steps:
                task = plan.for_step(step, self.case.target_project.revision)
                ctx = retriever.graphrag_retrieve(self.graph, task)
                self.assertFalse(any(i.kind == "Procedure" for i in ctx.items))
                self.assertEqual(any(i.kind == "Obligation" for i in ctx.items), arm["spl_context"])
                if name == "a_llm_only":
                    self.assertEqual({item.kind for item in ctx.items}, {"LegacySource"})
                    self.assertEqual(retriever.last_trace["document_seeds"], [])
                elif step.kind == "mapping":
                    ids = retriever.last_trace["document_seeds"]
                    self.assertEqual(len(ids), 14)
                    self.assertEqual(len(set(ids)), 14)

    def test_seed_feedback_does_not_name_expected_answers(self):
        from plaimera.stages.migrate.verify.a02_verifier import Verifier
        from plaimera.domain.models import Feedback, CheckStatus
        verifier = Verifier(None, None, None, None, None)
        for full, step, hidden in [
            (True, "OBL:ACI_TASK_LIST", ("CFG_TASK_TEMPERATURE_TICK_ID", "USER CODE BEGIN")),
            (False, "MAP:ADD_GATT_SERVICE", ("aci_gatt_add_service",)),
        ]:
            plan = MigrationPlanner(spl=full).plan_migration(self.graph, self.case)
            code = self.case.target_project
            feedback = Feedback(code.revision, (step,), False)
            status, diagnostics, _, _ = verifier._static(code, self.case, (step,), plan, feedback)
            self.assertEqual(status, CheckStatus.FAIL)
            self.assertIn(step.split(":")[1], str(diagnostics))
            for answer in hidden:
                self.assertNotIn(answer, str(diagnostics))

    def test_trial_seed_does_not_inherit_reference_integration_hooks(self):
        import json
        path = self.case.target_project.root / self.case.spec["target"]["integration_edits"]
        self.assertEqual(json.loads(path.read_text())["edits"], [])
        reference = CASE / "source" / self.case.spec["target"]["integration_edits"]
        self.assertEqual(len(json.loads(reference.read_text())["edits"]), 4)

    def test_extra_startup_references_fail_static_verification(self):
        from plaimera.artifacts import make_snapshot
        from plaimera.stages.migrate.verify.a02_verifier import Verifier
        from plaimera.domain.models import Feedback, CheckResult, CheckStatus, Stage
        source = (CASE / "source/wb55_cubewb/App/custom_app.c").read_text()
        for call in ("APP_BLE_Init();", "SHCI_C2_BLE_Init(0);"):
            with self.subTest(call=call):
                candidate = make_snapshot(CASE / "source", {"wb55_cubewb/App/custom_app.c":
                    source.replace("void Custom_APP_Init(void)\n{", "void Custom_APP_Init(void)\n{\n  " + call, 1)},
                    "WB55", self.case.manifest.hash, pathlib.Path(self.tmp) / "startup-ownership")
                fb = Feedback(candidate.revision, None, False)
                fb.record(CheckResult(Stage.BUILD, CheckStatus.PASS, candidate.revision, None))
                status, diagnostics, _, _ = Verifier(None, None, None, None, None)._static(
                    candidate, self.case, None, None, fb)
                self.assertEqual(status, CheckStatus.FAIL)
                self.assertTrue(any("startup ownership" in d for d in diagnostics), diagnostics)

    def test_plan_order_and_strategies(self):
        plan = MigrationPlanner().plan_migration(self.graph, self.case)
        ids = [s.id for s in plan.steps]
        self.assertEqual(ids[:3], ["OBL:CPU2_BRINGUP", "OBL:MAILBOX_IN_SHARED_RAM", "OBL:ACI_TASK_LIST"])
        self.assertEqual(ids[-1], "MAP:APP_TICK")
        self.assertLess(ids.index("MAP:ADD_GATT_SERVICE"), ids.index("MAP:ADD_GATT_CHAR"))

    def test_capability_and_selection_rules(self):
        fm = FeatureModel(self.graph.feature_model)
        sel = set(self.case.features())
        self.assertEqual(fm.structural_problems(sel), [])
        self.assertTrue(fm.structural_problems(sel | {"SPI_BlueNRG_MS"}))   # two transports
        self.assertTrue(fm.capability_problems(sel | {"ExtAdv"}, set(self.case.spec["target_capabilities"])))

    def test_retrieval_covers_required_items_and_respects_budget(self):
        plan = MigrationPlanner().plan_migration(self.graph, self.case)
        step = plan.steps[-1]
        task = plan.for_step(step, self.case.target_project.revision)
        ctx = Retriever().graphrag_retrieve(self.graph, task, None)
        self.assertLessEqual(ctx.tokens, ctx.budget)
        self.assertIn("obligation:ACI_TASK_LIST", ctx.ids())
        binding_docs={e.dst for ref in step.source_refs+step.target_refs if self.graph.get(ref) is not None and self.graph.get(ref).type=="Binding" for e in self.graph.out_edges(ref,["DOCUMENTED_IN"])}
        self.assertTrue(binding_docs <= set(ctx.ids()))
        self.assertTrue(all(i.required for i in ctx.items if i.id in binding_docs))
        self.assertTrue(any(i.id.startswith("requirement:") for i in ctx.items if i.required))
        tight = self.case.with_fields(protocol={**dict(self.case.protocol), "token_budget": 50})
        with self.assertRaises(Blocked):
            Retriever().graphrag_retrieve(self.graph, plan.for_step(step, "r").__class__(
                step, "r", (step.id,), step.concepts, tight, 1), None)

    def test_unknown_and_indirect_interrupt_calls_block(self):
        from plaimera.artifacts import make_snapshot
        from plaimera.stages.migrate.verify.a02_verifier import Verifier
        from plaimera.domain.models import Feedback,CheckResult,CheckStatus,Stage
        source=(CASE/"source/wb55_cubewb/App/custom_app.c").read_text()
        for call in ["HAL_Unexpected_ISR_Call();","(*callback)();"]:
            with self.subTest(call=call):
                snap=make_snapshot(CASE/"source",{"wb55_cubewb/App/custom_app.c":source.replace("  tick_ms = HAL_GetTick();","  tick_ms = HAL_GetTick();\n  "+call,1)},"WB55",self.case.manifest.hash,pathlib.Path(self.tmp)/"unknown-isr")
                fb=Feedback(snap.revision,None,False)
                fb.record(CheckResult(stage=Stage.BUILD,status=CheckStatus.PASS,revision=snap.revision,scope=None))
                with self.assertRaises(Blocked):Verifier(None,None,None,None,None)._static(snap,self.case,None,None,fb)

    def test_live_pilot_refuses_recorded_patches(self):
        with self.assertRaisesRegex(Blocked, "actual model configuration"):
            CasePreparer().load(CASE, "pilot", pathlib.Path(self.tmp) / "pilot")

    def test_acceptance_protocol_blocks(self):
        with self.assertRaises(Blocked):
            CasePreparer().load(CASE, "acceptance", pathlib.Path(self.tmp) / "acc")

    def test_cpu2_binary_hash_is_checked(self):
        spec = CasePreparer.load_spec(CASE)
        manifest, problems = CasePreparer().pin_and_hash(CASE, spec, "rehearsal", None)
        self.assertEqual(problems, [])
        firmware_paths = {entry["path"] for entry in manifest.entries if entry["kind"] == "source"}
        case_paths = {entry["path"] for entry in manifest.entries if entry["kind"] == "case_file"}
        self.assertTrue(firmware_paths)
        self.assertTrue(firmware_paths.isdisjoint(case_paths))
        self.assertFalse(any("build" in pathlib.Path(path).parts for path in case_paths))
        spec["cpu2"] = dict(spec["cpu2"], sha256="0" * 64)
        _, problems = CasePreparer().pin_and_hash(CASE, spec, "rehearsal", None)
        self.assertTrue(any("SHA-256" in p for p in problems), problems)


@unittest.skipUnless(HAVE_VENDOR and os.environ.get("PLAIMERA_SLOW") == "1"
                     and shutil.which("arm-none-eabi-gcc") and shutil.which("cc"),
                     "set PLAIMERA_SLOW=1 with the toolchains installed")
class EndToEndTest(unittest.TestCase):
    def test_rehearsal_migration_verifies(self):
        from plaimera.studies.method_evaluation import MethodEvaluation
        from plaimera.system import assemble
        s = assemble(CASE, "rehearsal", pathlib.Path(tempfile.mkdtemp()))
        case = s.prepare()
        out = s.controller().migrate(case)
        self.assertEqual(out.status, RunOutcome.VERIFIED, out.reason)
        self.assertEqual(out.attempts_used, 14)
        self.assertEqual(out.evidence_origin, "host_model")
        judgment = MethodEvaluation.independent_final_check(s, out)
        self.assertEqual(judgment["status"], "PASS", judgment)
        self.assertEqual(judgment["revision"], out.revision)
        from plaimera_instruments.archive_reader import load_run
        from plaimera_instruments.incremental import audit
        result = audit(load_run(out.archive), case.workdir / "snapshots", judgment)
        self.assertEqual(result["status"], "PASS", result)
        self.assertGreater(result["intermediate"], 0)
        self.assertIn("common/temperature_app.c", result["common_sha256"])
        print(f"RQ4 recorded rehearsal: {result['intermediate']} distinct intermediate revisions, "
              f"{result['accepted_noops']} accepted unchanged attempts, "
              f"{len(result['common_sha256'])} unchanged shared files, final {out.revision}")
        static = next(r for r in judgment["verification"]["results"] if r["stage"] == "STATIC")
        self.assertTrue({f"obligation {o['id']}" for o in case.data("knowledge")["obligations"]}
                        <= set(static["tests_run"]))

    def test_precheck_policy_against_real_sdk_and_firmware(self):
        """Recorded control fixture only: no claim about live model quality."""
        from plaimera.studies.method_evaluation import MethodEvaluation
        from plaimera.system import assemble
        s = assemble(CASE, "rehearsal", pathlib.Path(tempfile.mkdtemp()), archive_root=ROOT / "runs")
        case = s.prepare()
        case = case.with_fields(protocol={**dict(case.protocol), "id": "test-rehearsal-precheck",
                                         "verify_before_generate": True})
        s.case = case
        out = s.controller().migrate(case, label="trial-precheck-rehearsal")
        checks = out.summary["prechecks"]
        self.assertEqual([(c["step"], c["passed"]) for c in checks[:3]], [
            ("OBL:CPU2_BRINGUP", True), ("OBL:MAILBOX_IN_SHARED_RAM", True),
            ("OBL:ACI_TASK_LIST", False)])
        self.assertTrue(all(c["revision"] == case.target_project.revision for c in checks[:3]))
        self.assertEqual(out.summary["attempts"][0]["step"], "OBL:ACI_TASK_LIST")
        self.assertEqual(out.summary["attempts"][0]["attempt"], 1)
        self.assertGreater(out.attempts_used, 0)
        self.assertLess(out.attempts_used, 14)
        self.assertEqual(out.status, RunOutcome.VERIFIED, out.reason)
        judgment = MethodEvaluation.independent_final_check(s, out)
        self.assertEqual(judgment["status"], "PASS", judgment)


if __name__ == "__main__":
    unittest.main()

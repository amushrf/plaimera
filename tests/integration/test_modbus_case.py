"""The Modbus RTU case on its real stacks (python -m plaimera fetch --case cases/legacy/case3_modbus_freertos2zephyr).
The end-to-end tests build Zephyr for the host and run only with PLAIMERA_SLOW=1."""
import contextlib
import importlib.util
import io
import json
import os
import pathlib
import shutil
import tempfile
import unittest

from plaimera import cli
from plaimera.domain.models import Blocked, CheckStatus, RunOutcome, Stage
from plaimera.knowledge.a05_graph_builder import GraphBuilder
from plaimera.knowledge.drafting import compare, draft
from plaimera.spl.a06_planner import MigrationPlanner
from plaimera.stages.prepare.a04_case import CasePreparer

ROOT = pathlib.Path(__file__).resolve().parents[2]
CASE = ROOT / "cases" / "legacy" / "case3_modbus_freertos2zephyr"
FETCHED = all((CASE / "artifacts" / name / ".git").exists() for name in ("freemodbus", "FreeRTOS-Kernel", "zephyr"))
TOOLS = (all(shutil.which(t) for t in ("cc", "make", "cmake", "ninja"))
         and all(importlib.util.find_spec(m) for m in ("elftools", "jsonschema", "packaging", "pykwalify")))


class DeclarationTest(unittest.TestCase):
    def test_configuration_feedback_only_uses_public_setting_names(self):
        from plaimera.stages.migrate.verify.a02_verifier import Verifier
        knowledge = json.loads((CASE / "knowledge.json").read_text())
        ob = next(x for x in knowledge["obligations"] if x["id"] == "MODBUS_KCONFIG")
        key = "CONFIG_MODBUS_FC08_DIAGNOSTIC"
        describe = Verifier._configuration_failure
        message = describe(ob, f"^{key}=n$")
        self.assertIn(key, message)
        self.assertEqual(message, describe(ob, f"^{key}=y$"))
        self.assertNotIn("=", message)
        self.assertNotIn("CONFIG_PRIVATE", describe(ob, "^CONFIG_PRIVATE=y$"))

    def test_reference_and_seed_stay_apart(self):
        spec = CasePreparer.load_spec(CASE)
        for rel in spec["permitted_sources"]:
            seed = (CASE / "seed" / rel).read_text()
            self.assertIn("MIGRATE[", seed)
            self.assertNotEqual(seed, (CASE / "source" / rel).read_text())
        # The held-out scenario must not reach the repair loop.
        for name in ("rehearsal", "exploratory"):
            protocol = json.loads((CASE / f"protocol_{name}.json").read_text())
            self.assertNotIn("heldout", json.dumps(protocol))
        self.assertNotIn("heldout", (CASE / "contract.json").read_text())


@unittest.skipUnless(FETCHED, "case artifacts not fetched")
class PlanTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.case = CasePreparer().load(CASE, "rehearsal", pathlib.Path(tempfile.mkdtemp()))
        cls.graph = GraphBuilder().build_graph(cls.case)

    def test_plan_has_six_mappings_and_two_obligations(self):
        steps = [s.id for s in MigrationPlanner().plan_migration(self.graph, self.case).steps]
        self.assertEqual(steps[:3], ["OBL:MODBUS_DEVICETREE", "OBL:MODBUS_KCONFIG", "MAP:START_SERVER"])
        self.assertEqual(len(steps), 8)

    def test_indexed_document_is_citable_evidence(self):
        ids = [n.id for n in self.graph.nodes("DocSpan") if "index.rst#" in n.id]
        self.assertTrue(ids)
        self.assertTrue(all(self.graph.get(i).prov.artifact for i in ids))

    def test_draft_lists_every_reviewed_target(self):
        result = compare(draft(self.case), self.case)
        self.assertEqual((result["functions"], result["listed"]), (6, 6))

    def test_readiness_lists_what_is_open(self):
        rows = {r[0]: r[1:] for r in cli.readiness(CASE, "rehearsal", pathlib.Path(tempfile.mkdtemp()))}
        self.assertEqual(rows["replay reference traces (O7)"], ("READY", "the case checks no replay"))
        self.assertNotIn("arm_gcc", rows["toolchain"][1])           # the case's own tools, not the BLE cross compiler
        self.assertEqual(rows["expected deltas"][0], "READY")

    def test_commands_name_what_the_case_lacks(self):
        for command, missing in (("predict", "change tasks"), ("capture", "engineering session"),
                                 ("transfer", "transfer platform")):
            with self.subTest(command=command), contextlib.redirect_stderr(io.StringIO()) as err:
                self.assertNotEqual(cli.main([command, "--case", str(CASE), "--workdir", tempfile.mkdtemp()]), 0)
                self.assertIn(f"case {CASE.name} has no {missing}", err.getvalue())

    def test_unreviewed_binding_is_refused(self):
        knowledge = json.loads((CASE / "knowledge.json").read_text())
        knowledge["bindings"][0]["status"] = "proposed"
        data = {n: self.case.data(n) for n in ("feature_model", "taxonomy", "contract", "timing")}
        with self.assertRaisesRegex(Blocked, "is a draft"):
            GraphBuilder().build_graph(self.case.with_fields(data={**data, "knowledge": knowledge}))


@unittest.skipUnless(FETCHED and TOOLS and os.environ.get("PLAIMERA_SLOW") == "1",
                     "set PLAIMERA_SLOW=1 with the artifacts and host tools installed")
class EndToEndTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from plaimera.system import assemble
        cls.work = pathlib.Path(tempfile.mkdtemp())
        cls.system = assemble(CASE, "rehearsal", cls.work, archive_root=cls.work / "runs")
        cls.case = cls.system.prepare()
        cls.outcome = cls.system.controller().migrate(cls.case)

    def test_rehearsal_verifies_and_holds_on_the_unseen_scenario(self):
        from plaimera.studies.method_evaluation import MethodEvaluation
        self.assertEqual(self.outcome.status, RunOutcome.VERIFIED, self.outcome.reason)
        self.assertEqual(self.outcome.attempts_used, 9)
        final = self.outcome.summary["final_feedback"]
        self.assertEqual(set(final["not_applicable"]), {"TIMING"})
        self.assertNotIn("TIMING", [r["stage"] for r in final["results"]])
        judgment = MethodEvaluation.independent_final_check(self.system, self.outcome)
        self.assertEqual(judgment["status"], "PASS", judgment)
        self.assertGreater(judgment["result"]["exchanges"], 8)

    def verify(self, rel, old, new, case=None):
        from plaimera.artifacts import make_snapshot
        case = case or self.case
        base = self.work / "snapshots" / self.outcome.revision / "firmware"
        text = (base / rel).read_text()
        self.assertEqual(text.count(old), 1, old)
        snap = make_snapshot(base, {rel: text.replace(old, new)}, "ZEPHYR", case.manifest.hash, self.work / "mutants")
        return self.system.verifier.verify(snap, case)

    def test_wrong_migrations_are_rejected(self):
        binding = "zephyr/src/modbus_binding.c"
        for rel, old, new, stage, message in (
                ("zephyr/prj.conf", "CONFIG_MODBUS_FC08_DIAGNOSTIC=n", "", Stage.STATIC, "FC08"),
                (binding, ".discrete_input_rd = discrete_input_rd,", "", Stage.BUILD, "discrete_input_rd"),
                (binding, "node_holding_read(addr, reg)", "node_holding_read(addr + 1, reg)", Stage.HOST_TESTS, "holding"),
                (binding, ".unit_id = NODE_UNIT_ID", ".unit_id = 1", Stage.HOST_TESTS, "legacy node answers"),
                (binding, "if (node_holding_check(addr", "if (node_holding_write(addr", Stage.HOST_TESTS, "blocks"),
                (binding, "MODBUS_MODE_RTU", "MODBUS_MODE_ASCII", Stage.HOST_TESTS, "answers")):
            with self.subTest(change=old):
                failure = self.verify(rel, old, new).first_failure()
                self.assertIsNotNone(failure)
                self.assertEqual((failure.stage, failure.status), (stage, CheckStatus.FAIL), failure.diagnostics)
                self.assertIn(message, " ".join(failure.diagnostics))

    # What Zephyr does when the callback writes each register at once.
    PARTIAL_WRITE = {"id": "D1", "kind": "behavior", "scenario": "partial", "exchange": "register after the rejected write",
                     "legacy": "0a030200001d85", "target": "0a0302aaaae35a", "status": "approved"}

    def test_partial_block_write_is_judged_by_the_declared_difference(self):
        """Exact legacy behavior always passes; the partial write passes only where a difference permits it."""
        from plaimera.artifacts import make_snapshot
        base = self.work / "snapshots" / self.outcome.revision / "firmware"
        rel, body = "zephyr/src/modbus_binding.c", (base / "zephyr/src/modbus_binding.c").read_text()
        check = "if (node_holding_check(addr, reg) != 0"
        self.assertEqual(body.count(check), 1)
        direct = body.replace(check, "if (node_holding_write(addr, reg) != 0")
        criteria = {"scenarios": ["partial"], "suite": [{"scenario": "partial", "trials": 1}]}
        contract = {**dict(self.case.data("contract")), "expected_deltas": [self.PARTIAL_WRITE]}
        data = {n: self.case.data(n) for n in ("knowledge", "feature_model", "taxonomy", "timing")}
        permissive = self.case.with_fields(data={**data, "contract": contract})
        for name, source, passes_without_delta in (("atomic", body, True), ("partial", direct, False)):
            snap = make_snapshot(base, {rel: source}, "ZEPHYR", self.case.manifest.hash, self.work / "mutants")
            built = self.system.toolchain.build_host(snap, ["node"])
            self.assertTrue(built.ok, built.log[-2000:])
            episodes = self.system.verifier.hil.run_hil(snap, criteria["suite"], self.case.rig, self.case.manifest,
                                                        self.work / f"d1-{name}")
            for permitted, expected in (([self.PARTIAL_WRITE], True), ([], passes_without_delta)):
                with self.subTest(target=name, permitted=bool(permitted)):
                    status, differences = self.system.behavior.compare_behavior(
                        self.case.baseline, episodes, {**criteria, "expected_deltas": permitted})
                    self.assertEqual(status == CheckStatus.PASS, expected, differences)
                    # The per-step host tests must agree with the full comparison.
                    diags = self.case.checks.host_tests(self.system.verifier, snap, permissive if permitted else self.case,
                                                        ["partial"], False, self.work / f"d1-{name}-step")[0]
                    self.assertEqual(not diags, expected, diags)

    def test_prepare_reports_a_case_without_replay_model(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(cli.main(["prepare", "--case", str(CASE), "--workdir", str(self.work / "cli")]), 0)
        self.assertIsNone(json.loads(out.getvalue())["replay_transitions"])


if __name__ == "__main__":
    unittest.main()

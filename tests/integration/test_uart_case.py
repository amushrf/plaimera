"""The UART case: one source file, three steps (python -m plaimera fetch --case cases/legacy/case4_uart_f407towb55).
The end-to-end tests cross-compile both boards and run only with PLAIMERA_SLOW=1."""
import json
import os
import pathlib
import shutil
import tempfile
import unittest

from plaimera.domain.models import CheckStatus, RunOutcome, Stage
from plaimera.stages.prepare.a04_case import CasePreparer

ROOT = pathlib.Path(__file__).resolve().parents[2]
CASE = ROOT / "cases" / "legacy" / "case4_uart_f407towb55"
PORT = "wb55/uart_port.c"
FETCHED = all((CASE / "artifacts" / row["name"] / ".git").exists()
              for row in CasePreparer.load_spec(CASE)["vendor_repos"])
TOOLS = all(shutil.which(t) for t in ("cc", "make", "arm-none-eabi-gcc"))


class DeclarationTest(unittest.TestCase):
    def test_seed_holds_no_solution(self):
        seed, reference = ((CASE / folder / PORT).read_text() for folder in ("seed", "source"))
        for name in ("HAL_GPIO_Init", "HAL_UART_Init", "HAL_UART_Transmit"):
            self.assertIn(name, reference)
            self.assertNotIn(name, seed)

    def test_heldout_scenario_stays_out_of_the_repair_loop(self):
        for name in ("contract.json", "protocol_rehearsal.json", "protocol_exploratory.json"):
            self.assertNotIn("heldout", (CASE / name).read_text())

    def test_live_protocol_differs_only_in_needing_a_model(self):
        rehearsal, live = (json.loads((CASE / f"protocol_{n}.json").read_text()) for n in ("rehearsal", "exploratory"))
        self.assertTrue(live.pop("require_actual_model"))
        for protocol in (rehearsal, live):
            del protocol["id"], protocol["purpose"]
        self.assertEqual(live, rehearsal)


@unittest.skipUnless(FETCHED and TOOLS and os.environ.get("PLAIMERA_SLOW") == "1",
                     "set PLAIMERA_SLOW=1 with the artifacts and compilers installed")
class EndToEndTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from plaimera.system import assemble
        cls.work = pathlib.Path(tempfile.mkdtemp())
        cls.system = assemble(CASE, "rehearsal", cls.work, archive_root=cls.work / "runs")
        cls.case = cls.system.prepare()
        cls.outcome = cls.system.controller().migrate(cls.case)

    def test_recorded_migration_is_verified_in_three_steps(self):
        from plaimera.studies.method_evaluation import MethodEvaluation
        self.assertEqual(self.outcome.status, RunOutcome.VERIFIED, self.outcome.reason)
        self.assertEqual(self.outcome.attempts_used, 3)
        self.assertEqual(set(self.outcome.summary["final_feedback"]["not_applicable"]), {"TIMING", "CONFORMANCE"})
        judgment = MethodEvaluation.independent_final_check(self.system, self.outcome)
        self.assertEqual(judgment["status"], "PASS", judgment)

    def verify(self, *changes):
        from plaimera.artifacts import make_snapshot
        base = self.work / "snapshots" / self.outcome.revision / "firmware"
        text = (base / PORT).read_text()
        for old, new in changes:
            self.assertEqual(text.count(old), 1, old)
            text = text.replace(old, new)
        snap = make_snapshot(base, {PORT: text}, "WB55", self.case.manifest.hash, self.work / "variants")
        return self.system.verifier.verify(snap, self.case)

    def test_wrong_ports_are_rejected(self):
        for old, new, stage, message in (
                ("GPIO_AF7_USART1", "GPIO_AF7_USART2", Stage.BUILD, "GPIO_AF7_USART2"),     # the F407 name
                ("  __HAL_RCC_USART1_CLK_ENABLE();\n", "", Stage.HOST_TESTS, "uart_clock is false"),
                ("GPIO_PIN_6", "GPIO_PIN_2", Stage.HOST_TESTS, 'mode is "input"'),          # the F407 pin
                ("115200U", "9600U", Stage.HOST_TESTS, "9592 8N1"),
                ("UART_PARITY_NONE", "UART_PARITY_EVEN", Stage.HOST_TESTS, "115200 7E1"),
                ("UART_HWCONTROL_NONE", "UART_HWCONTROL_RTS_CTS", Stage.HOST_TESTS, "115200 8N1 with CR3 bits 300"),
                ("GPIO_MODE_AF_PP", "GPIO_MODE_AF_OD", Stage.HOST_TESTS, "open_drain is true"),
                ("data, size,", "data, (uint16_t)(size - 1U),", Stage.HOST_TESTS, "lines: received"),
                ("size, 100U", "size, 5000U", Stage.HOST_TESTS, "busy: waited_ms is 5000, expected 100")):
            with self.subTest(change=new or old):
                failure = self.verify((old, new)).first_failure()
                self.assertIsNotNone(failure)
                self.assertEqual((failure.stage, failure.status), (stage, CheckStatus.FAIL), failure.diagnostics)
                self.assertIn(message, " ".join(failure.diagnostics))

    def test_other_correct_ports_are_accepted(self):
        for changes in ([("UART_MODE_TX;", "UART_MODE_TX_RX;")],
                        [("static void pins_init(void)\n{", "void HAL_UART_MspInit(UART_HandleTypeDef *huart)\n{\n  (void)huart;"),
                         ("  pins_init();\n", "")]):
            with self.subTest(change=changes[0][1]):
                feedback = self.verify(*changes)
                self.assertTrue(feedback.all_required_checks_passed, feedback.diagnostics_text())


if __name__ == "__main__":
    unittest.main()

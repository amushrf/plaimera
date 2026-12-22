"""plaimera_instruments: measurements around the pipeline, on synthetic archives and the case knowledge.

No vendor sources, toolchain, model or embedding files are needed.
"""
import json
import pathlib
import tempfile
import unittest

from plaimera.studies.method_evaluation import METHODS
from plaimera.knowledge.graph import Provenance, TypedGraph
from plaimera_instruments import alignment, contrast, questions, refinement, report, retrieval, stats
from plaimera_instruments.archive_reader import load_run

CASE = pathlib.Path(__file__).resolve().parents[2] / "cases" / "legacy" / "case1_ble_temperature_oled_baseline_v4tov5"
PROV = Provenance("test", "fixture", "manual")


def check(stage, status):
    return {"stage": stage, "status": status, "diagnostics": []}


def feedback(*results, scope_passed):
    return {"scope_passed": scope_passed, "blocked": False, "results": list(results)}


def write_run(root: pathlib.Path) -> pathlib.Path:
    """A run with one obligation step (accepted first time) and two mapping steps (one repaired)."""
    run = root / "migration-test"
    (run / "attempts").mkdir(parents=True)
    graph = TypedGraph("m")
    graph.add("obligation:BRINGUP", "Obligation", "bring up cpu2", PROV, platform="WB55", requirement="r")
    graph.add("doc:bringup", "DocSpan", "SHCI_C2_BLE_Init must complete first", PROV)
    graph.add("concept:SEND", "Concept", "send a command", PROV)
    graph.add("req:send-order", "Requirement", "commands complete in order", PROV)
    graph.add("doc:other", "DocSpan", "unrelated", PROV)
    graph.link("obligation:BRINGUP", "doc:bringup", "DOCUMENTED_IN", "test")
    graph.link("concept:SEND", "req:send-order", "REQUIRES", "test")
    graph.to_json(run / "graph.json")
    (run / "plan.json").write_text(json.dumps({"steps": [
        {"id": "OBL:BRINGUP", "type": "OBLIGATION"}, {"id": "MAP:SEND", "type": "TRANSPORT_SHIFT"},
        {"id": "MAP:TICK", "type": "TRANSPORT_SHIFT"}, {"id": "MAP:NEVER", "type": "ONE_TO_ONE"}]}))
    (run / "outcome.json").write_text(json.dumps({"status": "REVIEW_REQUIRED"}))
    (run / "model.json").write_text(json.dumps({"kind": "recorded"}))
    attempts = [
        ("01-OBL_BRINGUP-a1", "OBL:BRINGUP", "OBLIGATION", 1, ["obligation:BRINGUP", "doc:bringup"],
         ["doc:bringup", "doc:other"], feedback(check("BUILD", "PASS"), check("HOST_TESTS", "PASS"), scope_passed=True), 0.9),
        ("02-MAP_SEND-a1", "MAP:SEND", "TRANSPORT_SHIFT", 1, [], ["doc:other", "req:send-order"],
         feedback(check("BUILD", "PASS"), check("HOST_TESTS", "FAIL"), scope_passed=False), 0.2),
        ("03-MAP_SEND-a2", "MAP:SEND", "TRANSPORT_SHIFT", 2, [], ["req:send-order"],
         feedback(check("BUILD", "PASS"), check("HOST_TESTS", "PASS"), scope_passed=True), 0.5),
        ("04-MAP_TICK-a1", "MAP:TICK", "TRANSPORT_SHIFT", 1, [], ["doc:other"],
         feedback(check("BUILD", "FAIL"), scope_passed=False), 0.1),
    ]
    for name, step, mtype, attempt, required, seeds, fb, score in attempts:
        d = run / "attempts" / name
        d.mkdir()
        (d / "task.json").write_text(json.dumps({"step": step, "type": mtype, "attempt": attempt}))
        items = [{"id": i, "required": True, "score": 1.0} for i in required]
        items += [{"id": s, "required": False, "score": score} for s in seeds if s not in required]
        (d / "context.json").write_text(json.dumps({"retrieval": {"seeds": seeds, "required": required}, "items": items}))
        (d / "feedback.json").write_text(json.dumps(fb))
        (d / "candidate.json").write_text(json.dumps({"revision": "r-" + name[:2]}))
    return run


class QuestionsTest(unittest.TestCase):
    def test_wording_is_guarded(self):
        questions.check_wording()
        self.assertEqual(sorted(questions.RESEARCH_QUESTIONS), ["RQ1", "RQ2", "RQ3", "RQ4"])
        original = questions.RESEARCH_QUESTIONS["RQ2"]
        try:
            questions.RESEARCH_QUESTIONS["RQ2"] = original.replace("accurately", "well")
            with self.assertRaises(AssertionError):
                questions.check_wording()
        finally:
            questions.RESEARCH_QUESTIONS["RQ2"] = original

    def test_every_instrument_serves_a_question_and_every_question_is_served(self):
        served = {q for qs, _ in questions.INSTRUMENT_TO_RQ.values() for q in qs}
        self.assertEqual(served, set(questions.RESEARCH_QUESTIONS))

    def test_instruments_add_no_evaluation_method(self):
        self.assertEqual(sorted(METHODS), ["graphrag", "graphrag_spl", "llm_only", "text_rag"])


class StatsTest(unittest.TestCase):
    def test_wilson_interval(self):
        low, high = stats.wilson_interval(8, 10)
        self.assertAlmostEqual(low, 0.4902, places=3)
        self.assertAlmostEqual(high, 0.9433, places=3)
        self.assertEqual(stats.wilson_interval(0, 0), (0.0, 1.0))

    def test_binomial_tail_and_mcnemar(self):
        self.assertAlmostEqual(stats.binomial_tail(0.5, 8, 5), 93 / 256)
        self.assertEqual(stats.mcnemar_exact(0, 0), 1.0)
        self.assertAlmostEqual(stats.mcnemar_exact(5, 0), 2 / 32)
        self.assertAlmostEqual(stats.mcnemar_exact(6, 0), 2 / 64)
        self.assertEqual(stats.min_pairs_for_significance(), 6)


class RunInstrumentsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.run_dir = write_run(pathlib.Path(self.tmp.name))
        self.run = load_run(self.run_dir)

    def tearDown(self):
        self.tmp.cleanup()

    def test_archive_is_read_in_attempt_order(self):
        self.assertEqual([a["n"] for a in self.run.attempts], [1, 2, 3, 4])
        self.assertEqual(len(self.run.graph), 5)

    def test_refinement_by_mapping_type(self):
        s = refinement.summarize(self.run)
        self.assertEqual((s["attempts_used"], s["steps_accepted"], s["steps_planned"]), (4, 2, 4))
        self.assertEqual(s["steps_never_attempted"], ["MAP:NEVER"])
        shift = s["by_mapping_type"]["TRANSPORT_SHIFT"]
        self.assertEqual((shift["steps"], shift["first_attempt_accepted"], shift["repairs"]), (2, 0, 1))
        self.assertEqual(shift["failures_by_stage"], {"BUILD FAIL": 1, "HOST_TESTS FAIL": 1})
        self.assertEqual(s["by_mapping_type"]["OBLIGATION"]["first_attempt_rate"], 1.0)
        self.assertEqual(s["steps"]["MAP:SEND"]["residuals"], [1, 0])
        self.assertTrue(s["steps"]["MAP:SEND"]["monotone"])

    def test_coexistence_lists_accepted_revisions_in_order(self):
        c = refinement.coexistence(self.run)
        self.assertEqual(c["verified_intermediate_revisions"], 2)
        self.assertEqual(c["revisions"][-1]["steps_on_target"], ["OBL:BRINGUP", "MAP:SEND"])

    def test_gold_evidence_and_recall(self):
        self.assertEqual(retrieval.gold_evidence(self.run.graph, "OBL:BRINGUP"), ["obligation:BRINGUP", "doc:bringup"])
        self.assertEqual(retrieval.gold_evidence(self.run.graph, "MAP:SEND"), ["req:send-order"])
        self.assertEqual(retrieval.gold_evidence(self.run.graph, "MAP:TICK"), [])
        m = retrieval.evidence_metrics(self.run)
        rows = {r["n"]: r for r in m["rows"]}
        self.assertEqual(rows[1]["recall_selected"], 1.0)      # packed as mandatory
        self.assertEqual(rows[1]["recall_seeds"], 0.5)         # ranking alone found half
        self.assertEqual(rows[2]["rr_seeds"], 0.5)             # gold item ranked second
        self.assertEqual(rows[3]["rr_seeds"], 1.0)
        self.assertEqual(m["with_gold"], 3)
        self.assertFalse(m["all_mandatory_by_construction"])

    def test_sufficiency_auc(self):
        s = retrieval.sufficiency(self.run)
        self.assertEqual((s["first_attempts_accepted"], s["first_attempts_rejected"]), (1, 2))
        self.assertEqual(s["auc"], 1.0)                         # 0.9 above 0.2 and 0.1

    def test_report_marks_missing_inputs_and_tags_questions(self):
        r = report.build(case_dir=None, run_dir=self.run_dir, eval_file=None)
        self.assertEqual(r["sections"]["contrast"]["status"], "NOT_RUN")
        self.assertEqual(r["sections"]["refinement"]["serves"], ["RQ1", "RQ3"])
        self.assertEqual(r["inputs"]["model"], "recorded")
        json.dumps(r, allow_nan=False)                          # valid JSON, no NaN
        self.assertIn("RQ4.", report.to_markdown(r))


class RetrieverVariantTest(unittest.TestCase):
    def graph(self):
        g = TypedGraph("m")
        g.add("doc:a", "DocSpan", "aci gatt add service declares the service", PROV)
        g.add("doc:b", "DocSpan", "spi chip select timing for the radio", PROV)
        g.add("doc:c", "DocSpan", "ipcc mailbox transports aci commands to cpu2", PROV)
        return g

    def test_rrf_fuse(self):
        fused = retrieval.rrf_fuse([["a", "b"], ["b", "c"]])
        self.assertAlmostEqual(fused["b"], 1 / 62 + 1 / 61)
        self.assertEqual(max(fused, key=fused.get), "b")

    def test_rrf_retriever_scores_are_normalized_and_rank_the_match_first(self):
        g = self.graph()
        scores = retrieval.RrfRetriever().hybrid_search(g, "add gatt service", g.nodes())
        self.assertEqual(max(scores, key=scores.get), "doc:a")
        self.assertEqual(max(scores.values()), 1.0)
        self.assertTrue(all(0 < s <= 1 for s in scores.values()))

    def test_rrf_retriever_inherits_modes(self):
        self.assertEqual(retrieval.RrfRetriever(mode="text_rag").mode, "text_rag")


class ContrastTest(unittest.TestCase):
    ROWS = [{"task": "t", "method": m, "seed": s, "verified": v, "attempts": a} for m, s, v, a in [
        ("llm_only", 1, False, 18), ("llm_only", 2, False, 18), ("llm_only", 3, True, 17),
        ("graphrag_spl", 1, True, 16), ("graphrag_spl", 2, True, 17), ("graphrag_spl", 3, True, 15),
        ("graphrag", 1, True, 16)]]

    def test_paired_counts_use_shared_trials_only(self):
        p = contrast.paired(self.ROWS, "graphrag_spl", "llm_only")
        self.assertEqual((p["pairs"], p["verified_only_method"], p["verified_only_baseline"], p["verified_both"]), (3, 2, 0, 1))
        self.assertEqual(p["mcnemar_exact_p"], 0.5)
        self.assertEqual(p["mean_attempt_difference_when_both_verified"], -2)
        self.assertEqual(contrast.paired(self.ROWS, "graphrag", "llm_only")["unpaired_trials"], 2)

    def test_power_note_states_the_limit(self):
        c = contrast.contrasts(self.ROWS)
        self.assertEqual(c["min_discordant_pairs_for_p_below_0.05"], 6)
        self.assertIn("no contrast can reach", c["power_note"])
        self.assertEqual(c["per_method"]["llm_only"]["verified"], 1)


class AlignmentTest(unittest.TestCase):
    def test_true_partner_ranked_first_when_descriptions_share_terms(self):
        pairs = [("A", "ONE_TO_ONE", "add a gatt service", "gatt service is added with aci_gatt_add_service"),
                 ("B", "TRANSPORT_SHIFT", "spi transport with an irq line", "ipcc mailbox between the two cores")]
        a = alignment.alignment(pairs)
        rows = {r["concept"]: r for r in a["rows"]}
        self.assertEqual(rows["A"]["rank"], 1)
        self.assertEqual(a["chance_top1_rate"], 0.5)
        self.assertEqual(set(a["by_mapping_type"]), {"ONE_TO_ONE", "TRANSPORT_SHIFT"})

    def test_case_alignment_reads_the_real_case(self):
        a = alignment.case_alignment(CASE)
        self.assertEqual((a["legacy"], a["target"]), ("F407_BNRG", "WB55"))
        self.assertEqual(a["overall"]["concepts"], 9)
        self.assertTrue(all(1 <= r["rank"] <= 9 for r in a["rows"]))


if __name__ == "__main__":
    unittest.main()

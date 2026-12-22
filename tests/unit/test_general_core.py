"""Parts of the core that make it independent of one case."""
import json
import pathlib
import tempfile
import unittest

from plaimera.adapters.toolchain import BuildCache
from plaimera.domain.case_checks import CaseChecks, load_checks
from plaimera.domain.models import Blocked, CheckResult, CheckStatus, Feedback, Stage
from plaimera.knowledge.drafting import declarations, words
from plaimera.knowledge.passages import passages
from plaimera.stages.prepare import acquire
from plaimera.studies.ledger import study_header, tree_digest


class ChecksLoaderTest(unittest.TestCase):
    def setUp(self):
        self.case = pathlib.Path(tempfile.mkdtemp()) / "demo_case"
        self.case.mkdir()

    def test_case_without_checks_has_no_evidence_to_offer(self):
        checks = load_checks(self.case, {})
        self.assertIs(type(checks), CaseChecks)
        self.assertEqual(checks.final_check(None, None, None)["status"], "BLOCKED")
        self.assertTrue(checks.host_tests(None, None, None, [], True, None)[1])

    def test_checks_come_from_the_case_folder_only(self):
        (self.case.parent / "outside.py").write_text("class Checks: pass\n")
        with self.assertRaisesRegex(Blocked, "inside the case folder"):
            load_checks(self.case, {"checks": "../outside.py"})
        (self.case / "checks.py").write_text("class Checks: pass\n")
        with self.assertRaisesRegex(Blocked, "no Checks class"):
            load_checks(self.case, {"checks": "checks.py"})


class SharedWorkdirTest(unittest.TestCase):
    def test_each_case_builds_against_its_own_artifacts(self):
        root = pathlib.Path(tempfile.mkdtemp())
        caches = {}
        for name in ("one", "two"):
            (root / name / "artifacts").mkdir(parents=True)
            (root / name / "artifacts/sdk.h").write_text(name)
            caches[name] = BuildCache(root / "work", root / name / "artifacts",
                                      acquire.artifact_identity(root / name, {}))
        for name, cache in caches.items():
            self.assertEqual((cache.root / "vendor/sdk.h").read_text(), name)
        self.assertNotEqual(caches["one"].firmware, caches["two"].firmware)


class StudyIdentityTest(unittest.TestCase):
    def setUp(self):
        # Below folders whose names the digest skips inside a tree.
        self.case = pathlib.Path(tempfile.mkdtemp()) / "build" / "artifacts" / "case"
        for folder in ("artifacts", "source"):
            (self.case / folder).mkdir(parents=True)
        (self.case / "case.json").write_text(json.dumps(
            {"root": ".", "firmware": "source", "vendor": "artifacts", "artifacts": "artifacts.yaml"}))
        (self.case / "artifacts.yaml").write_text(
            "files:\n  - {name: map.txt, origin: attached, index: true}\n  - {name: notes.txt, origin: attached}\n")
        for name in ("map.txt", "notes.txt"):
            (self.case / "artifacts" / name).write_text("register 1\n")

    def header(self):
        return study_header(self.case, {}, "rehearsal", [], {}, [1], None, [])

    def test_document_edits_change_the_study(self):
        for name in ("map.txt", "notes.txt"):
            with self.subTest(document=name):
                before = self.header()
                self.assertEqual(before, self.header())
                (self.case / "artifacts" / name).write_text("register 2\n")
                self.assertNotEqual(before, self.header())

    def test_checkout_location_does_not_hide_edits(self):
        before = tree_digest([("case", self.case)])
        (self.case / "source/node.c").write_text("int x;\n")
        self.assertNotEqual(before, tree_digest([("case", self.case)]))


class NotApplicableStageTest(unittest.TestCase):
    def feedback(self, stages, skipped):
        fb = Feedback("r", None, True, skipped)
        for s in stages:
            fb.record(CheckResult(s, CheckStatus.PASS, "r", None))
        return fb

    def test_a_declared_stage_is_excused_and_reported(self):
        others = [s for s in Stage if s is not Stage.TIMING]
        fb = self.feedback(others, {"TIMING": "simulated time"})
        self.assertTrue(fb.all_required_checks_passed)
        self.assertEqual(fb.to_dict()["not_applicable"], {"TIMING": "simulated time"})
        self.assertFalse(self.feedback(others, {}).all_required_checks_passed)

    def test_software_stages_and_empty_reasons_cannot_be_excused(self):
        for skipped in ({"BUILD": "slow"}, {"TIMING": " "}):
            with self.subTest(skipped=skipped), self.assertRaises(Blocked):
                self.feedback([], skipped)


class DraftingTest(unittest.TestCase):
    HEADER = """#ifndef X
/** Read one coil. */
int demo_read_coil(int unit, bool *state);
struct callbacks {
	/** Coil write callback */
	int (*coil_wr)(uint16_t addr, bool state);
};
"""

    def test_functions_and_callback_members_are_found_with_their_line(self):
        found = declarations(self.HEADER)
        self.assertEqual({n: (d["line"], d["callback"]) for n, d in found.items()},
                         {"demo_read_coil": (3, False), "coil_wr": (6, True)})
        self.assertIn("Read one coil", found["demo_read_coil"]["comment"])

    def test_abbreviations_and_plurals_meet(self):
        self.assertEqual(words("regs_rd"), words("RegisterRead"))
        self.assertEqual(words("coils"), words("coil"))


class PassagesTest(unittest.TestCase):
    def test_pages_and_lines_locate_a_passage(self):
        self.assertEqual(passages("[page 1]\nalpha\n[page 2]\nbeta\n"),
                         [("page 1, lines 2-2", "alpha"), ("page 2, lines 4-4", "beta")])
        found = passages("\n\n".join("word " * 60 for _ in range(12)), limit=700)
        self.assertGreater(len(found), 3)
        self.assertTrue(all(len(body) <= 700 for _, body in found))


if __name__ == "__main__":
    unittest.main()

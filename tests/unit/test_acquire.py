"""Case artifacts: declaration, attachment, pinning. No network."""
import json
import pathlib
import subprocess
import tempfile
import unittest
from unittest import mock

import yaml

from plaimera.domain.models import Blocked, sha256_file
from plaimera.stages.prepare import acquire


class AcquireTest(unittest.TestCase):
    def setUp(self):
        self.case = pathlib.Path(tempfile.mkdtemp()) / "case"
        self.case.mkdir()
        self.spec = {"artifacts": "artifacts.yaml"}
        self.source = self.case.parent / "manual.txt"
        self.source.write_text("page one\n")

    def declare(self, **data):
        (self.case / "artifacts.yaml").write_text(yaml.safe_dump(data))

    def test_attached_file_is_copied_and_pinned(self):
        self.declare(files=[{"name": "manual.txt", "origin": "attached"}])
        entries, problems = acquire.pin_files(self.case, self.spec)
        self.assertEqual(entries, [])
        self.assertIn("missing", problems[0])
        acquire.attach(self.case, self.spec, self.source)
        entries, problems = acquire.pin_files(self.case, self.spec)
        self.assertEqual(problems, [])
        self.assertEqual(entries[0]["sha256"], sha256_file(self.source))
        lock = json.loads((self.case / acquire.LOCK).read_text())
        self.assertEqual(lock["manual.txt"]["origin"], "attached")
        self.assertTrue(lock["manual.txt"]["retrieved_at"])

    def test_changed_file_is_refused(self):
        self.declare(files=[{"name": "manual.txt", "origin": "attached"}])
        acquire.attach(self.case, self.spec, self.source)
        self.source.write_text("another revision\n")
        with self.assertRaisesRegex(Blocked, "the case pins"):
            acquire.attach(self.case, self.spec, self.source)
        self.assertEqual((self.case / "artifacts/manual.txt").read_text(), "page one\n")
        (self.case / "artifacts/manual.txt").write_text("edited in place\n")
        self.assertIn("the case pins", acquire.pin_files(self.case, self.spec)[1][0])
        with self.assertRaisesRegex(Blocked, "the case pins"):
            acquire.acquire(self.case, self.spec)

    def test_file_of_unknown_source_is_reported_until_attached(self):
        self.declare(files=[{"name": "manual.txt", "origin": "internet", "url": "https://example.com/manual.txt"}])
        copied = self.case / "artifacts/manual.txt"
        copied.parent.mkdir()
        copied.write_text("copied by hand\n")
        name, state, detail = acquire.acquire(self.case, self.spec)[0]
        self.assertEqual((name, state), ("manual.txt", "UNPINNED"))
        self.assertIn("plaimera attach", detail)
        self.assertEqual(acquire.read_lock(self.case), {})          # no source is claimed for it
        self.assertIn("plaimera attach", acquire.pin_files(self.case, self.spec)[1][0])
        acquire.attach(self.case, self.spec, copied)                # the advice works on the file in place
        self.assertEqual(acquire.acquire(self.case, self.spec)[0][1], "present")
        self.assertEqual(acquire.pin_files(self.case, self.spec)[1], [])
        self.assertEqual(acquire.read_lock(self.case)["manual.txt"]["origin"], "attached")

    def test_file_that_matches_the_declared_pin_is_recorded(self):
        self.declare(files=[{"name": "manual.txt", "origin": "internet", "url": "https://example.com/manual.txt",
                             "sha256": sha256_file(self.source)}])
        (self.case / "artifacts").mkdir()
        (self.case / "artifacts/manual.txt").write_text(self.source.read_text())
        self.assertEqual(acquire.acquire(self.case, self.spec)[0][1], "present")
        self.assertEqual(acquire.read_lock(self.case)["manual.txt"]["sha256"], sha256_file(self.source))

    def test_edited_text_copy_is_refused_and_restored(self):
        self.declare(files=[{"name": "manual.pdf", "origin": "attached", "index": True}])

        def extract(path):
            path.with_name(path.name + ".txt").write_text("[page 1]\nregister map\n")
            return path.name + ".txt"

        with mock.patch.object(acquire, "extract_text", extract):
            acquire.attach(self.case, self.spec, self.source, "manual.pdf")
            self.assertEqual(acquire.indexed_documents(self.case, self.spec)[1], [])
            text = self.case / "artifacts/manual.pdf.txt"
            text.write_text("[page 1]\nanother register map\n")
            self.assertIn("changed after extraction", acquire.indexed_documents(self.case, self.spec)[1][0])
            acquire.acquire(self.case, self.spec)
            self.assertEqual(acquire.indexed_documents(self.case, self.spec)[1], [])
            self.assertIn("register map", text.read_text())

    def test_identity_follows_case_and_pins(self):
        def identity(case, commit):
            (case / "artifacts.yaml").write_text(yaml.safe_dump(
                {"git": [{"name": "sdk", "origin": "internet", "url": "https://example.com/sdk", "commit": commit * 40}]}))
            return acquire.artifact_identity(case, self.spec)
        other = self.case.parent / "other"
        other.mkdir()
        first = identity(self.case, "a")
        self.assertEqual(first, identity(self.case, "a"))
        self.assertEqual(len({first, identity(self.case, "b"), identity(other, "a")}), 3)

    def test_undeclared_input_is_refused(self):
        self.declare(files=[])
        with self.assertRaisesRegex(Blocked, "declare manual.txt"):
            acquire.attach(self.case, self.spec, self.source)

    def test_declaration_rules(self):
        for row in ({"name": "../x", "origin": "attached"}, {"name": "x", "origin": "somewhere"},
                    {"name": "x", "origin": "internet"},
                    {"name": "x", "origin": "internet", "url": "http://example.com/x"}):
            with self.subTest(row=row):
                self.declare(files=[row])
                with self.assertRaises(Blocked):
                    acquire.declared(self.case, self.spec)
        self.declare(git=[{"name": "sdk", "origin": "internet", "url": "https://example.com", "commit": "main"}])
        with self.assertRaisesRegex(Blocked, "full commit"):
            acquire.declared(self.case, self.spec)

    def test_repository_at_another_commit_is_left_alone(self):
        repo = self.case / "artifacts/sdk"
        repo.mkdir(parents=True)
        subprocess.run(["git", "init", "-q", str(repo)], check=True)
        self.declare(git=[{"name": "sdk", "origin": "internet", "url": "https://example.com/sdk", "commit": "a" * 40}])
        with self.assertRaisesRegex(Blocked, "the case pins"):
            acquire.acquire(self.case, self.spec)
        self.assertTrue((repo / ".git").is_dir())

    def test_fetched_artifacts_are_not_case_files(self):
        (self.case / "artifacts").mkdir()
        (self.case / "artifacts/big.bin").write_text("x")
        (self.case / "knowledge.json").write_text("{}")
        self.assertEqual([p.name for p in acquire.case_files(self.case)], ["knowledge.json"])


if __name__ == "__main__":
    unittest.main()

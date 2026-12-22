"""Run the three Keil application checks without the MCU startup file."""
import json
import pathlib
import subprocess
import tempfile
import unittest
import xml.etree.ElementTree as ET

from plaimera.knowledge.passages import passages
from plaimera.stages.prepare.a04_case import CasePreparer

ROOT = pathlib.Path(__file__).resolve().parents[2]
LEGACY = ROOT / "cases" / "legacy"


class LegacyExamples(unittest.TestCase):
    def test_projects(self):
        projects = sorted(LEGACY.glob("case*/keil/*.uvprojx"))
        self.assertEqual([p.stem for p in projects], ["case1", "case2", "case3"])
        for project in projects:
            with self.subTest(project=project.stem):
                folder = project.parent
                spec = json.loads((folder / "example.json").read_text())
                target = ET.parse(project)
                self.assertEqual(target.findtext(".//Device"), spec["device"])
                self.assertEqual(target.findtext(".//CreateHexFile"), "1")
                self.assertEqual(target.findtext(".//OutputName"), project.stem)
                for node in target.findall(".//FilePath") + target.findall(".//ScatterFile"):
                    self.assertTrue((folder / node.text.replace(chr(92), "/")).is_file())
                for doc in spec["documents"]:
                    self.assertTrue(passages((folder / doc).read_text()))
                with tempfile.TemporaryDirectory() as tmp:
                    exe = pathlib.Path(tmp) / "check"
                    subprocess.run(["cc", "-std=c11", "-Wall", "-Wextra", "-Werror",
                                    "-Dlegacy_check=main", str(folder / spec["source"]),
                                    "-o", str(exe)], check=True)
                    subprocess.run([str(exe)], check=True, timeout=5)

    def test_board_reference_is_local_to_each_case(self):
        for side in ("legacy", "modern"):
            for number in (1, 3):
                folder = next((ROOT / "cases" / side).glob(f"case{number}_*"))
                spec = CasePreparer.load_spec(folder)
                self.assertEqual((folder / spec["root"]).resolve(), ROOT)
                docs = [ROOT / d["path"] for d in spec["documents"] if d["kind"] == "board_reference"]
                self.assertEqual(docs, [folder / "board.md"])
                self.assertTrue(docs[0].is_file())

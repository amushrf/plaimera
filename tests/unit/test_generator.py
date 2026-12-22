"""A7 guards and patch application, and the Ollama endpoint against a stub server."""
import http.server
import json
import pathlib
import tempfile
import threading
import unittest

from plaimera.adapters.llm import OllamaModel
from plaimera.domain.models import Patch
from plaimera.stages.migrate.generate.a07_generator import (Generator, apply_edits,
                                    edits_only_permitted_sources, patch_has_cited_rationale)
from plaimera.domain.models import (Blocked, Case, CodeSnapshot, Context, ContextItem, MigrationStep, Task)


def tree(tmp):
    root = pathlib.Path(tmp) / "firmware"
    (root / "app").mkdir(parents=True)
    (root / "app" / "a.c").write_text("int f(void)\n{\n  return 0;\n}\n")
    (root / "app" / "e.json").write_text('{"edits": []}\n')
    return CodeSnapshot(root, "r0", "WB55", ("app/a.c", "app/e.json"))


def task(case, permitted=("app/a.c", "app/e.json")):
    step = MigrationStep("MAP:X", "mapping", "X", "ONE_TO_ONE", ("X",), ("o",), (), (), (), (), permitted)
    return Task(step, "r0", ("MAP:X",), ("X",), case, 1)


CTX = Context((ContextItem("doc:1", "DocSpan", "t", "p", False, 1.0),), ("p",), 1, 100)


class Recorded:
    info = {"kind": "test"}

    def __init__(self, patch):
        self.patch = patch

    def generate_patch(self, prompt, task):
        return Patch.from_dict(self.patch, task.step.id, task.attempt)


class GeneratorTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.code = tree(self.tmp)
        self.case = Case(id="c", protocol={"id": "p", "max_attempts": 1},
                         data={"contract": {"id":"test-contract","requirements":[]}, "taxonomy": {"types": {"ONE_TO_ONE": {"strategy": "TRANSLATE"}},
                                            "strategies": {"TRANSLATE": "map"}},
                               "knowledge": {"platforms": {"L": {"name": "legacy"}, "WB55": {"name": "t"}}}},
                         spec={"legacy": {"platform": "L"}, "target": {"platform": "WB55"}},
                         manifest=type("M", (), {"hash": "h"})(), workdir=str(self.tmp))

    def test_apply_edits(self):
        files, errs = apply_edits(self.code, ({"file": "app/a.c", "op": "replace", "old": "return 0;",
                                               "new": "return 1;"},
                                              {"file": "app/e.json", "op": "json_append", "key": "edits",
                                               "value": {"x": 1}}))
        self.assertEqual(errs, [])
        self.assertIn("return 1;", files["app/a.c"])
        self.assertEqual(json.loads(files["app/e.json"])["edits"], [{"x": 1}])
        _, errs = apply_edits(self.code, ({"file": "app/a.c", "op": "replace", "old": "nothing", "new": ""},))
        self.assertEqual(len(errs), 1)

    def test_guards(self):
        p = Patch("MAP:X", 1, ({"file": "app/b.c"},), "why", ("doc:1",))
        self.assertTrue(patch_has_cited_rationale(p, CTX))
        self.assertFalse(edits_only_permitted_sources(p, task(self.case)))
        self.assertFalse(patch_has_cited_rationale(Patch("MAP:X", 1, (), "why", ("doc:9",)), CTX))
        self.assertFalse(patch_has_cited_rationale(Patch("MAP:X", 1, (), "", ("doc:1",)), CTX))

    def test_llm_migrate_makes_a_new_revision_and_keeps_the_base(self):
        g = Generator(Recorded({"edits": [{"file": "app/a.c", "op": "replace", "old": "return 0;",
                                           "new": "return 2;"}], "rationale": "r", "citations": ["doc:1"]}))
        cand = g.llm_migrate(self.code, CTX, task(self.case))
        self.assertNotEqual(cand.revision, self.code.revision)
        self.assertIn("return 2;", (cand.root / "app/a.c").read_text())
        self.assertIn("return 0;", (self.code.root / "app/a.c").read_text())

    def test_uncited_patch_blocks(self):
        g = Generator(Recorded({"edits": [], "rationale": "r", "citations": ["doc:404"]}))
        with self.assertRaises(Blocked):
            g.llm_migrate(self.code, CTX, task(self.case))

    def test_unapplicable_patch_gets_its_own_revision(self):
        g = Generator(Recorded({"edits": [{"file": "app/a.c", "op": "replace", "old": "zzz", "new": ""}],
                                "rationale": "r", "citations": ["doc:1"]}))
        cand = g.llm_migrate(self.code, CTX, task(self.case))
        self.assertTrue(cand.patch_errors)
        self.assertNotEqual(cand.revision, self.code.revision)


class Stub(http.server.BaseHTTPRequestHandler):
    reply = {}

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        Stub.seen = body
        data = json.dumps(Stub.reply).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *a):
        pass


class OllamaTest(unittest.TestCase):
    def setUp(self):
        self.srv = http.server.HTTPServer(("127.0.0.1", 0), Stub)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.srv.server_port}"

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()

    def test_json_patch_round_trip(self):
        Stub.reply = {"response": json.dumps({"edits": [], "rationale": "r", "citations": ["doc:1"]})}
        m = OllamaModel(self.url, "m", seed=7)
        case = Case(id="c")
        p = m.generate_patch("prompt", task(case))
        self.assertEqual(p.citations, ("doc:1",))
        self.assertEqual(Stub.seen["options"]["seed"], 7)
        self.assertEqual(Stub.seen["options"]["temperature"], 0)
        self.assertEqual(Stub.seen["format"], "json")

    def test_non_json_output_blocks(self):
        Stub.reply = {"response": "not json"}
        with self.assertRaises(Blocked):
            OllamaModel(self.url, "m").generate_patch("p", task(Case(id="c")))

    def test_unreachable_endpoint_blocks(self):
        with self.assertRaises(Blocked):
            OllamaModel("http://127.0.0.1:9", "m", timeout=2).generate_patch("p", task(Case(id="c")))


if __name__ == "__main__":
    unittest.main()

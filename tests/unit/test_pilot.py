"""PC pilot support: Qwen3 wrapper, Ollama prompt cache and timings, resumable method evaluation."""
import hashlib
import json
import pathlib
import tempfile
import types
import unittest

from plaimera.adapters.llm import FrozenModel
from plaimera.domain.models import Blocked
from plaimera.studies.method_evaluation import MethodEvaluation


def word_tokenizer(path: pathlib.Path) -> None:
    from tokenizers import Tokenizer, models, pre_tokenizers
    vocab = {"[UNK]": 0}
    tok = Tokenizer(models.WordLevel(vocab=vocab, unk_token="[UNK]"))
    tok.pre_tokenizer = pre_tokenizers.Whitespace()
    tok.save(str(path))


class StubOllama(FrozenModel):
    evaluated_delta = 0

    def request(self, path, body=None):
        if path == "/api/tags":
            return {"models": [{"name": "qwen3:8b", "digest": "abc"}]}
        if path == "/api/version":
            return {"version": "0.0-test"}
        if path == "/api/generate":
            self.sent = body
            return {"response": json.dumps({"edits": [], "rationale": "r", "citations": ["task:contract"]}),
                    "prompt_eval_count": self.counted + self.evaluated_delta, "eval_count": 9,
                    "prompt_eval_duration": 2_000_000, "eval_duration": 300_000_000,
                    "total_duration": 400_000_000, "load_duration": 1_000_000, "done_reason": "stop"}
        raise AssertionError(path)

    def tokenize(self, prompt):
        ids = super().tokenize(prompt)
        self.counted = len(ids)
        return ids


class PilotAdapterTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = pathlib.Path(self.tmp.name)
        tok = root / "tokenizer.json"
        word_tokenizer(tok)
        self.base = {"backend": "ollama", "endpoint": "http://127.0.0.1:1", "model": "qwen3:8b",
                     "model_digest": "abc", "tokenizer_path": str(tok),
                     "tokenizer_sha256": hashlib.sha256(tok.read_bytes()).hexdigest(),
                     "context_tokens": 4000, "output_tokens": 500, "wrapper": "chatml_nothink"}
        self.root = root
        self.task = types.SimpleNamespace(step=types.SimpleNamespace(permitted_files=("a.c",), id="MAP:X"),
                                          attempt=1)

    def model(self, **extra):
        cfg = self.root / "config.json"
        cfg.write_text(json.dumps({**self.base, **extra}))
        return StubOllama(cfg)

    def test_qwen3_wrapper_closes_an_empty_reasoning_block(self):
        wrapped = self.model().wrap("Migrate.")
        self.assertTrue(wrapped.endswith("<|im_start|>assistant\n<think>\n\n</think>\n\n"))

    def test_strict_count_by_default(self):
        m = self.model()
        m.evaluated_delta = -3
        with self.assertRaises(Blocked):
            m.generate_patch("a prompt", self.task)

    def test_prompt_cache_is_accepted_when_declared_and_recorded(self):
        m = self.model(allow_prompt_cache=True)
        m.evaluated_delta = -3
        m.generate_patch("a prompt", self.task)
        self.assertEqual(m.usage["cached_prompt_tokens"], 3)
        self.assertEqual(m.usage["prompt_tokens"], m.counted)
        self.assertEqual(m.usage["timing"]["generation_ms"], 300.0)

    def test_more_tokens_than_counted_still_blocks(self):
        m = self.model(allow_prompt_cache=True)
        m.evaluated_delta = 2
        with self.assertRaises(Blocked):
            m.generate_patch("a prompt", self.task)


class ResumableEvaluationTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = pathlib.Path(self.tmp.name)
        self.case = root / "case"
        self.case.mkdir()
        (self.case / "protocol_p.json").write_text(json.dumps({"frozen": True, "id": "p"}))
        self.workdir = root / "eval"
        self.calls = []

    def evaluation(self):
        ev = MethodEvaluation(lambda task, protocol, wd, **kw: wd.mkdir(parents=True) or types.SimpleNamespace())

        def run_method(system, method):
            self.calls.append(method)
            raise Blocked("stub")
        ev.run_method = run_method
        return ev

    def test_finished_trials_are_kept_and_skipped(self):
        first = self.evaluation().evaluate_methods(self.case, "p", ["llm_only", "graphrag"], [1, 2], self.workdir)
        self.assertEqual(len(self.calls), 4)
        self.assertEqual(len(first["rows"]), 4)
        second = self.evaluation().evaluate_methods(self.case, "p", ["llm_only", "graphrag"], [1, 2], self.workdir)
        self.assertEqual(len(self.calls), 4)
        self.assertEqual([r["method"] for r in second["rows"]], [r["method"] for r in first["rows"]])

    def test_interrupted_trial_is_set_aside_and_rerun(self):
        (self.workdir / "case-llm_only-s1").mkdir(parents=True)
        self.evaluation().evaluate_methods(self.case, "p", ["llm_only"], [1], self.workdir)
        self.assertEqual(self.calls, ["llm_only"])
        self.assertEqual(len(list(self.workdir.glob("case-llm_only-s1.interrupted-*"))), 1)

    def test_other_settings_in_the_same_directory_are_refused(self):
        self.evaluation().evaluate_methods(self.case, "p", ["llm_only"], [1], self.workdir)
        (self.case / "protocol_p.json").write_text(json.dumps({"frozen": True, "id": "p", "max_attempts": 2}))
        with self.assertRaises(Blocked):
            self.evaluation().evaluate_methods(self.case, "p", ["llm_only"], [1], self.workdir)


if __name__ == "__main__":
    unittest.main()
